"""Todos los datos de estas pruebas son ficticios.

Las pruebas se conectan como `enlace_app`, así que también comprueban sus permisos.
Cada una se revierte al terminar.
"""

from collections.abc import Callable, Iterator
from datetime import date

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models import (
    Comunidad,
    Integrante,
    IntegrantePeriodo,
    Microproyecto,
    Periodo,
    Usuario,
)
from app.services.integrantes import crear_integrante


@pytest.fixture(scope="session")
def engine() -> Iterator[Engine]:
    settings = Settings()
    if not settings.db_name.endswith("_test"):
        pytest.exit("Las pruebas solo pueden usar una base terminada en _test", returncode=2)
    engine = create_engine(settings.app_url)
    yield engine
    engine.dispose()


@pytest.fixture
def session(engine: Engine) -> Iterator[Session]:
    """Los commit de la API solo cierran un savepoint; al final se revierte todo."""
    with engine.connect() as conexion:
        transaccion = conexion.begin()
        session = Session(bind=conexion, join_transaction_mode="create_savepoint")
        yield session
        session.close()
        transaccion.rollback()


@pytest.fixture
def o26(session: Session) -> Periodo:
    return session.scalars(select(Periodo).where(Periodo.codigo == "O26")).one()


@pytest.fixture
def crear(session: Session, o26: Periodo) -> Callable[[str], Integrante]:
    def _crear(nombre: str) -> Integrante:
        return crear_integrante(
            session,
            nombre=nombre,
            comunidad_id=session.scalars(
                select(Comunidad.id).where(Comunidad.nombre == "Saucillo")
            ).one(),
            microproyecto_id=session.scalars(
                select(Microproyecto.id).where(Microproyecto.codigo == "DIA")
            ).one(),
            periodo_id=o26.id,
            fecha_ingreso=date(2026, 8, 10),
            usuario_id=None,
        )

    return _crear


@pytest.fixture
def persona(crear: Callable[[str], Integrante]) -> Integrante:
    return crear("Persona Ficticia Uno")


@pytest.fixture
def inscripcion(session: Session, persona: Integrante) -> IntegrantePeriodo:
    return session.scalars(
        select(IntegrantePeriodo).where(IntegrantePeriodo.integrante_id == persona.id)
    ).one()


@pytest.fixture
def usuario(session: Session, crear: Callable[[str], Integrante]) -> Usuario:
    usuario = Usuario(
        integrante_id=crear("Cuenta Ficticia").id,
        email="cuenta@example.com",
        password_hash="no-es-un-hash-real",
    )
    session.add(usuario)
    session.flush()
    return usuario
