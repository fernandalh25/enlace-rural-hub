from functools import lru_cache

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings


@lru_cache
def _fabrica() -> sessionmaker[Session]:
    engine = create_engine(Settings().app_url, pool_pre_ping=True)
    return sessionmaker(engine)


def nueva_sesion() -> Session:
    """Sesión con el usuario limitado. Quien la abre decide cuándo hacer commit."""
    return _fabrica()()
