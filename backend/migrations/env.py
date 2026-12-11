from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine

import app.models  # noqa: F401  (registra todas las tablas)
from app.core.config import Settings
from app.db.base import Base

fileConfig(context.config.config_file_name)

if context.is_offline_mode():
    raise RuntimeError("Las migraciones se ejecutan conectadas a la base")

with create_engine(Settings().owner_url).connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()
