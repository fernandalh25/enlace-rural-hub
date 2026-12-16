"""Presupuesto: movimientos financieros (migración 0007).

Las restricciones CHECK, los triggers y las vistas están en la migración. Los saldos se
calculan (vistas `saldos_obligaciones` y `saldos_pagos`), no se guardan. Ver
docs/presupuesto/esquema.md.
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import (
    CHAR,
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Numeric,
    SmallInteger,
    String,
    UniqueConstraint,
    Uuid,
    column,
    func,
    table,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, declared_attr, mapped_column

from app.db.base import Base
from app.models.presupuesto import DINERO, PRESUPUESTO_PERIODO, Trazable, _id


def _usuario() -> Mapped[int | None]:
    return mapped_column(ForeignKey("usuarios.id", ondelete="RESTRICT"))


def _fk(destino: str, **kwargs: Any) -> Any:
    return mapped_column(ForeignKey(destino, ondelete="RESTRICT"), **kwargs)


def _ahora() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now())


class Simulable:
    """`simulado` solo puede ser true en la base de demo (trigger exigir_entorno_demo)."""

    simulado: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))


class Anulable:
    """Anulación: se marca con las tres columnas juntas; nunca se borra."""

    anulado_en: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    motivo_anulacion: Mapped[str | None] = mapped_column(String(500))

    @declared_attr
    def anulado_por(cls) -> Mapped[int | None]:
        return mapped_column(ForeignKey("usuarios.id", ondelete="RESTRICT"))


class Actividad(Simulable, Trazable, Base):
    """Brigada o evento de recaudación, compartida con Voluntariado."""

    __tablename__ = "actividades"

    id: Mapped[int] = _id()
    periodo_id: Mapped[int] = _fk("periodos.id", index=True)
    tipo: Mapped[str] = mapped_column(String(18))
    nombre: Mapped[str] = mapped_column(String(200))
    fecha_inicio: Mapped[date]
    fecha_fin: Mapped[date]
    estado: Mapped[str] = mapped_column(String(10), server_default=text("'PROGRAMADA'"))
    motivo_cancelacion: Mapped[str | None] = mapped_column(String(500))


class SalidaBrigada(Simulable, Trazable, Base):
    __tablename__ = "salidas_brigada"
    __table_args__ = (UniqueConstraint("actividad_id", "comunidad_id"),)

    id: Mapped[int] = _id()
    actividad_id: Mapped[int] = _fk("actividades.id")
    comunidad_id: Mapped[int] = _fk("comunidades.id")
    tipo_brigada: Mapped[str] = mapped_column(String(6))
    plazas: Mapped[int] = mapped_column(SmallInteger)
    fecha_salida: Mapped[date]
    fecha_regreso: Mapped[date]
    participantes: Mapped[int | None] = mapped_column(SmallInteger)
    estado: Mapped[str] = mapped_column(String(10), server_default=text("'PROGRAMADA'"))
    motivo_cancelacion: Mapped[str | None] = mapped_column(String(500))
    tarifa_id: Mapped[int] = _fk("tarifas_transporte.id")
    # Copia de la tarifa al programar: cambiar la tarifa después no cambia lo previsto.
    costo_previsto: Mapped[Decimal] = mapped_column(DINERO)
    costo_real: Mapped[Decimal | None] = mapped_column(DINERO)
    # Precio acordado con el proveedor: ya no sigue los cambios de tarifa (0008).
    precio_confirmado_en: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    precio_confirmado_por: Mapped[int | None] = _usuario()
    # Realizada con menos participantes que el mínimo, autorizada por Mesa (0008).
    excepcion_cupo_motivo: Mapped[str | None] = mapped_column(String(500))
    excepcion_cupo_por: Mapped[int | None] = _usuario()


class CuotaAsignada(Trazable, Base):
    """La cuota de una persona en un semestre (ordinaria, especial o de $0)."""

    __tablename__ = "cuotas_asignadas"
    __table_args__ = (
        UniqueConstraint("integrante_id", "periodo_id"),
        UniqueConstraint("id", "integrante_id", "periodo_id"),
    )

    id: Mapped[int] = _id()
    integrante_id: Mapped[int] = _fk("integrantes.id")
    periodo_id: Mapped[int] = _fk(PRESUPUESTO_PERIODO, index=True)
    tipo: Mapped[str] = mapped_column(String(14))
    monto: Mapped[Decimal] = mapped_column(DINERO)
    motivo: Mapped[str | None] = mapped_column(String(500))
    importacion_id: Mapped[int | None] = _fk("importaciones.id")


class Obligacion(Base):
    """Cargo por persona con el periodo en que se originó. Se cambia con ajustes."""

    __tablename__ = "obligaciones"
    __table_args__ = (
        UniqueConstraint("cuota_asignada_id", "numero"),
        UniqueConstraint("id", "integrante_id"),
        ForeignKeyConstraint(
            ["cuota_asignada_id", "integrante_id", "periodo_id"],
            [
                "cuotas_asignadas.id",
                "cuotas_asignadas.integrante_id",
                "cuotas_asignadas.periodo_id",
            ],
            name="fk_obligaciones_cuota",
            ondelete="RESTRICT",
        ),
    )

    id: Mapped[int] = _id()
    integrante_id: Mapped[int] = _fk("integrantes.id", index=True)
    periodo_id: Mapped[int] = _fk(PRESUPUESTO_PERIODO)
    cuota_asignada_id: Mapped[int] = mapped_column(BigInteger)
    concepto: Mapped[str] = mapped_column(String(5), server_default=text("'CUOTA'"))
    numero: Mapped[int] = mapped_column(SmallInteger)
    vencimiento_id: Mapped[int | None] = _fk("vencimientos_cuota.id")
    fecha_vencimiento: Mapped[date | None]
    monto: Mapped[Decimal] = mapped_column(DINERO)
    importacion_id: Mapped[int | None] = _fk("importaciones.id")
    creado_por: Mapped[int | None] = _usuario()
    creado_en: Mapped[datetime] = _ahora()


class Comprobante(Simulable, Base):
    """Metadatos de un archivo. Los bytes van en el volumen privado de comprobantes."""

    __tablename__ = "comprobantes"

    id: Mapped[int] = _id()
    sha256: Mapped[str] = mapped_column(CHAR(64), unique=True)
    tipo_mime: Mapped[str] = mapped_column(String(100))
    tamano_bytes: Mapped[int]
    ruta: Mapped[str] = mapped_column(String(200), unique=True)
    nombre_original: Mapped[str | None] = mapped_column(String(255))
    integrante_id: Mapped[int | None] = _fk("integrantes.id")
    subido_por: Mapped[int] = _fk("usuarios.id")
    creado_en: Mapped[datetime] = _ahora()


class Pago(Simulable, Anulable, Base):
    """HISTORICO: de una carga, sin fecha ni caja. CAJA: con fecha y un movimiento."""

    __tablename__ = "pagos"
    __table_args__ = (
        UniqueConstraint("id", "integrante_id"),
        UniqueConstraint("importacion_id", "integrante_id", "numero_origen"),
    )

    id: Mapped[int] = _id()
    integrante_id: Mapped[int] = _fk("integrantes.id", index=True)
    origen: Mapped[str] = mapped_column(String(9))
    monto: Mapped[Decimal] = mapped_column(DINERO)
    fecha: Mapped[date | None]
    # Semestre en que se recibió el dinero; NULL si llegó fuera de semestre.
    periodo_recepcion_id: Mapped[int | None] = _fk("periodos.id")
    # Columna del archivo de origen (pago_1 … pago_4) en los pagos históricos.
    numero_origen: Mapped[int | None] = mapped_column(SmallInteger)
    referencia: Mapped[str | None] = mapped_column(String(200))
    nota: Mapped[str | None] = mapped_column(String(500))
    importacion_id: Mapped[int | None] = _fk("importaciones.id")
    creado_por: Mapped[int | None] = _usuario()
    creado_en: Mapped[datetime] = _ahora()


class AplicacionPago(Anulable, Base):
    __tablename__ = "aplicaciones_pago"
    __table_args__ = (
        ForeignKeyConstraint(
            ["pago_id", "integrante_id"],
            ["pagos.id", "pagos.integrante_id"],
            name="fk_aplicaciones_pago",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["obligacion_id", "integrante_id"],
            ["obligaciones.id", "obligaciones.integrante_id"],
            name="fk_aplicaciones_obligacion",
            ondelete="RESTRICT",
        ),
        Index(
            "uq_aplicaciones_vigente",
            "pago_id",
            "obligacion_id",
            unique=True,
            postgresql_where=text("anulado_en IS NULL"),
        ),
    )

    id: Mapped[int] = _id()
    integrante_id: Mapped[int] = mapped_column(BigInteger)
    pago_id: Mapped[int] = mapped_column(BigInteger)
    obligacion_id: Mapped[int] = mapped_column(BigInteger, index=True)
    monto: Mapped[Decimal] = mapped_column(DINERO)
    importacion_id: Mapped[int | None] = _fk("importaciones.id")
    creado_por: Mapped[int | None] = _usuario()
    creado_en: Mapped[datetime] = _ahora()


class AjusteFinanciero(Base):
    """Cambio con signo al saldo de una obligación o de un saldo a favor."""

    __tablename__ = "ajustes_financieros"
    __table_args__ = (
        ForeignKeyConstraint(
            ["obligacion_id", "integrante_id"],
            ["obligaciones.id", "obligaciones.integrante_id"],
            name="fk_ajustes_obligacion",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["pago_id", "integrante_id"],
            ["pagos.id", "pagos.integrante_id"],
            name="fk_ajustes_pago",
            ondelete="RESTRICT",
        ),
    )

    id: Mapped[int] = _id()
    integrante_id: Mapped[int] = mapped_column(BigInteger, index=True)
    obligacion_id: Mapped[int | None] = mapped_column(BigInteger)
    pago_id: Mapped[int | None] = mapped_column(BigInteger)
    tipo: Mapped[str] = mapped_column(String(13))
    monto: Mapped[Decimal] = mapped_column(DINERO)
    saldo_anterior: Mapped[Decimal] = mapped_column(DINERO)
    saldo_posterior: Mapped[Decimal] = mapped_column(DINERO)
    motivo: Mapped[str] = mapped_column(String(500))
    importacion_id: Mapped[int | None] = _fk("importaciones.id")
    creado_por: Mapped[int | None] = _usuario()
    creado_en: Mapped[datetime] = _ahora()


class ReportePago(Simulable, Trazable, Base):
    """Comprobante que sube un voluntario. Al validarse crea un solo pago."""

    __tablename__ = "reportes_pago"
    __table_args__ = (
        ForeignKeyConstraint(
            ["pago_id", "integrante_id"],
            ["pagos.id", "pagos.integrante_id"],
            name="fk_reportes_pago",
            ondelete="RESTRICT",
        ),
    )

    id: Mapped[int] = _id()
    integrante_id: Mapped[int] = _fk("integrantes.id", index=True)
    monto_reportado: Mapped[Decimal] = mapped_column(DINERO)
    fecha_pago: Mapped[date]
    referencia: Mapped[str | None] = mapped_column(String(200))
    comprobante_id: Mapped[int] = _fk("comprobantes.id")
    estado: Mapped[str] = mapped_column(String(9), server_default=text("'PENDIENTE'"))
    revisado_por: Mapped[int | None] = _usuario()
    revisado_en: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    motivo_rechazo: Mapped[str | None] = mapped_column(String(500))
    pago_id: Mapped[int | None] = mapped_column(BigInteger, unique=True)


class SaldoHistorico(Base):
    """Antecedente de alguien fuera del padrón. No suma a ningún total."""

    __tablename__ = "saldos_historicos"
    __table_args__ = (UniqueConstraint("importacion_id", "fila_origen"),)

    id: Mapped[int] = _id()
    periodo_id: Mapped[int] = _fk("periodos.id")
    nombre_origen: Mapped[str] = mapped_column(String(200))
    comunidad_id: Mapped[int | None] = _fk("comunidades.id")
    microproyecto_id: Mapped[int | None] = _fk("microproyectos.id")
    tipo: Mapped[str] = mapped_column(String(7))
    monto: Mapped[Decimal] = mapped_column(DINERO)
    fila_origen: Mapped[int | None]
    situacion: Mapped[str | None] = mapped_column(String(40))
    nota: Mapped[str | None] = mapped_column(String(500))
    integrante_id: Mapped[int | None] = _fk("integrantes.id")
    ligado_por: Mapped[int | None] = _usuario()
    ligado_en: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    pago_id: Mapped[int | None] = _fk("pagos.id", unique=True)
    importacion_id: Mapped[int] = _fk("importaciones.id")
    creado_en: Mapped[datetime] = _ahora()


class RifaParticipacion(Trazable, Base):
    """Compromiso de una persona con una rifa. No es deuda."""

    __tablename__ = "rifa_participaciones"
    __table_args__ = (
        UniqueConstraint("rifa_id", "integrante_id"),
        UniqueConstraint("id", "rifa_id"),
    )

    id: Mapped[int] = _id()
    rifa_id: Mapped[int] = _fk("rifas.id")
    integrante_id: Mapped[int] = _fk("integrantes.id", index=True)
    boletos_asignados: Mapped[int] = mapped_column(SmallInteger)
    boletos_vendidos: Mapped[int | None] = mapped_column(SmallInteger)
    estado: Mapped[str] = mapped_column(String(9), server_default=text("'PENDIENTE'"))
    # Cumplido según Mesa, sin detalle de boletos ni ingresos (O26).
    cumplimiento_historico: Mapped[bool] = mapped_column(server_default=text("false"))
    importacion_id: Mapped[int | None] = _fk("importaciones.id")


class Ingreso(Simulable, Anulable, Base):
    """Rifas, donativos y ventas de eventos (las cuotas van en `pagos`)."""

    __tablename__ = "ingresos"
    __table_args__ = (
        ForeignKeyConstraint(
            ["rifa_participacion_id", "rifa_id"],
            ["rifa_participaciones.id", "rifa_participaciones.rifa_id"],
            name="fk_ingresos_participacion",
            ondelete="RESTRICT",
        ),
    )

    id: Mapped[int] = _id()
    tipo: Mapped[str] = mapped_column(String(12))
    monto: Mapped[Decimal] = mapped_column(DINERO)
    fecha: Mapped[date]
    periodo_id: Mapped[int | None] = _fk("periodos.id")
    descripcion: Mapped[str] = mapped_column(String(500))
    rifa_id: Mapped[int | None] = _fk("rifas.id")
    rifa_participacion_id: Mapped[int | None] = mapped_column(BigInteger)
    actividad_id: Mapped[int | None] = _fk("actividades.id")
    comprobante_id: Mapped[int | None] = _fk("comprobantes.id")
    creado_por: Mapped[int] = _fk("usuarios.id")
    creado_en: Mapped[datetime] = _ahora()


class Gasto(Simulable, Anulable, Trazable, Base):
    __tablename__ = "gastos"

    id: Mapped[int] = _id()
    categoria: Mapped[str] = mapped_column(String(21))
    monto: Mapped[Decimal] = mapped_column(DINERO)
    fecha: Mapped[date]
    periodo_id: Mapped[int | None] = _fk("periodos.id")
    descripcion: Mapped[str] = mapped_column(String(500))
    proveedor: Mapped[str | None] = mapped_column(String(200))
    comprobante_id: Mapped[int | None] = _fk("comprobantes.id")
    comprobacion: Mapped[str] = mapped_column(String(10), server_default=text("'PENDIENTE'"))
    comprobado_por: Mapped[int | None] = _usuario()
    comprobado_en: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AsignacionGasto(Base):
    """A qué se carga un gasto. La suma de sus asignaciones es igual al importe."""

    __tablename__ = "asignaciones_gasto"

    id: Mapped[int] = _id()
    gasto_id: Mapped[int] = _fk("gastos.id", index=True)
    monto: Mapped[Decimal] = mapped_column(DINERO)
    fondo_periodo_id: Mapped[int | None] = _fk("fondos_periodo.id", index=True)
    salida_brigada_id: Mapped[int | None] = _fk("salidas_brigada.id", index=True)
    actividad_id: Mapped[int | None] = _fk("actividades.id")
    gasto_operativo_id: Mapped[int | None] = _fk("gastos_operativos_config.id")
    creado_en: Mapped[datetime] = _ahora()


class Reembolso(Simulable, Trazable, Base):
    """APROBADO = comprometido. Al pagarse crea un gasto."""

    __tablename__ = "reembolsos"

    id: Mapped[int] = _id()
    solicitante_id: Mapped[int] = _fk("integrantes.id")
    fondo_periodo_id: Mapped[int] = _fk("fondos_periodo.id", index=True)
    monto: Mapped[Decimal] = mapped_column(DINERO)
    concepto: Mapped[str] = mapped_column(String(500))
    fecha_gasto: Mapped[date]
    comprobante_id: Mapped[int] = _fk("comprobantes.id")
    estado: Mapped[str] = mapped_column(String(9), server_default=text("'PENDIENTE'"))
    revisado_por: Mapped[int | None] = _usuario()
    revisado_en: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    motivo_rechazo: Mapped[str | None] = mapped_column(String(500))
    gasto_id: Mapped[int | None] = _fk("gastos.id", unique=True)


class AsignacionFondo(Simulable, Base):
    """Asignación adicional a un fondo (donativo, reasignación o corrección)."""

    __tablename__ = "asignaciones_fondo"

    id: Mapped[int] = _id()
    fondo_periodo_id: Mapped[int] = _fk("fondos_periodo.id", index=True)
    monto: Mapped[Decimal] = mapped_column(DINERO)
    origen: Mapped[str] = mapped_column(String(12))
    ingreso_id: Mapped[int | None] = _fk("ingresos.id")
    motivo: Mapped[str] = mapped_column(String(500))
    creado_por: Mapped[int] = _fk("usuarios.id")
    creado_en: Mapped[datetime] = _ahora()


class MovimientoCaja(Simulable, Base):
    """Libro único de caja. Una corrección es otro movimiento con `revierte_id`."""

    __tablename__ = "movimientos_caja"
    __table_args__ = (
        Index(
            "uq_movimientos_pago",
            "pago_id",
            unique=True,
            postgresql_where=text("revierte_id IS NULL"),
        ),
        Index(
            "uq_movimientos_ingreso",
            "ingreso_id",
            unique=True,
            postgresql_where=text("revierte_id IS NULL"),
        ),
        Index(
            "uq_movimientos_gasto",
            "gasto_id",
            unique=True,
            postgresql_where=text("revierte_id IS NULL"),
        ),
    )

    id: Mapped[int] = _id()
    fecha: Mapped[date] = mapped_column(index=True)
    periodo_id: Mapped[int | None] = _fk("periodos.id")
    tipo: Mapped[str] = mapped_column(String(10))
    monto: Mapped[Decimal] = mapped_column(DINERO)
    cuenta: Mapped[str] = mapped_column(String(8))
    custodio_id: Mapped[int | None] = _fk("integrantes.id")
    fondo_periodo_id: Mapped[int | None] = _fk("fondos_periodo.id")
    pago_id: Mapped[int | None] = _fk("pagos.id")
    ingreso_id: Mapped[int | None] = _fk("ingresos.id")
    gasto_id: Mapped[int | None] = _fk("gastos.id")
    revierte_id: Mapped[int | None] = _fk("movimientos_caja.id", unique=True)
    referencia: Mapped[str | None] = mapped_column(String(200))
    comprobante_id: Mapped[int | None] = _fk("comprobantes.id")
    nota: Mapped[str | None] = mapped_column(String(500))
    creado_por: Mapped[int] = _fk("usuarios.id")
    creado_en: Mapped[datetime] = _ahora()


class ClaveIdempotencia(Base):
    __tablename__ = "claves_idempotencia"

    usuario_id: Mapped[int] = mapped_column(
        ForeignKey("usuarios.id", ondelete="RESTRICT"), primary_key=True
    )
    clave: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    operacion: Mapped[str] = mapped_column(String(60))
    hash_solicitud: Mapped[str] = mapped_column(CHAR(64))
    estado_http: Mapped[int] = mapped_column(SmallInteger)
    respuesta: Mapped[dict[str, Any]] = mapped_column(JSONB)
    creado_en: Mapped[datetime] = _ahora()


class RevisionPresupuesto(Base):
    """Aprobación, revisión extraordinaria o cierre, con la línea base de ese momento."""

    __tablename__ = "revisiones_presupuesto"
    __table_args__ = (UniqueConstraint("periodo_id", "numero"),)

    id: Mapped[int] = _id()
    periodo_id: Mapped[int] = _fk(PRESUPUESTO_PERIODO)
    numero: Mapped[int] = mapped_column(SmallInteger)
    tipo: Mapped[str] = mapped_column(String(10))
    motivo: Mapped[str | None] = mapped_column(String(500))
    linea_base: Mapped[dict[str, Any]] = mapped_column(JSONB)
    cambios: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    creado_por: Mapped[int | None] = _usuario()
    creado_en: Mapped[datetime] = _ahora()


class SupuestoProyeccion(Trazable, Base):
    """Supuesto simulado de la proyección (solo en la demo). No es dinero."""

    __tablename__ = "supuestos_proyeccion"
    __table_args__ = (UniqueConstraint("periodo_id", "codigo"),)

    id: Mapped[int] = _id()
    periodo_id: Mapped[int] = _fk(PRESUPUESTO_PERIODO)
    codigo: Mapped[str] = mapped_column(String(40))
    nombre: Mapped[str] = mapped_column(String(120))
    descripcion: Mapped[str | None] = mapped_column(String(500))
    monto: Mapped[Decimal] = mapped_column(DINERO)
    activo: Mapped[bool] = mapped_column(server_default=text("true"))
    simulado: Mapped[bool] = mapped_column(server_default=text("true"))


# Vistas de solo lectura, fuera de Base.metadata para que Alembic no las trate como tablas.
saldos_obligaciones = table(
    "saldos_obligaciones",
    column("obligacion_id", BigInteger),
    column("integrante_id", BigInteger),
    column("periodo_id", BigInteger),
    column("cuota_asignada_id", BigInteger),
    column("numero", SmallInteger),
    column("fecha_vencimiento"),
    column("monto", Numeric),
    column("ajustes", Numeric),
    column("pagado", Numeric),
    column("pendiente", Numeric),
)

saldos_pagos = table(
    "saldos_pagos",
    column("pago_id", BigInteger),
    column("integrante_id", BigInteger),
    column("origen", String),
    column("periodo_recepcion_id", BigInteger),
    column("fecha"),
    column("monto", Numeric),
    column("anulado", Boolean),
    column("ajustes", Numeric),
    column("aplicado", Numeric),
    column("disponible", Numeric),
)
