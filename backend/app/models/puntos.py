"""Semestres, reglas, inscripciones y movimientos de puntos."""

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    Computed,
    DateTime,
    ForeignKey,
    Identity,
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
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

PUNTOS = Numeric(7, 2)


class Periodo(Base):
    """Semestre. Orden cronológico: ORDER BY anio, temporada DESC (P antes que O)."""

    __tablename__ = "periodos"
    __table_args__ = (
        UniqueConstraint("anio", "temporada"),
        Index(
            "uq_periodos_un_abierto",
            "estado",
            unique=True,
            postgresql_where=text("estado = 'ABIERTO'"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    temporada: Mapped[str] = mapped_column(String(1))
    anio: Mapped[int] = mapped_column(SmallInteger)
    codigo: Mapped[str] = mapped_column(
        String(3),
        Computed("temporada || lpad((anio % 100)::text, 2, '0')", persisted=True),
        unique=True,
        nullable=False,
    )
    fecha_inicio: Mapped[date | None]
    fecha_fin: Mapped[date | None]
    # Las actividades hasta esta fecha ya vienen en la carga; no se registran de nuevo.
    fecha_corte: Mapped[date | None]
    puntos_nuevo_ingreso: Mapped[Decimal] = mapped_column(PUNTOS, server_default=text("16"))
    # Puntos que se piden en el semestre; quien debe menos tiene como meta lo que debe.
    meta_semestre: Mapped[Decimal | None] = mapped_column(PUNTOS)
    estado: Mapped[str] = mapped_column(String(10), server_default=text("'PLANEADO'"))


class TipoMovimiento(Base):
    __tablename__ = "tipos_movimiento"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    codigo: Mapped[str] = mapped_column(String(30), unique=True)
    nombre: Mapped[str] = mapped_column(String(80))
    unidad: Mapped[str] = mapped_column(String(10))


class ReglaPuntuacion(Base):
    __tablename__ = "reglas_puntuacion"
    __table_args__ = (UniqueConstraint("periodo_id", "tipo_id"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    periodo_id: Mapped[int] = mapped_column(ForeignKey("periodos.id", ondelete="RESTRICT"))
    tipo_id: Mapped[int] = mapped_column(
        ForeignKey("tipos_movimiento.id", ondelete="RESTRICT")
    )
    puntos_por_unidad: Mapped[Decimal] = mapped_column(PUNTOS)
    cantidad_maxima: Mapped[Decimal | None] = mapped_column(
        PUNTOS, comment="Máximo por persona en el año calendario; NULL = sin máximo"
    )
    # Si la actividad suma al avance del semestre (la fase de contacto, solo en primavera).
    cuenta_para_meta: Mapped[bool] = mapped_column(server_default=text("false"))


class IntegrantePeriodo(Base):
    """Saldo con el que una persona empieza un semestre."""

    __tablename__ = "integrante_periodos"
    __table_args__ = (UniqueConstraint("integrante_id", "periodo_id"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    integrante_id: Mapped[int] = mapped_column(
        ForeignKey("integrantes.id", ondelete="RESTRICT")
    )
    periodo_id: Mapped[int] = mapped_column(
        ForeignKey("periodos.id", ondelete="RESTRICT"), index=True
    )
    puntos_iniciales: Mapped[Decimal] = mapped_column(PUNTOS)
    origen: Mapped[str] = mapped_column(String(12))
    fecha_ingreso: Mapped[date | None]


class LoteMovimientos(Base):
    """Agrupa los movimientos que se registran juntos, por ejemplo, una brigada."""

    __tablename__ = "lotes_movimientos"

    # Lo genera el frontend; repetir el mismo id no crea un lote nuevo.
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    descripcion: Mapped[str] = mapped_column(String(200))
    fecha_actividad: Mapped[date | None]
    creado_por: Mapped[int] = mapped_column(ForeignKey("usuarios.id", ondelete="RESTRICT"))
    creado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    # Brigada o evento compartido con Presupuesto (migración 0007). Opcional.
    actividad_id: Mapped[int | None] = mapped_column(
        ForeignKey("actividades.id", ondelete="RESTRICT"), index=True
    )


class MovimientoPuntos(Base):
    """Actividad o corrección. Nunca se edita ni se borra."""

    __tablename__ = "movimientos_puntos"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    integrante_periodo_id: Mapped[int] = mapped_column(
        ForeignKey("integrante_periodos.id", ondelete="RESTRICT"), index=True
    )
    tipo_id: Mapped[int] = mapped_column(
        ForeignKey("tipos_movimiento.id", ondelete="RESTRICT")
    )
    clase: Mapped[str] = mapped_column(String(10))
    cantidad: Mapped[Decimal] = mapped_column(PUNTOS)
    peso_aplicado: Mapped[Decimal] = mapped_column(PUNTOS)
    puntos: Mapped[Decimal] = mapped_column(
        PUNTOS, Computed("cantidad * peso_aplicado", persisted=True), nullable=False
    )
    fecha_actividad: Mapped[date | None]
    motivo: Mapped[str | None] = mapped_column(String(500))
    revierte_id: Mapped[int | None] = mapped_column(
        ForeignKey("movimientos_puntos.id", ondelete="RESTRICT"), unique=True
    )
    creado_por: Mapped[int] = mapped_column(ForeignKey("usuarios.id", ondelete="RESTRICT"))
    lote_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("lotes_movimientos.id", ondelete="RESTRICT"), index=True
    )
    creado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


# Vista de solo lectura. Está fuera de Base.metadata para que Alembic no la trate como tabla.
saldos_puntos = table(
    "saldos_puntos",
    column("integrante_periodo_id", BigInteger),
    column("integrante_id", BigInteger),
    column("periodo_id", BigInteger),
    column("puntos_iniciales", Numeric),
    column("puntos_acumulados", Numeric),
    column("puntos_pendientes", Numeric),
)
