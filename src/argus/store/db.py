"""Async database access.

Default is SQLite (aiosqlite) so the whole platform runs with zero services;
point ``ARGUS_STORE_URL`` at Postgres (psycopg) for production-style deploys.
Schema is created via ``create_all`` at startup — see ADR-006 for the
Alembic upgrade path in multi-instance deployments.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import event as sa_event
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from argus.config import Settings
from argus.store.models import Base

logger = logging.getLogger(__name__)


def as_utc(dt: datetime) -> datetime:
    """Normalize DB-read datetimes to aware UTC (SQLite returns naive)."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


class Database:
    def __init__(self, settings: Settings) -> None:
        url = settings.store.url
        if url.startswith("sqlite"):
            # Ensure the parent directory exists before sqlite opens the file.
            db_path = url.split("///", 1)[-1]
            if db_path and db_path != ":memory:":
                Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self.engine: AsyncEngine = create_async_engine(url, echo=settings.store.echo)
        if url.startswith("sqlite"):
            # WAL mode: concurrent readers (API) while the pipeline writes.
            # synchronous=NORMAL is SQLite's recommended pairing with WAL —
            # consistent across app crashes; only a power loss may roll back
            # the last commits (acceptable: claims re-form from the bus/lake).
            @sa_event.listens_for(self.engine.sync_engine, "connect")
            def _set_sqlite_pragma(dbapi_conn, _record):  # pragma: no cover
                cursor = dbapi_conn.cursor()
                cursor.execute("PRAGMA journal_mode=WAL")
                cursor.execute("PRAGMA synchronous=NORMAL")
                cursor.execute("PRAGMA busy_timeout=5000")
                cursor.close()

        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)

    async def init(self) -> None:
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        logger.info("database schema ready")

    async def close(self) -> None:
        await self.engine.dispose()

    def session(self) -> AsyncSession:
        return self.sessions()
