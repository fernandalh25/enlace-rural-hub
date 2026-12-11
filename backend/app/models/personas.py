"""Personas, cuentas, roles y microproyectos.

Las restricciones CHECK y EXCLUDE y los triggers están en las migraciones.
"""

from datetime import date, datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, Identity, String, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Comunidad(Base):
    __tablename__ = "comunidades"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    nombre: Mapped[str] = mapped_column(String(100), unique=True)


class Microproyecto(Base):
    __tablename__ = "microproyectos"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    codigo: Mapped[str] = mapped_column(String(20), unique=True)


class Integrante(Base):
    """Toda persona que lleva puntos: voluntariado, coordinaciones y Mesa."""

    __tablename__ = "integrantes"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    nombre: Mapped[str] = mapped_column(String(200))
    nombre_normalizado: Mapped[str] = mapped_column(String(200), index=True)
    comunidad_id: Mapped[int] = mapped_column(
        ForeignKey("comunidades.id", ondelete="RESTRICT"), index=True
    )
    activo: Mapped[bool] = mapped_column(server_default=text("true"))
    creado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    actualizado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class Usuario(Base):
    __tablename__ = "usuarios"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    # NULL solo en cuentas de administración (ck_usuarios_administracion).
    integrante_id: Mapped[int | None] = mapped_column(
        ForeignKey("integrantes.id", ondelete="RESTRICT"), unique=True
    )
    es_administracion: Mapped[bool] = mapped_column(server_default=text("false"))
    email: Mapped[str] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    debe_cambiar_password: Mapped[bool] = mapped_column(server_default=text("true"))
    activo: Mapped[bool] = mapped_column(server_default=text("true"))
    creado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Rol(Base):
    __tablename__ = "roles"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    codigo: Mapped[str] = mapped_column(String(30), unique=True)
    nombre: Mapped[str] = mapped_column(String(60))


class IntegranteRol(Base):
    """Historial de roles. El rol vigente es el que no tiene `hasta`."""

    __tablename__ = "integrante_roles"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    integrante_id: Mapped[int] = mapped_column(
        ForeignKey("integrantes.id", ondelete="RESTRICT")
    )
    rol_id: Mapped[int] = mapped_column(ForeignKey("roles.id", ondelete="RESTRICT"))
    desde: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    hasta: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    asignado_por: Mapped[int | None] = mapped_column(
        ForeignKey("usuarios.id", ondelete="RESTRICT")
    )


class IntegranteMicroproyecto(Base):
    """Historial de microproyectos. El vigente es el que no tiene `hasta`."""

    __tablename__ = "integrante_microproyectos"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    integrante_id: Mapped[int] = mapped_column(
        ForeignKey("integrantes.id", ondelete="RESTRICT")
    )
    microproyecto_id: Mapped[int] = mapped_column(
        ForeignKey("microproyectos.id", ondelete="RESTRICT")
    )
    desde: Mapped[date]
    hasta: Mapped[date | None]
