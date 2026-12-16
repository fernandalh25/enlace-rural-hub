"""Importaciones y auditoría."""

from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.puntos import PUNTOS


class Importacion(Base):
    __tablename__ = "importaciones"
    __table_args__ = (
        Index(
            "uq_importaciones_completada",
            "periodo_id",
            unique=True,
            postgresql_where=text("estado = 'COMPLETADA' AND tipo = 'PUNTOS'"),
        ),
        # La carga histórica de cuotas se hace una sola vez por periodo.
        Index(
            "uq_importaciones_cuotas",
            "periodo_id",
            unique=True,
            postgresql_where=text("estado = 'COMPLETADA' AND tipo = 'CUOTAS'"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    periodo_id: Mapped[int] = mapped_column(ForeignKey("periodos.id", ondelete="RESTRICT"))
    commit_sha: Mapped[str] = mapped_column(String(64))
    checksum_sha256: Mapped[str] = mapped_column(String(64))
    estado: Mapped[str] = mapped_column(String(10))
    # PUNTOS y CUOTAS: una carga completada por periodo. PRESUPUESTO: se recarga en borrador.
    tipo: Mapped[str] = mapped_column(String(11), server_default=text("'PUNTOS'"))
    filas_leidas: Mapped[int]
    reporte: Mapped[dict[str, Any]] = mapped_column(JSONB)
    ejecutada_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class CorteImportado(Base):
    """Valores originales del archivo. Solo historial: no se suman al saldo.

    Los conteos aceptan NULL para distinguir una celda vacía de un 0.
    """

    __tablename__ = "cortes_importados"
    __table_args__ = (UniqueConstraint("importacion_id", "fila_origen"),)

    integrante_periodo_id: Mapped[int] = mapped_column(
        ForeignKey("integrante_periodos.id", ondelete="RESTRICT"),
        primary_key=True,
        autoincrement=False,
    )
    importacion_id: Mapped[int] = mapped_column(
        ForeignKey("importaciones.id", ondelete="RESTRICT")
    )
    fila_origen: Mapped[int]
    inicio_origen: Mapped[Decimal] = mapped_column(PUNTOS)
    debes_origen: Mapped[Decimal] = mapped_column(PUNTOS)
    realizados_origen: Mapped[Decimal] = mapped_column(PUNTOS)
    simples: Mapped[int | None]
    dobles: Mapped[int | None]
    recaudaciones: Mapped[int | None]
    ausencias_eventos: Mapped[int | None]
    ausencias_simples: Mapped[int | None]
    ausencias_dobles: Mapped[int | None]
    dias_fase: Mapped[int | None]


class Auditoria(Base):
    __tablename__ = "auditoria"
    __table_args__ = (Index("ix_auditoria_entidad", "entidad", "entidad_id"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    # NULL: proceso del sistema, como la importación inicial.
    usuario_id: Mapped[int | None] = mapped_column(
        ForeignKey("usuarios.id", ondelete="RESTRICT")
    )
    accion: Mapped[str] = mapped_column(String(50))
    entidad: Mapped[str] = mapped_column(String(50))
    entidad_id: Mapped[int] = mapped_column(BigInteger)
    antes: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    despues: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    creado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
