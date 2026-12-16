"""Cuentas de acceso. Las contraseñas nunca se guardan ni se auditan en texto."""

import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.seguridad import (
    Sesion,
    generar_password_temporal,
    hash_password,
    verificar_password,
    verificar_sin_usuario,
)
from app.models import Integrante, IntegranteMicroproyecto, IntegranteRol, Rol, Usuario
from app.models.enums import CodigoRol
from app.services.auditoria import registrar_auditoria
from app.services.errores import ConflictoError, NoEncontradoError, ReglaDeNegocioError

LONGITUD_MINIMA = 10
_PATRON_CORREO = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def normalizar_correo(email: str) -> str:
    return email.strip().lower()


def autenticar(session: Session, email: str, password: str) -> Sesion | None:
    """Devuelve la sesión o None, sin indicar si el correo existe."""
    usuario = session.scalar(select(Usuario).where(Usuario.email == normalizar_correo(email)))
    if usuario is None:
        verificar_sin_usuario(password)
        return None
    if not verificar_password(usuario.password_hash, password):
        return None
    if usuario.es_administracion:
        if not usuario.activo:
            return None
        return Sesion(
            usuario_id=usuario.id,
            integrante_id=None,
            rol=CodigoRol.MESA,
            comunidad_id=None,
            microproyecto_id=None,
            debe_cambiar_password=usuario.debe_cambiar_password,
            es_administracion=True,
        )
    assert usuario.integrante_id is not None
    integrante = session.get_one(Integrante, usuario.integrante_id)
    if not usuario.activo or not integrante.activo:
        return None

    rol = session.scalars(
        select(Rol.codigo)
        .join(IntegranteRol, IntegranteRol.rol_id == Rol.id)
        .where(IntegranteRol.integrante_id == integrante.id, IntegranteRol.hasta.is_(None))
    ).one()
    microproyecto_id = session.scalar(
        select(IntegranteMicroproyecto.microproyecto_id).where(
            IntegranteMicroproyecto.integrante_id == integrante.id,
            IntegranteMicroproyecto.hasta.is_(None),
        )
    )
    return Sesion(
        usuario_id=usuario.id,
        integrante_id=integrante.id,
        rol=CodigoRol(rol),
        comunidad_id=integrante.comunidad_id,
        microproyecto_id=microproyecto_id,
        debe_cambiar_password=usuario.debe_cambiar_password,
    )


def crear_cuenta(
    session: Session, integrante_id: int, email: str, *, usuario_id: int | None
) -> tuple[Usuario, str]:
    """Crea la cuenta y devuelve la contraseña temporal, que solo se muestra una vez."""
    email = normalizar_correo(email)
    if not _PATRON_CORREO.match(email) or len(email) > 254:
        raise ReglaDeNegocioError("El correo no es válido")
    if session.get(Integrante, integrante_id) is None:
        raise NoEncontradoError("La persona no existe")
    if session.scalar(select(Usuario.id).where(Usuario.integrante_id == integrante_id)):
        raise ConflictoError("La persona ya tiene una cuenta")
    if session.scalar(select(Usuario.id).where(Usuario.email == email)):
        raise ConflictoError("Ese correo ya está registrado")

    temporal = generar_password_temporal()
    usuario = Usuario(
        integrante_id=integrante_id,
        email=email,
        password_hash=hash_password(temporal),
        debe_cambiar_password=True,
    )
    session.add(usuario)
    session.flush()
    registrar_auditoria(
        session,
        usuario_id=usuario_id,
        accion="CREAR_CUENTA",
        entidad="usuarios",
        entidad_id=usuario.id,
        despues={"integrante_id": integrante_id, "email": email},
    )
    return usuario, temporal


def crear_administracion(session: Session, email: str) -> tuple[Usuario, str]:
    """Cuenta sin persona y con permisos de Mesa. Solo se crea desde la terminal."""
    email = normalizar_correo(email)
    if not _PATRON_CORREO.match(email) or len(email) > 254:
        raise ReglaDeNegocioError("El correo no es válido")
    if session.scalar(select(Usuario.id).where(Usuario.email == email)):
        raise ConflictoError("Ese correo ya está registrado")

    temporal = generar_password_temporal()
    usuario = Usuario(
        integrante_id=None,
        es_administracion=True,
        email=email,
        password_hash=hash_password(temporal),
        debe_cambiar_password=True,
    )
    session.add(usuario)
    session.flush()
    registrar_auditoria(
        session,
        usuario_id=None,
        accion="CREAR_CUENTA_ADMINISTRACION",
        entidad="usuarios",
        entidad_id=usuario.id,
        despues={"email": email},
    )
    return usuario, temporal


def actualizar_cuenta(
    session: Session,
    integrante_id: int,
    *,
    activo: bool | None,
    restablecer: bool,
    usuario_id: int,
) -> tuple[Usuario, str | None]:
    usuario = session.scalar(
        select(Usuario).where(Usuario.integrante_id == integrante_id).with_for_update()
    )
    if usuario is None:
        raise NoEncontradoError("La persona no tiene cuenta")
    if activo is False and usuario.id == usuario_id:
        raise ReglaDeNegocioError("No puedes desactivar tu propia cuenta")

    antes = {"activo": usuario.activo}
    temporal = None
    if activo is not None:
        usuario.activo = activo
    if restablecer:
        temporal = generar_password_temporal()
        usuario.password_hash = hash_password(temporal)
        usuario.debe_cambiar_password = True
    session.flush()
    registrar_auditoria(
        session,
        usuario_id=usuario_id,
        accion="ACTUALIZAR_CUENTA",
        entidad="usuarios",
        entidad_id=usuario.id,
        antes=antes,
        despues={"activo": usuario.activo, "password_restablecida": restablecer},
    )
    return usuario, temporal


def cambiar_password(session: Session, usuario_id: int, actual: str, nueva: str) -> None:
    usuario = session.scalar(select(Usuario).where(Usuario.id == usuario_id).with_for_update())
    if usuario is None or not usuario.activo:
        raise NoEncontradoError("La cuenta no existe o está desactivada")
    if not verificar_password(usuario.password_hash, actual):
        raise ReglaDeNegocioError("La contraseña actual no es correcta")
    if len(nueva) < LONGITUD_MINIMA:
        raise ReglaDeNegocioError(
            f"La nueva contraseña debe tener al menos {LONGITUD_MINIMA} caracteres"
        )
    if nueva == actual:
        raise ReglaDeNegocioError("La nueva contraseña debe ser distinta de la actual")
    usuario.password_hash = hash_password(nueva)
    usuario.debe_cambiar_password = False
    session.flush()
    registrar_auditoria(
        session,
        usuario_id=usuario_id,
        accion="CAMBIAR_PASSWORD",
        entidad="usuarios",
        entidad_id=usuario_id,
    )
