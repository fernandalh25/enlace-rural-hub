"""Alta de personas y cambios de rol o microproyecto.

Estos cambios no modifican el id, la comunidad ni los puntos de la persona.
Los servicios no hacen commit ni revisan roles; eso les corresponde a los endpoints.
"""

import unicodedata
from datetime import UTC, date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Integrante,
    IntegranteMicroproyecto,
    IntegranteRol,
    Microproyecto,
    Rol,
)
from app.models.enums import CodigoRol
from app.services.auditoria import registrar_auditoria
from app.services.errores import ReglaDeNegocioError
from app.services.periodos import bloquear_periodo, inscribir


def normalizar_nombre(nombre: str) -> str:
    """Sirve para sugerir coincidencias, no para identificar a una persona."""
    sin_acentos = "".join(
        c for c in unicodedata.normalize("NFKD", nombre) if not unicodedata.combining(c)
    )
    return " ".join(sin_acentos.casefold().split())


def bloquear_integrante(session: Session, integrante_id: int) -> None:
    encontrado = session.scalar(
        select(Integrante.id).where(Integrante.id == integrante_id).with_for_update()
    )
    if encontrado is None:
        raise ReglaDeNegocioError("La persona no existe")


def crear_integrante(
    session: Session,
    *,
    nombre: str,
    comunidad_id: int,
    microproyecto_id: int,
    periodo_id: int,
    fecha_ingreso: date,
    usuario_id: int | None,
) -> Integrante:
    """Registra un nuevo ingreso con rol VOLUNTARIADO y 16 puntos pendientes."""
    bloquear_periodo(session, periodo_id)
    nombre = " ".join(nombre.split())
    integrante = Integrante(
        nombre=nombre,
        nombre_normalizado=normalizar_nombre(nombre),
        comunidad_id=comunidad_id,
    )
    session.add(integrante)
    session.flush()

    rol_id = session.scalars(select(Rol.id).where(Rol.codigo == CodigoRol.VOLUNTARIADO)).one()
    session.add_all(
        [
            IntegranteRol(
                integrante_id=integrante.id,
                rol_id=rol_id,
                desde=datetime.now(UTC),
                asignado_por=usuario_id,
            ),
            IntegranteMicroproyecto(
                integrante_id=integrante.id,
                microproyecto_id=microproyecto_id,
                desde=fecha_ingreso,
            ),
        ]
    )
    session.flush()
    registrar_auditoria(
        session,
        usuario_id=usuario_id,
        accion="CREAR",
        entidad="integrantes",
        entidad_id=integrante.id,
        despues={
            "comunidad_id": comunidad_id,
            "microproyecto_id": microproyecto_id,
            "rol": CodigoRol.VOLUNTARIADO.value,
        },
    )
    inscribir(
        session,
        integrante.id,
        periodo_id,
        usuario_id=usuario_id,
        fecha_ingreso=fecha_ingreso,
    )
    return integrante


def cambiar_rol(
    session: Session, integrante_id: int, nuevo: CodigoRol, *, usuario_id: int | None
) -> IntegranteRol:
    bloquear_integrante(session, integrante_id)
    actual, codigo_actual = session.execute(
        select(IntegranteRol, Rol.codigo)
        .join(Rol, Rol.id == IntegranteRol.rol_id)
        .where(IntegranteRol.integrante_id == integrante_id, IntegranteRol.hasta.is_(None))
    ).one()
    if codigo_actual == nuevo:
        raise ReglaDeNegocioError("La persona ya tiene ese rol")

    ahora = datetime.now(UTC)
    actual.hasta = ahora
    session.flush()
    asignacion = IntegranteRol(
        integrante_id=integrante_id,
        rol_id=session.scalars(select(Rol.id).where(Rol.codigo == nuevo)).one(),
        desde=ahora,
        asignado_por=usuario_id,
    )
    session.add(asignacion)
    session.flush()
    registrar_auditoria(
        session,
        usuario_id=usuario_id,
        accion="CAMBIAR_ROL",
        entidad="integrantes",
        entidad_id=integrante_id,
        antes={"rol": codigo_actual},
        despues={"rol": nuevo.value},
    )
    return asignacion


def cambiar_microproyecto(
    session: Session,
    integrante_id: int,
    codigo: str,
    *,
    desde: date,
    usuario_id: int | None,
) -> IntegranteMicroproyecto:
    bloquear_integrante(session, integrante_id)
    actual, codigo_actual = session.execute(
        select(IntegranteMicroproyecto, Microproyecto.codigo)
        .join(Microproyecto, Microproyecto.id == IntegranteMicroproyecto.microproyecto_id)
        .where(
            IntegranteMicroproyecto.integrante_id == integrante_id,
            IntegranteMicroproyecto.hasta.is_(None),
        )
    ).one()
    if codigo_actual == codigo:
        raise ReglaDeNegocioError("La persona ya está en ese microproyecto")
    if desde <= actual.desde:
        raise ReglaDeNegocioError("La fecha debe ser posterior al inicio del proyecto actual")
    nuevo_id = session.scalar(select(Microproyecto.id).where(Microproyecto.codigo == codigo))
    if nuevo_id is None:
        raise ReglaDeNegocioError("El microproyecto no existe")

    actual.hasta = desde
    session.flush()
    asignacion = IntegranteMicroproyecto(
        integrante_id=integrante_id, microproyecto_id=nuevo_id, desde=desde
    )
    session.add(asignacion)
    session.flush()
    registrar_auditoria(
        session,
        usuario_id=usuario_id,
        accion="CAMBIAR_MICROPROYECTO",
        entidad="integrantes",
        entidad_id=integrante_id,
        antes={"microproyecto": codigo_actual},
        despues={"microproyecto": codigo, "desde": desde.isoformat()},
    )
    return asignacion
