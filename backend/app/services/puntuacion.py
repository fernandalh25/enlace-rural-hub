"""Registro, ajuste y reverso de puntos.

Los pesos se leen de `reglas_puntuacion` y PostgreSQL calcula los puntos y saldos.
El rol de la persona no influye: Mesa y coordinaciones también llevan puntos.
Los servicios no hacen commit ni revisan roles; eso les corresponde a los endpoints.
"""

from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import (
    CorteImportado,
    IntegrantePeriodo,
    MovimientoPuntos,
    Periodo,
    ReglaPuntuacion,
    TipoMovimiento,
)
from app.models.enums import ClaseMovimiento, CodigoTipo, EstadoPeriodo
from app.services.auditoria import registrar_auditoria
from app.services.errores import ReglaDeNegocioError
from app.services.integrantes import bloquear_integrante
from app.services.periodos import bloquear_periodo

CENTESIMO = Decimal("0.01")


def registrar_actividad(
    session: Session,
    inscripcion_id: int,
    tipo: CodigoTipo,
    cantidad: int,
    *,
    fecha: date,
    usuario_id: int,
    lote_id: UUID | None = None,
) -> MovimientoPuntos:
    """Registra asistencias, ausencias o días de fase. Las ausencias usan cantidad positiva."""
    if tipo == CodigoTipo.AJUSTE_PUNTOS:
        raise ReglaDeNegocioError("AJUSTE_PUNTOS solo se usa en correcciones")
    if cantidad <= 0:
        raise ReglaDeNegocioError("La cantidad debe ser positiva")
    return _agregar_con_regla(
        session,
        inscripcion_id,
        tipo,
        ClaseMovimiento.REGISTRO,
        Decimal(cantidad),
        fecha=fecha,
        motivo=None,
        usuario_id=usuario_id,
        lote_id=lote_id,
    )


def ajustar(
    session: Session,
    inscripcion_id: int,
    tipo: CodigoTipo,
    cantidad: Decimal,
    *,
    motivo: str,
    usuario_id: int,
    lote_id: UUID | None = None,
) -> MovimientoPuntos:
    """Corrige una cantidad. Con AJUSTE_PUNTOS, un valor positivo reduce los pendientes."""
    return _agregar_con_regla(
        session,
        inscripcion_id,
        tipo,
        ClaseMovimiento.AJUSTE,
        cantidad,
        fecha=None,
        motivo=_validar_motivo(motivo),
        usuario_id=usuario_id,
        lote_id=lote_id,
    )


def revertir(
    session: Session, movimiento_id: int, *, motivo: str, usuario_id: int
) -> MovimientoPuntos:
    motivo = _validar_motivo(motivo)
    original = session.get(MovimientoPuntos, movimiento_id)
    if original is None:
        raise ReglaDeNegocioError("El movimiento no existe")
    if original.clase == ClaseMovimiento.REVERSO:
        raise ReglaDeNegocioError("Un reverso no se puede revertir; registra un movimiento nuevo")

    inscripcion, periodo = _bloquear_inscripcion(session, original.integrante_periodo_id)
    if session.scalar(
        select(MovimientoPuntos.id).where(MovimientoPuntos.revierte_id == movimiento_id)
    ):
        raise ReglaDeNegocioError("El movimiento ya fue revertido")

    tipo = session.get_one(TipoMovimiento, original.tipo_id)
    regla = _obtener_regla(session, periodo, tipo)
    _validar_maximo_anual(session, inscripcion, periodo, tipo, regla, -original.cantidad)
    return _guardar(
        session,
        MovimientoPuntos(
            integrante_periodo_id=inscripcion.id,
            tipo_id=original.tipo_id,
            clase=ClaseMovimiento.REVERSO,
            cantidad=-original.cantidad,
            peso_aplicado=original.peso_aplicado,
            motivo=motivo,
            revierte_id=original.id,
            creado_por=usuario_id,
        ),
        tipo,
    )


def _agregar_con_regla(
    session: Session,
    inscripcion_id: int,
    codigo: CodigoTipo,
    clase: ClaseMovimiento,
    cantidad: Decimal,
    *,
    fecha: date | None,
    motivo: str | None,
    usuario_id: int,
    lote_id: UUID | None,
) -> MovimientoPuntos:
    _validar_cantidad(codigo, cantidad)
    inscripcion, periodo = _bloquear_inscripcion(session, inscripcion_id)
    tipo = session.scalars(select(TipoMovimiento).where(TipoMovimiento.codigo == codigo)).one()
    regla = _obtener_regla(session, periodo, tipo)
    if clase == ClaseMovimiento.REGISTRO and fecha and periodo.fecha_corte:
        if fecha <= periodo.fecha_corte:
            raise ReglaDeNegocioError(
                f"Las actividades hasta el {periodo.fecha_corte:%d/%m/%Y} ya están incluidas"
                " en la carga del periodo. Registra solo actividades posteriores."
            )
    if regla.cantidad_maxima is not None and fecha and fecha.year != periodo.anio:
        raise ReglaDeNegocioError("La fecha debe corresponder al año del periodo")
    _validar_maximo_anual(session, inscripcion, periodo, tipo, regla, cantidad)
    return _guardar(
        session,
        MovimientoPuntos(
            integrante_periodo_id=inscripcion.id,
            tipo_id=tipo.id,
            clase=clase,
            cantidad=cantidad,
            peso_aplicado=regla.puntos_por_unidad,
            fecha_actividad=fecha,
            motivo=motivo,
            creado_por=usuario_id,
            lote_id=lote_id,
        ),
        tipo,
    )


def _validar_motivo(motivo: str) -> str:
    motivo = motivo.strip()
    if not motivo:
        raise ReglaDeNegocioError("El motivo es obligatorio")
    return motivo


def _validar_cantidad(codigo: CodigoTipo, cantidad: Decimal) -> None:
    if not cantidad.is_finite() or cantidad == 0:
        raise ReglaDeNegocioError("La cantidad debe ser un número distinto de 0")
    # Sin esto, PostgreSQL redondearía los decimales adicionales sin avisar.
    if cantidad % CENTESIMO != 0:
        raise ReglaDeNegocioError("La cantidad admite hasta dos decimales")
    if codigo != CodigoTipo.AJUSTE_PUNTOS and cantidad % 1 != 0:
        raise ReglaDeNegocioError("La cantidad debe ser un número entero")


def _bloquear_inscripcion(
    session: Session, inscripcion_id: int
) -> tuple[IntegrantePeriodo, Periodo]:
    inscripcion = session.get(IntegrantePeriodo, inscripcion_id)
    if inscripcion is None:
        raise ReglaDeNegocioError("La persona no está inscrita en el periodo")
    periodo = bloquear_periodo(session, inscripcion.periodo_id)
    if periodo.estado != EstadoPeriodo.ABIERTO:
        raise ReglaDeNegocioError(
            "El periodo está cerrado; registra la corrección en el periodo abierto"
        )
    # Evita que dos registros simultáneos superen juntos el máximo anual.
    bloquear_integrante(session, inscripcion.integrante_id)
    return inscripcion, periodo


def _obtener_regla(
    session: Session, periodo: Periodo, tipo: TipoMovimiento
) -> ReglaPuntuacion:
    regla = session.scalar(
        select(ReglaPuntuacion).where(
            ReglaPuntuacion.periodo_id == periodo.id, ReglaPuntuacion.tipo_id == tipo.id
        )
    )
    if regla is None:
        raise ReglaDeNegocioError(f"{periodo.codigo} no tiene una regla para {tipo.codigo}")
    return regla


def _validar_maximo_anual(
    session: Session,
    inscripcion: IntegrantePeriodo,
    periodo: Periodo,
    tipo: TipoMovimiento,
    regla: ReglaPuntuacion,
    cantidad: Decimal,
) -> None:
    if regla.cantidad_maxima is None or cantidad < 0:
        return
    total = session.scalars(
        select(func.coalesce(func.sum(MovimientoPuntos.cantidad), 0))
        .join(
            IntegrantePeriodo,
            IntegrantePeriodo.id == MovimientoPuntos.integrante_periodo_id,
        )
        .join(Periodo, Periodo.id == IntegrantePeriodo.periodo_id)
        .where(
            IntegrantePeriodo.integrante_id == inscripcion.integrante_id,
            Periodo.anio == periodo.anio,
            MovimientoPuntos.tipo_id == tipo.id,
        )
    ).one()
    if tipo.codigo == CodigoTipo.FASE_CONTACTO:
        total += session.scalars(
            select(func.coalesce(func.sum(CorteImportado.dias_fase), 0))
            .join(
                IntegrantePeriodo,
                IntegrantePeriodo.id == CorteImportado.integrante_periodo_id,
            )
            .join(Periodo, Periodo.id == IntegrantePeriodo.periodo_id)
            .where(
                IntegrantePeriodo.integrante_id == inscripcion.integrante_id,
                Periodo.anio == periodo.anio,
            )
        ).one()
    if total + cantidad > regla.cantidad_maxima:
        raise ReglaDeNegocioError(
            f"Se supera el máximo anual de {regla.cantidad_maxima.normalize():f} "
            f"para {tipo.nombre}"
        )


def _guardar(
    session: Session, movimiento: MovimientoPuntos, tipo: TipoMovimiento
) -> MovimientoPuntos:
    session.add(movimiento)
    session.flush()
    registrar_auditoria(
        session,
        usuario_id=movimiento.creado_por,
        accion=str(movimiento.clase),
        entidad="movimientos_puntos",
        entidad_id=movimiento.id,
        despues={
            "integrante_periodo_id": movimiento.integrante_periodo_id,
            "tipo": tipo.codigo,
            "cantidad": str(movimiento.cantidad),
            "peso_aplicado": str(movimiento.peso_aplicado),
            "motivo": movimiento.motivo,
            "revierte_id": movimiento.revierte_id,
            "lote_id": str(movimiento.lote_id) if movimiento.lote_id else None,
        },
    )
    return movimiento
