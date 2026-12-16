"""Inscripción a un semestre y traslado de saldos.

Los servicios no hacen commit ni revisan roles: los endpoints deberán comprobar
que quien hace el cambio sea de Mesa antes de llamarlos.

Orden de bloqueo en todos los servicios: primero periodo y después integrante.
"""

from datetime import date
from decimal import Decimal

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.models import (
    Integrante,
    IntegrantePeriodo,
    Periodo,
    ReglaPuntuacion,
    TipoMovimiento,
    saldos_puntos,
)
from app.models.enums import EstadoPeriodo, OrigenSaldo
from app.services.auditoria import registrar_auditoria
from app.services.errores import ReglaDeNegocioError


def bloquear_periodo(session: Session, periodo_id: int, *, exclusivo: bool = False) -> Periodo:
    periodo = session.scalar(
        select(Periodo)
        .where(Periodo.id == periodo_id)
        .with_for_update(read=not exclusivo)
        .execution_options(populate_existing=True)
    )
    if periodo is None:
        raise ReglaDeNegocioError("El periodo no existe")
    return periodo


def _saldo_anterior(session: Session, integrante_id: int, periodo: Periodo) -> Decimal | None:
    """Saldo final del semestre más reciente, anterior a `periodo`, de esta persona."""
    es_anterior = or_(
        Periodo.anio < periodo.anio,
        and_(Periodo.anio == periodo.anio, Periodo.temporada > periodo.temporada),
    )
    return session.scalar(
        select(saldos_puntos.c.puntos_pendientes)
        .join(Periodo, Periodo.id == saldos_puntos.c.periodo_id)
        .where(saldos_puntos.c.integrante_id == integrante_id, es_anterior)
        .order_by(Periodo.anio.desc(), Periodo.temporada.asc())
        .limit(1)
    )


def inscribir(
    session: Session,
    integrante_id: int,
    periodo_id: int,
    *,
    usuario_id: int | None,
    fecha_ingreso: date | None = None,
) -> IntegrantePeriodo:
    """Inscribe con el saldo anterior o, si es un nuevo ingreso, con 16 puntos.

    Quien vuelve después de una pausa también conserva su saldo.
    """
    periodo = bloquear_periodo(session, periodo_id)
    if periodo.estado != EstadoPeriodo.ABIERTO:
        raise ReglaDeNegocioError("El periodo no está abierto")

    saldo = _saldo_anterior(session, integrante_id, periodo)
    inscripcion = IntegrantePeriodo(
        integrante_id=integrante_id,
        periodo_id=periodo_id,
        puntos_iniciales=periodo.puntos_nuevo_ingreso if saldo is None else saldo,
        origen=OrigenSaldo.NUEVO if saldo is None else OrigenSaldo.ARRASTRE,
        fecha_ingreso=fecha_ingreso,
    )
    session.add(inscripcion)
    session.flush()
    registrar_auditoria(
        session,
        usuario_id=usuario_id,
        accion="INSCRIBIR",
        entidad="integrante_periodos",
        entidad_id=inscripcion.id,
        despues={
            "integrante_id": integrante_id,
            "periodo": periodo.codigo,
            "puntos_iniciales": str(inscripcion.puntos_iniciales),
            "origen": str(inscripcion.origen),
        },
    )
    return inscripcion


def fijar_corte(
    session: Session, codigo: str, fecha: date, *, usuario_id: int | None
) -> Periodo:
    """Las actividades hasta `fecha` ya están en la carga y no se pueden registrar."""
    periodo_id = session.scalar(select(Periodo.id).where(Periodo.codigo == codigo))
    if periodo_id is None:
        raise ReglaDeNegocioError("El periodo no existe")
    periodo = bloquear_periodo(session, periodo_id, exclusivo=True)
    if periodo.estado != EstadoPeriodo.ABIERTO:
        raise ReglaDeNegocioError("El periodo no está abierto")
    if periodo.fecha_inicio and fecha < periodo.fecha_inicio:
        raise ReglaDeNegocioError("La fecha de corte es anterior al inicio del periodo")
    if periodo.fecha_fin and fecha > periodo.fecha_fin:
        raise ReglaDeNegocioError("La fecha de corte es posterior al fin del periodo")
    antes = periodo.fecha_corte
    periodo.fecha_corte = fecha
    session.flush()
    registrar_auditoria(
        session,
        usuario_id=usuario_id,
        accion="FIJAR_CORTE",
        entidad="periodos",
        entidad_id=periodo.id,
        antes={"fecha_corte": antes.isoformat() if antes else None},
        despues={"fecha_corte": fecha.isoformat()},
    )
    return periodo


def trasladar_saldos(
    session: Session, origen_id: int, destino_id: int, *, usuario_id: int
) -> list[IntegrantePeriodo]:
    """Cierra un semestre, abre el siguiente e inscribe a las personas activas."""
    periodos = {
        id_: bloquear_periodo(session, id_, exclusivo=True)
        for id_ in sorted({origen_id, destino_id})
    }
    origen, destino = periodos[origen_id], periodos[destino_id]

    if origen.estado != EstadoPeriodo.ABIERTO or destino.estado != EstadoPeriodo.PLANEADO:
        raise ReglaDeNegocioError("El origen debe estar abierto y el destino, planeado")
    siguiente = (
        (origen.anio, "O") if origen.temporada == "P" else (origen.anio + 1, "P")
    )
    if (destino.anio, destino.temporada) != siguiente:
        raise ReglaDeNegocioError("El destino debe ser el semestre siguiente")
    sin_regla = session.scalars(
        select(TipoMovimiento.codigo).where(
            ~select(ReglaPuntuacion.id)
            .where(
                ReglaPuntuacion.tipo_id == TipoMovimiento.id,
                ReglaPuntuacion.periodo_id == destino_id,
            )
            .exists()
        )
    ).all()
    if sin_regla:
        raise ReglaDeNegocioError(f"Faltan reglas en {destino.codigo}: {', '.join(sin_regla)}")
    if destino.meta_semestre is None:
        raise ReglaDeNegocioError(f"Falta la meta del semestre en {destino.codigo}")

    # En este orden porque solo puede haber un periodo abierto.
    origen.estado = EstadoPeriodo.CERRADO
    session.flush()
    destino.estado = EstadoPeriodo.ABIERTO
    session.flush()
    registrar_auditoria(
        session,
        usuario_id=usuario_id,
        accion="CAMBIAR_PERIODO",
        entidad="periodos",
        entidad_id=destino_id,
        antes={"abierto": origen.codigo},
        despues={"abierto": destino.codigo},
    )

    activos = session.scalars(
        select(Integrante.id).where(Integrante.activo).order_by(Integrante.id)
    ).all()
    return [inscribir(session, id_, destino_id, usuario_id=usuario_id) for id_ in activos]


def cerrar_periodo(session: Session, codigo: str, *, usuario_id: int | None) -> Periodo:
    """Cierra un semestre sin abrir otro. No borra ni recalcula nada: los saldos y
    movimientos quedan como historial y ya no se pueden registrar actividades en él."""
    periodo_id = session.scalar(select(Periodo.id).where(Periodo.codigo == codigo))
    if periodo_id is None:
        raise ReglaDeNegocioError("El periodo no existe")
    periodo = bloquear_periodo(session, periodo_id, exclusivo=True)
    if periodo.estado != EstadoPeriodo.ABIERTO:
        raise ReglaDeNegocioError(f"{codigo} no está abierto")
    periodo.estado = EstadoPeriodo.CERRADO
    session.flush()
    registrar_auditoria(
        session,
        usuario_id=usuario_id,
        accion="CERRAR_PERIODO",
        entidad="periodos",
        entidad_id=periodo.id,
        antes={"estado": EstadoPeriodo.ABIERTO.value},
        despues={"estado": EstadoPeriodo.CERRADO.value},
    )
    return periodo
