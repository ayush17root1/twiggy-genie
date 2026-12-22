"""Async SQLAlchemy engine and session helpers."""

from collections.abc import AsyncIterator
from functools import lru_cache
from typing import Any

from sqlalchemy import event
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.config import get_settings, normalize_database_url


def _attach_sqlite_fk_pragma(engine: AsyncEngine) -> None:
    """Enable foreign-key enforcement on every SQLite connection."""

    @event.listens_for(engine.sync_engine, "connect")
    def _set_sqlite_pragma(dbapi_connection: Any, _connection_record: Any) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA busy_timeout=30000")
        cursor.close()


def create_async_db_engine(database_url: str) -> AsyncEngine:
    """Create an async SQLAlchemy engine for SQLite (aiosqlite) or Postgres (psycopg 3)."""
    url = normalize_database_url(database_url)
    kwargs: dict[str, Any] = {"pool_pre_ping": True}
    if url.startswith("sqlite+aiosqlite"):
        kwargs["connect_args"] = {"timeout": 30}
    elif url.startswith("postgresql+psycopg"):
        # Neon pooled (PgBouncer) connections do not support prepared statements reliably,
        # and serverless Postgres closes idle connections after autosuspend.
        kwargs["pool_recycle"] = 300
        kwargs["connect_args"] = {"prepare_threshold": None}
    engine = create_async_engine(url, **kwargs)
    if url.startswith("sqlite+aiosqlite"):
        _attach_sqlite_fk_pragma(engine)
    return engine


@lru_cache(maxsize=1)
def get_engine() -> AsyncEngine:
    return create_async_db_engine(get_settings().async_database_url)


@lru_cache(maxsize=1)
def get_session_factory() -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(get_engine(), class_=AsyncSession, expire_on_commit=False)


async def get_db() -> AsyncIterator[AsyncSession]:
    """FastAPI dependency yielding an async DB session."""
    async with get_session_factory()() as session:
        yield session
