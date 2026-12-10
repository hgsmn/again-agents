from datetime import UTC, datetime, timedelta

import httpx
from alembic import command
from sqlalchemy import select, text
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.config import Settings
from app.db.migrate import alembic_config, is_up_to_date, upgrade_head
from app.db.models import AgentProfile, MemoryEntry, MemoryKind, MemoryScope, MemorySourceKind, Team
from app.db.session import make_engine
from app.main import create_app
from tests.conftest import create_schema, database_url, drop_schema, new_schema_name


async def test_migrations_on_empty_schema_seed_worker_profile() -> None:
    name = new_schema_name()
    await create_schema(name)
    eng = make_engine(database_url(), schema=name)
    try:
        assert not await is_up_to_date(eng)
        await upgrade_head(eng)
        assert await is_up_to_date(eng)
        async with AsyncSession(eng) as session:
            profiles = (await session.scalars(select(AgentProfile))).all()
        assert len(profiles) == 1
        worker = profiles[0]
        assert worker.project_id is None
        assert worker.role == "worker"
        assert worker.image == "agents-platform/agent:dev"
        assert worker.policy_template == "worker.yaml.j2"
        assert worker.model == "default"
        assert worker.timeout_minutes == 60
        assert worker.command == ["/opt/agent/run.sh"]

        def _downgrade(connection: Connection) -> None:
            cfg = alembic_config()
            cfg.attributes["connection"] = connection
            command.downgrade(cfg, "base")

        async with eng.begin() as conn:
            await conn.run_sync(_downgrade)
            tables = await conn.scalar(
                text(
                    "SELECT count(*) FROM information_schema.tables "
                    "WHERE table_schema = :s AND table_name <> 'alembic_version'"
                ),
                {"s": name},
            )
        assert tables == 0
    finally:
        await eng.dispose()
        await drop_schema(name)


async def test_session_schema_is_isolated(engine: AsyncEngine, db_schema: str) -> None:
    assert db_schema.startswith("test_")
    async with engine.connect() as conn:
        assert await conn.scalar(text("SELECT current_schema()")) == db_schema


async def test_memory_search_column_is_generated(db_session: AsyncSession) -> None:
    team = Team(slug="equipe-a", name="A", oidc_group="equipe-a", openshell_workspace="equipe-a")
    db_session.add(team)
    await db_session.flush()
    entry = MemoryEntry(
        team_id=team.id,
        project_id=None,
        scope=MemoryScope.team,
        kind=MemoryKind.convention,
        title="Run ruff before committing",
        content="Lint configuration lives in pyproject",
        tags=["python-lint"],
        source_kind=MemorySourceKind.human,
        created_by="someone",
        expires_at=datetime.now(UTC) + timedelta(days=1),
    )
    db_session.add(entry)
    await db_session.flush()
    hit = await db_session.scalar(
        text("SELECT count(*) FROM memory_entries WHERE search @@ to_tsquery('simple', :q)"),
        {"q": "python-lint"},
    )
    assert hit == 1


async def test_readyz(engine: AsyncEngine) -> None:
    app = create_app(Settings(), engine=engine)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/readyz")
    assert response.status_code == 200
    assert response.json() == {"status": "ready"}


async def test_readyz_without_migrations() -> None:
    name = new_schema_name()
    await create_schema(name)
    eng = make_engine(database_url(), schema=name)
    try:
        app = create_app(Settings(), engine=eng)
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/readyz")
        assert response.status_code == 503
        assert response.json() == {"status": "migrations_pending"}
    finally:
        await eng.dispose()
        await drop_schema(name)
