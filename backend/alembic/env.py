"""Async Alembic environment configuration with automatic model discovery."""

from __future__ import annotations

import asyncio
import importlib
import os
import pkgutil
import sys
from logging.config import fileConfig
from pathlib import Path
from typing import Any

from alembic import context
from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

# Ensure backend/ is importable regardless of where alembic is invoked from
BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)


def _resolve_database_url() -> str:
    """Resolve async PostgreSQL URL from app settings, env var, or alembic.ini."""
    url: str | None = None
    try:
        from app.core.config import settings

        url = getattr(settings, "DATABASE_URL", None)
    except Exception:
        url = None

    if not url:
        url = os.getenv("DATABASE_URL") or config.get_main_option("sqlalchemy.url")

    if url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+asyncpg://", 1)
    elif url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql+asyncpg://", 1)
    elif "+psycopg2" in url:
        url = url.replace("+psycopg2", "+asyncpg")
    return url


def _load_target_metadata() -> Any:
    """Import SQLAlchemy Base and all ORM model submodules for autogenerate."""
    base_cls: Any = None
    for candidate in ("app.models.base", "app.models", "app.core.database", "app.db.base"):
        try:
            mod = importlib.import_module(candidate)
            if hasattr(mod, "Base"):
                base_cls = getattr(mod, "Base")
                break
        except Exception:
            continue

    # Import all submodules inside app.models so every table registers on Base.metadata
    try:
        models_pkg = importlib.import_module("app.models")
        if hasattr(models_pkg, "__path__"):
            for _, mod_name, _ in pkgutil.walk_packages(
                models_pkg.__path__, prefix="app.models."
            ):
                importlib.import_module(mod_name)
    except Exception:
        pass

    return getattr(base_cls, "metadata", None)


target_metadata = _load_target_metadata()
config.set_main_option("sqlalchemy.url", _resolve_database_url())


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode without creating a live DBAPI connection."""
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
        compare_server_default=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    """Execute migrations synchronously within an async connection callback."""
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
        compare_server_default=True,
    )

    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    """Create an async SQLAlchemy engine and run migrations inside a connection."""
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)

    await connectable.dispose()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode via asyncio."""
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
