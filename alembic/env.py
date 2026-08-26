"""Alembic environment: target metadata comes from argus.store.models.

The database URL is read from ARGUS_STORE_URL (same setting the app uses),
falling back to the default SQLite path — no credentials in this file.
Both SQLite (aiosqlite) and Postgres (asyncpg) URLs are async dialects, so
the online mode drives migrations through ``async_engine_from_config``.
"""

from __future__ import annotations

import asyncio
import os
from logging.config import fileConfig

from alembic import context
from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

from argus.store.models import Base

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

url = os.environ.get("ARGUS_STORE_URL", "sqlite+aiosqlite:///./data/argus.db")
config.set_main_option("sqlalchemy.url", url)

target_metadata = Base


def run_migrations_offline() -> None:
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        render_as_batch=True,  # SQLite-friendly ALTERs
    )
    with context.begin_transaction():
        context.run_migrations()


def _do_run_migrations(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        render_as_batch=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    async def _run() -> None:
        connectable = async_engine_from_config(
            config.get_section(config.config_ini_section, {}),
            prefix="sqlalchemy.",
            poolclass=pool.NullPool,
        )
        try:
            async with connectable.connect() as connection:
                await connection.run_sync(_do_run_migrations)
        finally:
            await connectable.dispose()

    asyncio.run(_run())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
