"""Shared fixtures.

Every test session creates a throwaway schema `test_<short uuid>` in TEST_DATABASE_URL,
applies the migrations there (search_path set on every connection) and drops it at the end.
"""

from __future__ import annotations

import os
import uuid
from collections.abc import AsyncIterator

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.api.deps import get_session
from app.config import Settings
from app.db.migrate import upgrade_head
from app.db.session import make_engine

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")

MISSING_DB_MESSAGE = (
    "TEST_DATABASE_URL is not set. Run `make test` (it reads the CNPG Secret), "
    'or `eval "$(make -s db-env)"` first (after `make db-up`).'
)


def pytest_sessionstart(session: pytest.Session) -> None:
    if not TEST_DATABASE_URL:
        pytest.exit(MISSING_DB_MESSAGE, returncode=2)


def database_url() -> str:
    assert TEST_DATABASE_URL, MISSING_DB_MESSAGE
    return TEST_DATABASE_URL


async def create_schema(name: str) -> None:
    admin = make_engine(database_url())
    try:
        async with admin.begin() as conn:
            await conn.execute(text(f'CREATE SCHEMA "{name}"'))
    finally:
        await admin.dispose()


async def drop_schema(name: str) -> None:
    admin = make_engine(database_url())
    try:
        async with admin.begin() as conn:
            await conn.execute(text(f'DROP SCHEMA IF EXISTS "{name}" CASCADE'))
    finally:
        await admin.dispose()


def new_schema_name() -> str:
    return f"test_{uuid.uuid4().hex[:8]}"


@pytest.fixture(scope="session")
async def db_schema() -> AsyncIterator[str]:
    name = new_schema_name()
    await create_schema(name)
    try:
        yield name
    finally:
        await drop_schema(name)


@pytest.fixture(scope="session")
async def engine(db_schema: str) -> AsyncIterator[AsyncEngine]:
    eng = make_engine(database_url(), schema=db_schema)
    try:
        await upgrade_head(eng)
        yield eng
    finally:
        await eng.dispose()


@pytest.fixture
async def db_session(engine: AsyncEngine) -> AsyncIterator[AsyncSession]:
    """Session inside a transaction rolled back at the end of the test."""
    async with engine.connect() as conn:
        trans = await conn.begin()
        session = AsyncSession(
            bind=conn, expire_on_commit=False, join_transaction_mode="create_savepoint"
        )
        try:
            yield session
        finally:
            await session.close()
            await trans.rollback()


@pytest.fixture
def test_settings() -> Settings:
    return Settings(env="test", auth_mode="dev", database_url=None, scheduler_enabled=False)


@pytest.fixture
async def app(test_settings: Settings, engine: AsyncEngine, db_session: AsyncSession) -> FastAPI:
    """Orchestrator app whose requests share the test's rolled-back session."""
    from app.main import create_app

    application = create_app(test_settings, engine=engine)

    async def _session() -> AsyncIterator[AsyncSession]:
        yield db_session

    application.dependency_overrides[get_session] = _session
    return application


@pytest.fixture
async def app_client(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        yield client
