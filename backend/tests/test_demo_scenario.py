"""End-to-end demo of `make dev` (PLAN T28): a task created through the API goes
todo → running → review → done with the fake runtime alone (simulated PR opened, then merged),
and the merge leaves an episode in the project memory.

The app runs with its real lifespan, as under uvicorn: the runtime, the fake GitHub client, the
scheduler loop and the outbox loop are built from the settings, as `scripts/dev.sh` sets them
(AUTH_MODE=dev, RUNTIME=fake, FAKE_SIMULATE_PR=true), only with shorter durations. The test only
calls the API. Data is committed, so this module uses the scheduler tests' schema fixtures.
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import Settings
from app.main import create_app
from app.runtime.fake import FakeRuntime
from tests import factories
from tests.test_scheduler import maker, sched_engine  # noqa: F401 - shared fixtures

GROUP = "equipe-demo-e2e"
ALICE = factories.make_user([GROUP], sub="alice")


@pytest.fixture
def settings() -> Settings:
    return Settings(
        env="test",
        database_url=None,
        auth_mode="dev",
        # Fakes only, whatever the shell exports: no real network call in tests.
        runtime="fake",
        github_mode="fake",
        provisioning="fake",
        fake_simulate_pr=True,
        fake_run_seconds=1.0,  # long enough to observe `running` between two polls
        fake_merge_seconds=0.1,
        scheduler_enabled=True,
        scheduler_interval_seconds=0.05,
    )


@pytest.fixture
async def app(
    settings: Settings,
    sched_engine,  # noqa: F811
    maker: async_sessionmaker[AsyncSession],  # noqa: F811 - torn down after the loops stop
) -> AsyncIterator[FastAPI]:
    application = create_app(settings, engine=sched_engine)
    async with application.router.lifespan_context(application):
        yield application


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def get_task(client: httpx.AsyncClient, task_id: str) -> dict[str, Any]:
    response = await client.get(f"/api/tasks/{task_id}", headers=ALICE)
    assert response.status_code == 200, response.text
    return response.json()  # type: ignore[no-any-return]


async def wait_for(client: httpx.AsyncClient, task_id: str, status: str) -> dict[str, Any]:
    """Poll the API until the task reaches `status` (the background loops do the work)."""
    task: dict[str, Any] = {}
    for _ in range(250):
        task = await get_task(client, task_id)
        if task["status"] == status:
            return task
        await asyncio.sleep(0.02)
    raise AssertionError(f"task never reached {status}, still {task.get('status')}")


async def test_task_created_via_api_runs_to_done_and_leaves_an_episode(
    app: FastAPI,
    client: httpx.AsyncClient,
    maker: async_sessionmaker[AsyncSession],  # noqa: F811
) -> None:
    async with maker() as session, session.begin():
        team = await factories.make_team(
            session, slug=f"e2e-{uuid.uuid4().hex[:6]}", oidc_group=GROUP
        )
        project = await factories.make_project(session, team)
        repo = await factories.make_repository(
            session,
            project,
            full_name=f"org/e2e-{uuid.uuid4().hex[:6]}",
            github_repo_id=uuid.uuid4().int % 10**9,
        )
    project_id = str(project.id)
    runtime = app.state.runtime
    assert isinstance(runtime, FakeRuntime)

    created = await client.post(
        f"/api/projects/{project_id}/tasks",
        json={
            "title": "Ajouter un export Parquet",
            "description": "Exporter les résultats au format Parquet.",
            "repository_id": str(repo.id),
        },
        headers=ALICE,
    )
    assert created.status_code == 201, created.text
    task_id = created.json()["id"]
    assert created.json()["status"] == "todo"

    running = await wait_for(client, task_id, "running")
    assert running["attempts"] == 1
    agents = await client.get("/api/agents", params={"project_id": project_id}, headers=ALICE)
    assert [agent["task_id"] for agent in agents.json()] == [task_id]

    done = await wait_for(client, task_id, "done")
    assert done["pr_number"] is not None
    assert done["allowed_transitions"] == []

    events = await client.get(f"/api/tasks/{task_id}/events", headers=ALICE)
    transitions = [
        (event["data"]["from"], event["data"]["to"])
        for event in sorted(events.json(), key=lambda event: event["at"])
        if event["kind"] == "status_changed"
    ]
    assert transitions == [("todo", "running"), ("running", "review"), ("review", "done")]

    memory = await client.get(
        f"/api/projects/{project_id}/memory",
        params={"kind": "episode"},
        headers=ALICE,
    )
    assert memory.status_code == 200, memory.text
    [episode] = memory.json()
    assert episode["source_task_id"] == task_id
    assert episode["status"] == "approved"
    assert episode["source_kind"] == "orchestrator"
    assert "Ajouter un export Parquet" in episode["title"] + episode["content"]

    # The reconciler deletes the finished sandbox, and the cave empties.
    for _ in range(100):
        if runtime.deleted:
            break
        await asyncio.sleep(0.02)
    assert len(runtime.deleted) == 1
    agents = await client.get("/api/agents", params={"project_id": project_id}, headers=ALICE)
    assert agents.json() == []
