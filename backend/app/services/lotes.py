"""Registro de varios movimientos a la vez. Se guardan todos o ninguno."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy import exists, select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session, aliased

from app.models import Actividad, IntegrantePeriodo, LoteMovimientos, MovimientoPuntos, Periodo
from app.models.enums import ClaseMovimiento, CodigoTipo, EstadoPeriodo
from app.services.errores import (
    ConflictoError,
    LoteInvalidoError,
    NoEncontradoError,
    ReglaDeNegocioError,
)
from app.services.puntuacion import ajustar, registrar_actividad

MAX_ELEMENTOS = 300

# Tipos de movimiento que se pueden registrar en el lote de cada tipo de actividad.
TIPOS_POR_ACTIVIDAD = {
    "BRIGADA": {
        CodigoTipo.BRIGADA_SIMPLE,
        CodigoTipo.BRIGADA_DOBLE,
        CodigoTipo.AUSENCIA_SIMPLE,
        CodigoTipo.AUSENCIA_DOBLE,
    },
    "EVENTO_RECAUDACION": {CodigoTipo.EVENTO_RECAUDACION, CodigoTipo.AUSENCIA_EVENTO},
}


@dataclass(frozen=True)
class ElementoLote:
    integrante_id: int
    tipo: CodigoTipo
    cantidad: Decimal


def registrar_lote(
    session: Session,
    *,
    lote_id: UUID,
    descripcion: str,
    clase: ClaseMovimiento,
    fecha: date | None,
    motivo: str | None,
    elementos: list[ElementoLote],
    usuario_id: int,
    actividad_id: int | None = None,
) -> tuple[LoteMovimientos, bool]:
    """Devuelve el lote y si ya se había registrado antes con el mismo id.

    Con `actividad_id`, el lote queda ligado a una brigada o evento de Presupuesto: cada
    persona se registra una sola vez por actividad y solo con los tipos de esa actividad.
    Los puntos se registran solo aquí; realizar una salida en Presupuesto no los crea.
    """
    existente = session.get(LoteMovimientos, lote_id)
    if existente is not None:
        if existente.creado_por != usuario_id:
            raise ConflictoError("Ese identificador de lote ya se usó")
        return existente, True

    if clase not in (ClaseMovimiento.REGISTRO, ClaseMovimiento.AJUSTE):
        raise ReglaDeNegocioError("Un lote solo admite registros o ajustes")
    if not 1 <= len(elementos) <= MAX_ELEMENTOS:
        raise ReglaDeNegocioError(f"El lote debe tener entre 1 y {MAX_ELEMENTOS} elementos")
    if clase == ClaseMovimiento.REGISTRO and fecha is None:
        raise ReglaDeNegocioError("La fecha de la actividad es obligatoria")
    if clase == ClaseMovimiento.AJUSTE and not (motivo or "").strip():
        raise ReglaDeNegocioError("El motivo es obligatorio en los ajustes")
    if not descripcion.strip():
        raise ReglaDeNegocioError("La descripción es obligatoria")

    periodo_id = session.scalar(select(Periodo.id).where(Periodo.estado == EstadoPeriodo.ABIERTO))
    if periodo_id is None:
        raise ReglaDeNegocioError("No hay un periodo abierto")
    actividad = None
    if actividad_id is not None:
        actividad = _actividad_para_lote(session, actividad_id, periodo_id, clase, fecha)

    lote = LoteMovimientos(
        id=lote_id,
        descripcion=descripcion.strip(),
        fecha_actividad=fecha,
        creado_por=usuario_id,
        actividad_id=actividad_id,
    )
    session.add(lote)
    session.flush()

    errores = []
    vistos: set[int] = set()
    for indice, elemento in enumerate(elementos):
        try:
            if actividad is not None:
                _validar_en_actividad(session, actividad, lote, elemento, vistos)
            with session.begin_nested():
                _registrar_elemento(
                    session, lote, periodo_id, clase, fecha, motivo, elemento, usuario_id
                )
        except (ReglaDeNegocioError, DBAPIError) as error:
            detalle = (
                str(error)
                if isinstance(error, ReglaDeNegocioError)
                else "La base de datos rechazó este movimiento"
            )
            errores.append(
                {"indice": indice, "integrante_id": elemento.integrante_id, "detalle": detalle}
            )
    if errores:
        raise LoteInvalidoError(errores)
    return lote, False


def _actividad_para_lote(
    session: Session,
    actividad_id: int,
    periodo_id: int,
    clase: ClaseMovimiento,
    fecha: date | None,
) -> Actividad:
    if clase != ClaseMovimiento.REGISTRO:
        raise ReglaDeNegocioError("Un ajuste no se liga a una actividad")
    # Se bloquea para que dos lotes simultáneos no registren a la misma persona.
    actividad = session.scalar(
        select(Actividad).where(Actividad.id == actividad_id).with_for_update()
    )
    if actividad is None:
        raise NoEncontradoError("No existe esa actividad")
    if actividad.periodo_id != periodo_id:
        raise ReglaDeNegocioError("La actividad no es del periodo abierto")
    if actividad.estado == "CANCELADA":
        raise ReglaDeNegocioError("La actividad está cancelada")
    if fecha is not None and not actividad.fecha_inicio <= fecha <= actividad.fecha_fin:
        raise ReglaDeNegocioError(
            f"La fecha debe estar entre {actividad.fecha_inicio.isoformat()} y "
            f"{actividad.fecha_fin.isoformat()}, las fechas de la actividad"
        )
    return actividad


def _validar_en_actividad(
    session: Session,
    actividad: Actividad,
    lote: LoteMovimientos,
    elemento: ElementoLote,
    vistos: set[int],
) -> None:
    if elemento.tipo not in TIPOS_POR_ACTIVIDAD[actividad.tipo]:
        raise ReglaDeNegocioError("Ese tipo de movimiento no corresponde a la actividad")
    if elemento.integrante_id in vistos:
        raise ReglaDeNegocioError("La persona aparece dos veces en el lote")
    vistos.add(elemento.integrante_id)
    reverso = aliased(MovimientoPuntos)
    if session.scalar(
        select(MovimientoPuntos.id)
        .join(LoteMovimientos, LoteMovimientos.id == MovimientoPuntos.lote_id)
        .join(IntegrantePeriodo, IntegrantePeriodo.id == MovimientoPuntos.integrante_periodo_id)
        .where(
            LoteMovimientos.actividad_id == actividad.id,
            LoteMovimientos.id != lote.id,
            IntegrantePeriodo.integrante_id == elemento.integrante_id,
            MovimientoPuntos.clase == ClaseMovimiento.REGISTRO,
            ~exists().where(reverso.revierte_id == MovimientoPuntos.id),
        )
        .limit(1)
    ):
        raise ReglaDeNegocioError("La persona ya tiene registro en esta actividad")


def _registrar_elemento(
    session: Session,
    lote: LoteMovimientos,
    periodo_id: int,
    clase: ClaseMovimiento,
    fecha: date | None,
    motivo: str | None,
    elemento: ElementoLote,
    usuario_id: int,
) -> MovimientoPuntos:
    inscripcion_id = session.scalar(
        select(IntegrantePeriodo.id).where(
            IntegrantePeriodo.integrante_id == elemento.integrante_id,
            IntegrantePeriodo.periodo_id == periodo_id,
        )
    )
    if inscripcion_id is None:
        raise ReglaDeNegocioError("La persona no está inscrita en el periodo abierto")

    if clase == ClaseMovimiento.AJUSTE:
        return ajustar(
            session,
            inscripcion_id,
            elemento.tipo,
            elemento.cantidad,
            motivo=motivo or "",
            usuario_id=usuario_id,
            lote_id=lote.id,
        )
    if not elemento.cantidad.is_finite() or elemento.cantidad % 1 != 0:
        raise ReglaDeNegocioError("La cantidad debe ser un número entero")
    assert fecha is not None
    return registrar_actividad(
        session,
        inscripcion_id,
        elemento.tipo,
        int(elemento.cantidad),
        fecha=fecha,
        usuario_id=usuario_id,
        lote_id=lote.id,
    )
