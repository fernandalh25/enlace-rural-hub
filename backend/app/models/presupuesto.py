"""Presupuesto: catálogo de fondos y configuración de cada semestre (migración 0006).

Las restricciones CHECK y EXCLUDE están en la migración. El dinero es NUMERIC(14,2);
nunca float. Ver docs/presupuesto/esquema.md.
"""

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    CHAR,
    BigInteger,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Index,
    Numeric,
    SmallInteger,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, declared_attr, mapped_column

from app.db.base import Base

DINERO = Numeric(14, 2)
PRESUPUESTO_PERIODO = "presupuestos_semestrales.periodo_id"


def _id() -> Mapped[int]:
    return mapped_column(BigInteger, Identity(always=True), primary_key=True)


def _periodo() -> Mapped[int]:
    return mapped_column(ForeignKey(PRESUPUESTO_PERIODO, ondelete="RESTRICT"))


class Trazable:
    """Columnas de las tablas que se editan. `*_por` NULL = proceso del sistema."""

    version: Mapped[int] = mapped_column(server_default=text("1"))
    creado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    actualizado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    @declared_attr
    def creado_por(cls) -> Mapped[int | None]:
        return mapped_column(ForeignKey("usuarios.id", ondelete="RESTRICT"))

    @declared_attr
    def actualizado_por(cls) -> Mapped[int | None]:
        return mapped_column(ForeignKey("usuarios.id", ondelete="RESTRICT"))


class ComunidadMicroproyecto(Base):
    __tablename__ = "comunidad_microproyectos"
    __table_args__ = (UniqueConstraint("comunidad_id", "microproyecto_id"),)

    id: Mapped[int] = _id()
    comunidad_id: Mapped[int] = mapped_column(ForeignKey("comunidades.id", ondelete="RESTRICT"))
    microproyecto_id: Mapped[int] = mapped_column(
        ForeignKey("microproyectos.id", ondelete="RESTRICT")
    )
    activo: Mapped[bool] = mapped_column(server_default=text("true"))
    creado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Fondo(Base):
    """Identidad permanente: general de una comunidad (sin MP) o de un MP en ella."""

    __tablename__ = "fondos"
    __table_args__ = (
        ForeignKeyConstraint(
            ["comunidad_id", "microproyecto_id"],
            [
                "comunidad_microproyectos.comunidad_id",
                "comunidad_microproyectos.microproyecto_id",
            ],
            name="fk_fondos_combinacion",
            ondelete="RESTRICT",
        ),
        Index("uq_fondos_microproyecto", "comunidad_id", "microproyecto_id", unique=True),
        Index(
            "uq_fondos_general",
            "comunidad_id",
            unique=True,
            postgresql_where=text("microproyecto_id IS NULL"),
        ),
    )

    id: Mapped[int] = _id()
    comunidad_id: Mapped[int] = mapped_column(ForeignKey("comunidades.id", ondelete="RESTRICT"))
    microproyecto_id: Mapped[int | None] = mapped_column(
        ForeignKey("microproyectos.id", ondelete="RESTRICT")
    )
    tipo: Mapped[str] = mapped_column(String(13))
    creado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class FondoResponsable(Base):
    """Historial de quién administra cada fondo. El vigente no tiene `hasta`."""

    __tablename__ = "fondo_responsables"

    id: Mapped[int] = _id()
    fondo_id: Mapped[int] = mapped_column(ForeignKey("fondos.id", ondelete="RESTRICT"))
    integrante_id: Mapped[int] = mapped_column(
        ForeignKey("integrantes.id", ondelete="RESTRICT"), index=True
    )
    desde: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    hasta: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    asignado_por: Mapped[int | None] = mapped_column(
        ForeignKey("usuarios.id", ondelete="RESTRICT")
    )
    retirado_por: Mapped[int | None] = mapped_column(
        ForeignKey("usuarios.id", ondelete="RESTRICT")
    )
    motivo_retiro: Mapped[str | None] = mapped_column(String(500))


class PresupuestoSemestral(Trazable, Base):
    __tablename__ = "presupuestos_semestrales"

    id: Mapped[int] = _id()
    periodo_id: Mapped[int] = mapped_column(
        ForeignKey("periodos.id", ondelete="RESTRICT"), unique=True
    )
    moneda: Mapped[str] = mapped_column(CHAR(3), server_default=text("'MXN'"))
    cuota_total: Mapped[Decimal] = mapped_column(DINERO)
    num_parcialidades: Mapped[int] = mapped_column(SmallInteger)
    cupo_minimo: Mapped[int] = mapped_column(SmallInteger)
    capacidad_habitual: Mapped[int] = mapped_column(SmallInteger)
    fase_habilitada: Mapped[bool] = mapped_column(server_default=text("false"))
    # Planeación: BORRADOR → APROBADO. El cierre financiero va aparte.
    estado: Mapped[str] = mapped_column(String(9), server_default=text("'BORRADOR'"))
    importacion_id: Mapped[int | None] = mapped_column(
        ForeignKey("importaciones.id", ondelete="RESTRICT")
    )
    aprobado_por: Mapped[int | None] = mapped_column(
        ForeignKey("usuarios.id", ondelete="RESTRICT")
    )
    aprobado_en: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # ABIERTO → CERRADO. No cancela adeudos: se siguen cobrando en otros semestres.
    estado_financiero: Mapped[str] = mapped_column(
        String(7), server_default=text("'ABIERTO'")
    )
    cerrado_por: Mapped[int | None] = mapped_column(
        ForeignKey("usuarios.id", ondelete="RESTRICT")
    )
    cerrado_en: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AperturaCaja(Base):
    """Saldo inicial confirmado por Mesa. Sin fila = saldo desconocido."""

    __tablename__ = "aperturas_caja"

    id: Mapped[int] = _id()
    periodo_id: Mapped[int] = mapped_column(
        ForeignKey(PRESUPUESTO_PERIODO, ondelete="RESTRICT"), unique=True
    )
    saldo_general_inicial: Mapped[Decimal] = mapped_column(DINERO)
    saldo_central: Mapped[Decimal | None] = mapped_column(DINERO)
    saldo_custodia: Mapped[Decimal | None] = mapped_column(DINERO)
    referencia: Mapped[str] = mapped_column(String(200))
    confirmado_por: Mapped[int] = mapped_column(ForeignKey("usuarios.id", ondelete="RESTRICT"))
    confirmado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class VencimientoCuota(Trazable, Base):
    """Parcialidad. Una que cambia se reemplaza por otra versión (migración 0008)."""

    __tablename__ = "vencimientos_cuota"
    __table_args__ = (
        Index(
            "uq_vencimientos_vigente_numero",
            "periodo_id",
            "numero",
            unique=True,
            postgresql_where=text("reemplazado_en IS NULL"),
        ),
        Index(
            "uq_vencimientos_vigente_fecha",
            "periodo_id",
            "fecha_limite",
            unique=True,
            postgresql_where=text("reemplazado_en IS NULL"),
        ),
    )

    id: Mapped[int] = _id()
    periodo_id: Mapped[int] = _periodo()
    numero: Mapped[int] = mapped_column(SmallInteger)
    fecha_limite: Mapped[date]
    monto: Mapped[Decimal] = mapped_column(DINERO)
    reemplazado_en: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TarifaTransporte(Trazable, Base):
    """Una tarifa ya usada no se edita: se reemplaza por una versión nueva."""

    __tablename__ = "tarifas_transporte"
    __table_args__ = (
        UniqueConstraint("periodo_id", "comunidad_id", "tipo_brigada", "plazas", "version"),
        Index(
            "uq_tarifas_transporte_vigente",
            "periodo_id",
            "comunidad_id",
            "tipo_brigada",
            "plazas",
            unique=True,
            postgresql_where=text("reemplazada_en IS NULL"),
        ),
    )

    id: Mapped[int] = _id()
    periodo_id: Mapped[int] = _periodo()
    comunidad_id: Mapped[int] = mapped_column(ForeignKey("comunidades.id", ondelete="RESTRICT"))
    tipo_brigada: Mapped[str] = mapped_column(String(6))
    plazas: Mapped[int] = mapped_column(SmallInteger)
    monto: Mapped[Decimal] = mapped_column(DINERO)
    incluye_iva: Mapped[bool]
    reemplazada_en: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PlanTransporte(Trazable, Base):
    """Cantidad de salidas planeadas. No son salidas con fecha."""

    __tablename__ = "plan_transporte"
    __table_args__ = (UniqueConstraint("periodo_id", "comunidad_id", "tipo_brigada", "plazas"),)

    id: Mapped[int] = _id()
    periodo_id: Mapped[int] = _periodo()
    comunidad_id: Mapped[int] = mapped_column(ForeignKey("comunidades.id", ondelete="RESTRICT"))
    tipo_brigada: Mapped[str] = mapped_column(String(6))
    plazas: Mapped[int] = mapped_column(SmallInteger)
    cantidad: Mapped[int] = mapped_column(SmallInteger)


class Rifa(Trazable, Base):
    __tablename__ = "rifas"
    __table_args__ = (UniqueConstraint("periodo_id", "codigo"),)

    id: Mapped[int] = _id()
    periodo_id: Mapped[int] = _periodo()
    codigo: Mapped[str] = mapped_column(String(10))
    nombre: Mapped[str] = mapped_column(String(120))
    boletos_por_integrante: Mapped[int] = mapped_column(SmallInteger)
    precio_boleto: Mapped[Decimal] = mapped_column(DINERO)
    fecha_anuncio: Mapped[date | None]
    fecha_limite: Mapped[date | None]
    fecha_sorteo: Mapped[date | None]
    estado: Mapped[str] = mapped_column(String(10), server_default=text("'BORRADOR'"))
    # NULL: la meta es boletos × precio × participantes.
    meta_recaudacion: Mapped[Decimal | None] = mapped_column(DINERO)


class FondoPeriodo(Trazable, Base):
    __tablename__ = "fondos_periodo"
    __table_args__ = (UniqueConstraint("fondo_id", "periodo_id"),)

    id: Mapped[int] = _id()
    fondo_id: Mapped[int] = mapped_column(ForeignKey("fondos.id", ondelete="RESTRICT"))
    periodo_id: Mapped[int] = mapped_column(
        ForeignKey(PRESUPUESTO_PERIODO, ondelete="RESTRICT"), index=True
    )
    asignacion_nueva: Mapped[Decimal] = mapped_column(DINERO)
    # Sobrante del semestre anterior. NULL = todavía no se concilia (no es cero).
    arrastre_confirmado: Mapped[Decimal | None] = mapped_column(DINERO)
    arrastre_confirmado_por: Mapped[int | None] = mapped_column(
        ForeignKey("usuarios.id", ondelete="RESTRICT")
    )
    estado: Mapped[str] = mapped_column(String(7), server_default=text("'ACTIVO'"))


class GastoOperativoConfig(Trazable, Base):
    __tablename__ = "gastos_operativos_config"
    __table_args__ = (UniqueConstraint("periodo_id", "codigo"),)

    id: Mapped[int] = _id()
    periodo_id: Mapped[int] = _periodo()
    codigo: Mapped[str] = mapped_column(String(20))
    concepto: Mapped[str] = mapped_column(String(120))
    periodicidad: Mapped[str] = mapped_column(String(7))
    costo_unitario: Mapped[Decimal] = mapped_column(DINERO)
    # Veces que cuenta en el semestre: 6 meses, o 0.5 de un pago anual.
    cantidad_semestre: Mapped[Decimal] = mapped_column(Numeric(6, 2))
    activo: Mapped[bool] = mapped_column(server_default=text("true"))
