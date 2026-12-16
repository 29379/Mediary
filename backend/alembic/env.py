"""Alembic environment: online migrations against Mediary's SQLite database."""

from logging.config import fileConfig

from alembic import context

from mediary.config import load_settings
from mediary.db import create_db_engine, database_url
from mediary.db.registry import load_metadata

config = context.config
if config.config_file_name is not None and config.attributes.get("configure_logger", True):
    fileConfig(config.config_file_name)

url = config.get_main_option("sqlalchemy.url") or database_url(load_settings().data_dir)
engine = create_db_engine(url)

with engine.connect() as connection:
    context.configure(
        connection=connection,
        target_metadata=load_metadata(),
        render_as_batch=True,  # SQLite needs table rebuilds for most ALTERs
    )
    with context.begin_transaction():
        context.run_migrations()
engine.dispose()
