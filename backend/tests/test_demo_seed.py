import importlib.util
import json
from collections import Counter
from pathlib import Path
from types import ModuleType

import httpx
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import MemoryEntry, MemoryStatus, Project, Repository, Task, Team
from app.demo_seed import DEMO_TEAM, seed_demo
from tests.factories import make_user

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


def _load_script(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"script_{name}", SCRIPTS / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_export_openapi_contains_task_routes(tmp_path: Path) -> None:
    export = _load_script("export_openapi")
    out = tmp_path / "openapi.json"
    assert export.main(["export_openapi.py", str(out)]) == 0
    document = json.loads(out.read_text())
    assert document["openapi"].startswith("3.")
    assert "/api/projects/{project_id}/tasks" in document["paths"]
    assert "/api/agents" in document["paths"]


async def _count(session: AsyncSession, model: type) -> int:
    return int(await session.scalar(select(func.count()).select_from(model)) or 0)


async def test_seed_is_idempotent(db_session: AsyncSession) -> None:
    assert await seed_demo(db_session) is True
    counts = [await _count(db_session, m) for m in (Team, Project, Repository, Task, MemoryEntry)]

    assert await seed_demo(db_session) is False
    assert [
        await _count(db_session, m) for m in (Team, Project, Repository, Task, MemoryEntry)
    ] == counts


async def test_seed_content(db_session: AsyncSession, app_client: httpx.AsyncClient) -> None:
    await seed_demo(db_session)
    team = await db_session.scalar(select(Team).where(Team.slug == DEMO_TEAM))
    assert team is not None
    projects = (await db_session.scalars(select(Project).where(Project.team_id == team.id))).all()
    assert sorted(p.slug for p in projects) == ["api-stats", "portail"]
    for project in projects:
        repos = await db_session.scalar(
            select(func.count()).select_from(Repository).where(Repository.project_id == project.id)
        )
        assert repos == 2

    tasks = (
        await db_session.scalars(select(Task).where(Task.project_id.in_([p.id for p in projects])))
    ).all()
    assert len(tasks) >= 10
    assert len(Counter(t.status for t in tasks)) >= 5

    entries = (
        await db_session.scalars(select(MemoryEntry).where(MemoryEntry.team_id == team.id))
    ).all()
    assert {MemoryStatus.approved, MemoryStatus.proposed} <= {e.status for e in entries}
    for entry in entries:
        if entry.status is MemoryStatus.proposed:  # agent proposals keep their provenance
            assert entry.source_task_id is not None
            assert entry.source_run_id is not None

    # The default dev user (group equipe-demo) sees the demo through the API.
    member = make_user([DEMO_TEAM])
    listed = (await app_client.get("/api/projects", headers=member)).json()
    assert {"api-stats", "portail"} <= {p["slug"] for p in listed}
    agents = (await app_client.get("/api/agents", headers=member)).json()
    assert {a["activity"] for a in agents} >= {"working", "waiting_review"}
