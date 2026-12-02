from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine, pool

import app.models  # noqa: F401  (registers the tables on Base.metadata)
from app.config import get_settings
from app.db import Base

if context.config.config_file_name is not None:
    # Keep the app's own loggers working when migrations run inside the same process (tests).
    fileConfig(context.config.config_file_name, disable_existing_loggers=False)


def run_migrations() -> None:
    # The URL comes from the environment, so no password is ever written in alembic.ini.
    # Only "online" mode (a live database connection) is supported.
    settings = get_settings()
    url = settings.migration_database_url or settings.database_url
    engine = create_engine(url, poolclass=pool.NullPool)

    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=Base.metadata)

        with context.begin_transaction():
            context.run_migrations()


run_migrations()
