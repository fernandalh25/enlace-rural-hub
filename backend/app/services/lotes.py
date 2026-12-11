"""Registro de varios movimientos a la vez. Se guardan todos o ninguno."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.models import IntegrantePeriodo, LoteMovimientos, MovimientoPuntos, Periodo
from app.models.enums import ClaseMovimiento, CodigoTipo, EstadoPeriodo
from app.services.errores import ConflictoError, LoteInvalidoError, ReglaDeNegocioError
from app.services.puntuacion import ajustar, registrar_actividad

MAX_ELEMENTOS = 300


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
) -> tuple[LoteMovimientos, bool]:
    """Devuelve el lote y si ya se había registrado antes con el mismo id."""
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

    lote = LoteMovimientos(
        id=lote_id,
        descripcion=descripcion.strip(),
        fecha_actividad=fecha,
        creado_por=usuario_id,
    )
    session.add(lote)
    session.flush()

    errores = []
    for indice, elemento in enumerate(elementos):
        try:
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
