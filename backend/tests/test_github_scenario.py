"""End-to-end GitHub scenario (TESTING.md, scenarios 2 and 3).

Issue labelled by a maintainer → task → run (FakeRuntime) → simulated PR → review → merge → done,
with the outgoing labels and comments checked in the fake GitHub. Data is committed, so this module
uses the scheduler tests' dedicated schema fixtures.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import AsyncIterator

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import Settings
from app.db.models import MemoryEntry, MemoryStatus, Repository, Run, Task, TaskStatus
from app.github.fake import FakeGitHubClient
from app.github.webhooks import sign
from app.github.worker import OutboxWorker
from app.main import _fake_pr_hook, create_app
from app.runtime.fake import FakeRuntime
from app.scheduler.service import Scheduler
from tests import factories
from tests.test_scheduler import maker, sched_engine  # noqa: F401 - shared fixtures

SECRET = "scenario-secret"
REPO_ID = 515151


@pytest.fixture
async def runtime() -> AsyncIterator[FakeRuntime]:
    fake = FakeRuntime(run_seconds=3600, simulate_pr=True, merge_seconds=0.05)
    yield fake
    await fake.aclose()


@pytest.fixture
def github() -> FakeGitHubClient:
    return FakeGitHubClient()


@pytest.fixture
def settings() -> Settings:
    return Settings(
        env="test",
        database_url=None,
        scheduler_enabled=False,
        github_webhook_secret=SECRET,
        litellm_public_host="litellm.example.org",
    )


@pytest.fixture
async def app(
    settings: Settings,
    sched_engine,  # noqa: F811
    maker: async_sessionmaker[AsyncSession],  # noqa: F811
    runtime: FakeRuntime,
    github: FakeGitHubClient,
) -> FastAPI:
    application = create_app(settings, engine=sched_engine, runtime=runtime, github=github)
    runtime.pr_hook = _fake_pr_hook(application, maker)
    return application


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def make_repo(maker: async_sessionmaker[AsyncSession]) -> Repository:  # noqa: F811
    async with maker() as session, session.begin():
        project = await factories.make_project(session)
        return await factories.make_repository(
            session, project, full_name=f"org/s-{uuid.uuid4().hex[:6]}", github_repo_id=REPO_ID
        )


async def label_issue(client: httpx.AsyncClient, repo: Repository, sender: str) -> httpx.Response:
    body = json.dumps(
        {
            "action": "labeled",
            "label": {"name": "agent"},
            "sender": {"login": sender},
            "repository": {"id": REPO_ID, "full_name": repo.full_name},
            "issue": {"number": 12, "node_id": "I_scn12", "title": "Add a test", "body": "Please"},
        }
    ).encode()
    return await client.post(
        "/api/webhooks/github",
        content=body,
        headers={
            "X-GitHub-Event": "issues",
            "X-GitHub-Delivery": str(uuid.uuid4()),
            "X-Hub-Signature-256": sign(SECRET, body),
        },
    )


async def only_task(maker: async_sessionmaker[AsyncSession], repo: Repository) -> Task:  # noqa: F811
    async with maker() as session:
        return (await session.scalars(select(Task).where(Task.repository_id == repo.id))).one()


async def wait_for_status(
    maker: async_sessionmaker[AsyncSession],  # noqa: F811
    repo: Repository,
    status: TaskStatus,
) -> Task:
    for _ in range(100):
        task = await only_task(maker, repo)
        if task.status is status:
            return task
        await asyncio.sleep(0.02)
    raise AssertionError(f"task never reached {status}, still {task.status}")


async def test_issue_to_done_with_outgoing_labels(
    client: httpx.AsyncClient,
    maker: async_sessionmaker[AsyncSession],  # noqa: F811
    runtime: FakeRuntime,
    github: FakeGitHubClient,
    settings: Settings,
) -> None:
    repo = await make_repo(maker)
    github.set_permission(repo.full_name, "maintainer", "maintain")
    scheduler = Scheduler(maker, runtime, settings)
    worker = OutboxWorker(maker, github)

    # Issue labelled → todo task (no label for todo).
    assert (await label_issue(client, repo, "maintainer")).status_code == 200
    task = await only_task(maker, repo)
    assert task.status is TaskStatus.todo

    # Scheduler starts the run.
    await scheduler.tick()
    task = await only_task(maker, repo)
    assert task.status is TaskStatus.running
    await worker.process_once()
    assert github.labels_of(repo.full_name, 12) == {"agent:running"}
    assert github.comments_on(repo.full_name, 12) == ["Agent démarré, tentative 1."]

    # The agent finishes and opens its PR → review.
    async with maker() as session:
        run = (await session.scalars(select(Run).where(Run.task_id == task.id))).one()
    await runtime.finish(run.workspace, run.sandbox_name)
    task = await only_task(maker, repo)
    assert task.status is TaskStatus.review
    assert task.pr_number is not None
    await worker.process_once()
    assert github.labels_of(repo.full_name, 12) == {"agent:review"}
    assert github.comments_on(repo.full_name, 12)[-1] == f"PR ouverte : {task.pr_url}"

    # The PR is merged → done, sandbox deleted by the reconciler.
    await wait_for_status(maker, repo, TaskStatus.done)
    await scheduler.tick()
    await worker.process_once()
    assert github.labels_of(repo.full_name, 12) == {"agent:done"}
    assert (run.workspace, run.sandbox_name) in runtime.deleted
    async with maker() as session:
        episode = (
            await session.scalars(select(MemoryEntry).where(MemoryEntry.source_task_id == task.id))
        ).one()
    assert episode.status is MemoryStatus.approved  # TESTING.md scenario 7


async def test_issue_labelled_without_write_access_creates_no_task(
    client: httpx.AsyncClient,
    maker: async_sessionmaker[AsyncSession],  # noqa: F811
    github: FakeGitHubClient,
) -> None:
    repo = await make_repo(maker)
    github.set_permission(repo.full_name, "reader", "read")
    assert (await label_issue(client, repo, "reader")).status_code == 202
    async with maker() as session:
        count = len((await session.scalars(select(Task))).all())
    assert count == 0
    assert github.labels_of(repo.full_name, 12) == set()
