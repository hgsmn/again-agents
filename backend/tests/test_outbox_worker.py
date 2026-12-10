"""GitHub outbox worker (SPEC §7.3): success, retry with backoff, final failure, ordering.

The worker commits one transaction per row, so these tests use their own schema.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.db.migrate import upgrade_head
from app.db.models import (
    GithubOutbox,
    OutboxAction,
    OutboxStatus,
    Task,
    TaskEvent,
    TaskEventKind,
    TaskStatus,
)
from app.db.session import make_engine, make_sessionmaker
from app.domain.tasks import Actor, transition
from app.github.fake import FakeGitHubClient
from app.github.worker import OutboxWorker, backoff_delay, run_outbox_loop
from tests import factories
from tests.conftest import create_schema, database_url, drop_schema, new_schema_name

REPO = "org/outbox"


class Clock:
    def __init__(self) -> None:
        # Slightly ahead of the wall clock: rows created during the test are already due.
        self.now = datetime.now(UTC) + timedelta(minutes=1)

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture(scope="module")
async def outbox_engine() -> AsyncIterator[AsyncEngine]:
    name = new_schema_name()
    await create_schema(name)
    eng = make_engine(database_url(), schema=name)
    try:
        await upgrade_head(eng)
        yield eng
    finally:
        await eng.dispose()
        await drop_schema(name)


@pytest.fixture
async def maker(outbox_engine: AsyncEngine) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    yield make_sessionmaker(outbox_engine)
    async with outbox_engine.begin() as conn:
        for table in ("task_events", "github_outbox", "runs", "tasks", "repositories"):
            await conn.execute(text(f"DELETE FROM {table}"))  # noqa: S608 - constant names
        await conn.execute(text("DELETE FROM agent_profiles WHERE project_id IS NOT NULL"))
        await conn.execute(text("DELETE FROM projects"))
        await conn.execute(text("DELETE FROM teams"))


@pytest.fixture
def github() -> FakeGitHubClient:
    return FakeGitHubClient()


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def worker(
    maker: async_sessionmaker[AsyncSession], github: FakeGitHubClient, clock: Clock
) -> OutboxWorker:
    return OutboxWorker(maker, github, max_attempts=3, clock=clock)


async def seed_task(maker: async_sessionmaker[AsyncSession], **kw: Any) -> Task:
    async with maker() as session, session.begin():
        project = await factories.make_project(session)
        repo = await factories.make_repository(session, project, full_name=REPO)
        return await factories.make_task(
            session, project, repo, github_issue_number=7, github_issue_node_id="I_7", **kw
        )


async def move(
    maker: async_sessionmaker[AsyncSession], task: Task, to: TaskStatus, actor: Actor, **kw: Any
) -> None:
    async with maker() as session, session.begin():
        locked = await session.get_one(Task, task.id, with_for_update=True)
        if to is TaskStatus.running:
            locked.attempts += 1
        await transition(session, locked, to, actor, **kw)


async def outbox_rows(maker: async_sessionmaker[AsyncSession]) -> list[GithubOutbox]:
    async with maker() as session:
        query = select(GithubOutbox).order_by(GithubOutbox.seq)
        return list((await session.scalars(query)).all())


async def sync_events(maker: async_sessionmaker[AsyncSession], task: Task) -> list[TaskEvent]:
    async with maker() as session:
        query = select(TaskEvent).where(
            TaskEvent.task_id == task.id, TaskEvent.kind == TaskEventKind.github_synced
        )
        return list((await session.scalars(query)).all())


def test_backoff_is_exponential_and_capped() -> None:
    assert [backoff_delay(n).total_seconds() for n in (1, 2, 3, 4)] == [5, 10, 20, 40]
    assert backoff_delay(30) == timedelta(hours=1)


async def test_success_labels_and_comments(
    maker: async_sessionmaker[AsyncSession], worker: OutboxWorker, github: FakeGitHubClient
) -> None:
    task = await seed_task(maker)
    await move(maker, task, TaskStatus.running, Actor.system())
    async with maker() as session, session.begin():
        locked = await session.get_one(Task, task.id, with_for_update=True)
        locked.pr_url = "https://github.com/org/outbox/pull/9"
        await transition(session, locked, TaskStatus.review, Actor.github("bot"))
    await move(maker, task, TaskStatus.done, Actor.github("bot"))

    assert await worker.process_once() == 5  # 3 labels + 2 comments
    assert await worker.process_once() == 0
    assert github.labels_of(REPO, 7) == {"agent:done"}
    assert github.comments_on(REPO, 7) == [
        "Agent démarré, tentative 1.",
        "PR ouverte : https://github.com/org/outbox/pull/9",
    ]
    rows = await outbox_rows(maker)
    assert {r.status for r in rows} == {OutboxStatus.done}
    assert all(r.attempts == 1 and r.last_error is None for r in rows)
    assert await sync_events(maker, task) == []


async def test_retry_with_backoff_then_success(
    maker: async_sessionmaker[AsyncSession],
    worker: OutboxWorker,
    github: FakeGitHubClient,
    clock: Clock,
) -> None:
    task = await seed_task(maker)
    await move(maker, task, TaskStatus.cancelled, Actor.human("user-1"))
    github.fail_next(1)

    assert await worker.process_once() == 1
    [row] = await outbox_rows(maker)
    assert row.status is OutboxStatus.pending and row.attempts == 1
    assert row.last_error is not None and "fake GitHub failure" in row.last_error
    assert row.next_attempt_at == clock.now + timedelta(seconds=5)

    # Not due yet.
    assert await worker.process_once() == 0
    clock.now += timedelta(seconds=5)
    assert await worker.process_once() == 1
    [row] = await outbox_rows(maker)
    assert row.status is OutboxStatus.done and row.attempts == 2 and row.last_error is None
    assert github.labels_of(REPO, 7) == {"agent:cancelled"}


async def test_final_failure_after_max_attempts(
    maker: async_sessionmaker[AsyncSession],
    worker: OutboxWorker,
    github: FakeGitHubClient,
    clock: Clock,
) -> None:
    task = await seed_task(maker)
    await move(maker, task, TaskStatus.cancelled, Actor.human("user-1"))
    github.fail_next(3)
    for _ in range(3):
        assert await worker.process_once() == 1
        clock.now += timedelta(hours=1)
    assert await worker.process_once() == 0

    [row] = await outbox_rows(maker)
    assert row.status is OutboxStatus.failed and row.attempts == 3
    [event] = await sync_events(maker, task)
    assert event.actor == "system"
    assert event.data["status"] == "failed" and event.data["action"] == "set_label"
    assert event.data["attempts"] == 3 and "fake GitHub failure" in event.data["error"]
    # The transition itself was never blocked.
    async with maker() as session:
        assert (await session.get_one(Task, task.id)).status is TaskStatus.cancelled


async def test_non_retryable_error_fails_immediately(
    maker: async_sessionmaker[AsyncSession], worker: OutboxWorker, github: FakeGitHubClient
) -> None:
    task = await seed_task(maker)
    await move(maker, task, TaskStatus.cancelled, Actor.human("user-1"))
    github.fail_next(1, retryable=False, status=422)
    assert await worker.process_once() == 1
    [row] = await outbox_rows(maker)
    assert row.status is OutboxStatus.failed and row.attempts == 1
    assert len(await sync_events(maker, task)) == 1


async def test_malformed_payload_fails(
    maker: async_sessionmaker[AsyncSession], worker: OutboxWorker
) -> None:
    task = await seed_task(maker)
    async with maker() as session, session.begin():
        session.add(GithubOutbox(task_id=task.id, action=OutboxAction.comment, payload={}))
    assert await worker.process_once() == 1
    [row] = await outbox_rows(maker)
    assert row.status is OutboxStatus.failed
    assert row.last_error == "payload without issue_number"


async def test_rows_of_a_task_wait_for_older_pending_rows(
    maker: async_sessionmaker[AsyncSession],
    worker: OutboxWorker,
    github: FakeGitHubClient,
    clock: Clock,
) -> None:
    task = await seed_task(maker)
    await move(maker, task, TaskStatus.running, Actor.system())  # label + comment
    await move(maker, task, TaskStatus.needs_decision, Actor.system(), reason="boom")
    github.fail_next(1)  # first label fails

    assert await worker.process_once() == 1  # the others wait for it
    assert github.calls == []
    clock.now += timedelta(seconds=5)
    assert await worker.process_once() == 4
    assert github.labels_of(REPO, 7) == {"agent:needs-decision"}
    assert github.comments_on(REPO, 7) == [
        "Agent démarré, tentative 1.",
        "Agent arrêté : boom, à décider dans le kanban.",
    ]


async def test_tasks_are_independent(
    maker: async_sessionmaker[AsyncSession], worker: OutboxWorker, github: FakeGitHubClient
) -> None:
    a = await seed_task(maker)
    async with maker() as session, session.begin():
        project = await factories.make_project(session)
        repo = await factories.make_repository(session, project, full_name="org/other")
        b = await factories.make_task(
            session, project, repo, github_issue_number=1, github_issue_node_id="I_1"
        )
    await move(maker, a, TaskStatus.cancelled, Actor.human("u"))
    await move(maker, b, TaskStatus.cancelled, Actor.human("u"))
    github.fail_next(1)  # a's row fails, b's row still goes out
    assert await worker.process_once() == 2
    assert github.labels_of("org/other", 1) == {"agent:cancelled"}


async def test_concurrent_workers_send_each_row_once(
    maker: async_sessionmaker[AsyncSession], github: FakeGitHubClient, clock: Clock
) -> None:
    for i in range(4):
        async with maker() as session, session.begin():
            project = await factories.make_project(session)
            repo = await factories.make_repository(session, project, full_name=f"org/r{i}")
            task = await factories.make_task(
                session, project, repo, github_issue_number=i + 1, github_issue_node_id=f"I_{i}"
            )
        await move(maker, task, TaskStatus.cancelled, Actor.human("u"))
    workers = [OutboxWorker(maker, github, clock=clock) for _ in range(3)]
    handled = await asyncio.gather(*(w.process_once() for w in workers))
    assert sum(handled) == 4
    assert len([c for c in github.calls if c[0] == "add_labels"]) == 4


async def test_concurrent_workers_keep_order_within_a_task(
    maker: async_sessionmaker[AsyncSession], github: FakeGitHubClient, clock: Clock
) -> None:
    task = await seed_task(maker)
    await move(maker, task, TaskStatus.running, Actor.system())
    await move(maker, task, TaskStatus.needs_decision, Actor.system(), reason="boom")
    workers = [OutboxWorker(maker, github, clock=clock) for _ in range(3)]
    total = 0
    for _ in range(10):
        handled = sum(await asyncio.gather(*(w.process_once() for w in workers)))
        total += handled
        if handled == 0:
            break
    assert total == 4
    assert [(c[0], c[3]) for c in github.calls] == [
        ("add_labels", "agent:running"),
        ("create_comment", "Agent démarré, tentative 1."),
        ("remove_label", "agent:running"),
        ("add_labels", "agent:needs-decision"),
        ("create_comment", "Agent arrêté : boom, à décider dans le kanban."),
    ]


class CrashingClient(FakeGitHubClient):
    async def add_labels(self, repo: str, issue_number: int, labels: list[str]) -> None:
        raise RuntimeError("client bug")


async def test_unexpected_client_error_is_retried_then_failed(
    maker: async_sessionmaker[AsyncSession], clock: Clock
) -> None:
    task = await seed_task(maker)
    await move(maker, task, TaskStatus.cancelled, Actor.human("u"))
    worker = OutboxWorker(maker, CrashingClient(), max_attempts=2, clock=clock)
    assert await worker.process_once() == 1
    [row] = await outbox_rows(maker)
    assert row.status is OutboxStatus.pending and row.last_error == "RuntimeError"
    clock.now += timedelta(hours=1)
    assert await worker.process_once() == 1
    [row] = await outbox_rows(maker)
    assert row.status is OutboxStatus.failed and row.attempts == 2
    assert len(await sync_events(maker, task)) == 1


async def test_loop_processes_and_stops(
    maker: async_sessionmaker[AsyncSession], worker: OutboxWorker, github: FakeGitHubClient
) -> None:
    task = await seed_task(maker)
    await move(maker, task, TaskStatus.cancelled, Actor.human("u"))
    stop = asyncio.Event()
    loop = asyncio.create_task(run_outbox_loop(worker, 0.01, stop))
    for _ in range(200):
        if github.labels_of(REPO, 7):
            break
        await asyncio.sleep(0.01)
    stop.set()
    await asyncio.wait_for(loop, 2)
    assert github.labels_of(REPO, 7) == {"agent:cancelled"}
