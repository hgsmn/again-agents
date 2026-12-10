"""Alembic environment.

Two ways to run migrations:
- CLI (`alembic upgrade head`): the URL is read from DATABASE_URL;
  `-x schema=<name>` sets search_path.
- Programmatic (`app.db.migrate`): a sync connection is passed in `config.attributes["connection"]`.
"""

from __future__ import annotations

import asyncio

from alembic import context
from sqlalchemy.engine import Connection

from app.config import get_settings
from app.db import models  # noqa: F401  (registers tables on the metadata)
from app.db.base import Base
from app.db.session import make_engine

config = context.config
target_metadata = Base.metadata


def _run(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata)
    with context.begin_transaction():
        context.run_migrations()


async def _run_async() -> None:
    url = get_settings().database_url
    if url is None:
        raise RuntimeError("DATABASE_URL is not set (see `make db-env`)")
    schema = context.get_x_argument(as_dictionary=True).get("schema")
    engine = make_engine(url.get_secret_value(), schema=schema)
    async with engine.connect() as connection:
        await connection.run_sync(_run)
        await connection.commit()
    await engine.dispose()


if context.is_offline_mode():
    raise RuntimeError("Offline migrations are not supported")

existing = config.attributes.get("connection")
if existing is not None:
    _run(existing)
else:
    asyncio.run(_run_async())
