"""Cuentas de prueba de la demo con datos reales (scripts/demo.sh).

    python -m app.cuentas_demo --mesa ID --coordinador ID --coordinador-fap ID \
        --coordinador-comunidad ID --voluntariado ID

Liga una cuenta @demo.invalid a una persona que YA existe y ya tiene ese rol. No crea
integrantes, roles ni obligaciones. Solo corre en una base marcada como demo
(`enlace.entorno = 'demo'`): en la base original se niega.
"""

import argparse
import sys

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.auth.seguridad import hash_password
from app.db.session import nueva_sesion
from app.models import Integrante, IntegranteRol, Rol, Usuario
from app.models.enums import CodigoRol
from app.services.auditoria import registrar_auditoria
from app.services.errores import ReglaDeNegocioError

DOMINIO = "demo.invalid"
CONTRASENA_DEMO = "demo-enlace-2026"

CORREOS = {
    CodigoRol.MESA: "mesa",
    CodigoRol.COORDINADOR: "coordinador",
    CodigoRol.COORDINADOR_FAP: "coordinador.fap",
    CodigoRol.COORDINADOR_COMUNIDAD: "coordinador.comunidad",
    CodigoRol.VOLUNTARIADO: "voluntariado",
}


def es_base_demo(session: Session) -> bool:
    return session.scalar(text("SELECT current_setting('enlace.entorno', true)")) == "demo"


def crear_cuentas(session: Session, asignacion: dict[CodigoRol, int]) -> list[tuple[str, str]]:
    """Devuelve (correo, resultado). Repetirlo no duplica nada."""
    if not es_base_demo(session):
        raise ReglaDeNegocioError("Esta base no está marcada como demo. No se creó nada.")
    resultado = []
    for rol, integrante_id in asignacion.items():
        email = f"{CORREOS[rol]}@{DOMINIO}"
        integrante = session.get(Integrante, integrante_id)
        if integrante is None or not integrante.activo:
            raise ReglaDeNegocioError(f"{email}: la persona {integrante_id} no existe o está inactiva")
        vigente = session.scalar(
            select(Rol.codigo)
            .join(IntegranteRol, IntegranteRol.rol_id == Rol.id)
            .where(IntegranteRol.integrante_id == integrante_id, IntegranteRol.hasta.is_(None))
        )
        if vigente != rol:
            raise ReglaDeNegocioError(
                f"{email}: la persona {integrante_id} tiene el rol {vigente}, no {rol}"
            )
        por_correo = session.scalar(select(Usuario).where(Usuario.email == email))
        if por_correo is not None:
            if por_correo.integrante_id != integrante_id:
                raise ReglaDeNegocioError(f"{email} ya está ligada a otra persona")
            resultado.append((email, "ya existía"))
            continue
        if session.scalar(select(Usuario.id).where(Usuario.integrante_id == integrante_id)):
            raise ReglaDeNegocioError(f"{email}: la persona {integrante_id} ya tiene otra cuenta")
        usuario = Usuario(
            integrante_id=integrante_id,
            email=email,
            password_hash=hash_password(CONTRASENA_DEMO),
            debe_cambiar_password=False,
        )
        session.add(usuario)
        session.flush()
        registrar_auditoria(
            session,
            usuario_id=None,
            accion="CREAR_CUENTA_DEMO",
            entidad="usuarios",
            entidad_id=usuario.id,
            despues={"integrante_id": integrante_id, "email": email},
        )
        resultado.append((email, "creada"))
    return resultado


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m app.cuentas_demo")
    for rol, prefijo in CORREOS.items():
        parser.add_argument(f"--{prefijo.replace('.', '-')}", dest=rol.value, type=int)
    args = vars(parser.parse_args())
    asignacion = {CodigoRol(rol): id_ for rol, id_ in args.items() if id_ is not None}
    if not asignacion:
        parser.error("indica al menos una persona")
    try:
        with nueva_sesion() as session:
            resultado = crear_cuentas(session, asignacion)
            session.commit()
    except ReglaDeNegocioError as error:
        print(f"Error: {error}", file=sys.stderr)
        sys.exit(1)
    print(f"Cuentas de prueba (contraseña: {CONTRASENA_DEMO}):")
    for email, estado in resultado:
        print(f"  {email:<32} {estado}")


if __name__ == "__main__":
    main()
