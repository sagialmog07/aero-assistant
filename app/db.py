from collections.abc import Iterator
from datetime import UTC, datetime
from functools import lru_cache
from typing import Any

from psycopg.abc import Buffer
from psycopg.types.datetime import TimestamptzBinaryLoader, TimestamptzLoader
from sqlalchemy import Engine, MetaData, create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session

from app.config import get_settings

# Predictable constraint names, so a later migration can refer to a constraint by name
# instead of depending on the name the database happened to generate.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    """Base class for all models. Alembic compares its metadata with the real database."""

    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class _UtcText(TimestamptzLoader):
    def load(self, data: Buffer) -> datetime:
        return super().load(data).astimezone(UTC)


class _UtcBinary(TimestamptzBinaryLoader):
    def load(self, data: Buffer) -> datetime:
        return super().load(data).astimezone(UTC)


@event.listens_for(Engine, "connect")
def _read_times_as_utc(connection: Any, _record: object) -> None:
    """Every time read from the database arrives in UTC.

    Otherwise it arrives in the server's own zone, and Python subtracts two times of one
    named zone by the wall clock: across a clock change that is wrong by an hour, and the
    12-hour rest rule with it. Done in the driver, not with `SET TIME ZONE`, which a
    connection pooler would not keep.
    """
    connection.adapters.register_loader("timestamptz", _UtcText)
    connection.adapters.register_loader("timestamptz", _UtcBinary)


@lru_cache
def get_engine() -> Engine:
    """One engine per process, because the engine owns the connection pool.

    Created on first use, so importing the app does not require database settings.
    """
    # pool_pre_ping replaces connections the server closed while they sat idle.
    # hide_parameters keeps saved values (names, reasons) out of error messages.
    # connect_timeout makes an unreachable database fail instead of hanging requests.
    # No prepared statements: a connection pooler (Neon's) may give the next query to
    # another server connection, which has not prepared it.
    return create_engine(
        get_settings().database_url,
        pool_pre_ping=True,
        hide_parameters=True,
        connect_args={"connect_timeout": 10, "prepare_threshold": None},
    )


def get_session() -> Iterator[Session]:
    """One session per request (a FastAPI dependency). The caller decides when to commit."""
    with Session(get_engine()) as session:
        yield session
