"""Scheduler and reconciler (SPEC §6.2) against FakeRuntime.

These tests commit (concurrent sessions must see each other's data), so they use their own
schema, emptied after each test.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from datetime import timedelta
from typing import Any

import pytest
import yaml
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.config import Settings
from app.db.base import utcnow
from app.db.migrate import upgrade_head
from app.db.models import (
    AgentProfile,
    Project,
    ProvisioningStatus,
    Run,
    RunStatus,
    Task,
    TaskEvent,
    TaskEventKind,
    TaskStatus,
)
from app.db.session import make_engine, make_sessionmaker
from app.domain.tasks import Actor, transition
from app.runtime.fake import FakeRuntime
from app.runtime.ports import SandboxState
from app.scheduler.loop import SCHEDULER_LOCK_KEY, adopt_active_runs, run_scheduler_loop
from app.scheduler.service import SEED_AGENT_IMAGE, Scheduler
from tests import factories
from tests.conftest import create_schema, database_url, drop_schema, new_schema_name

TEST_LOCK_KEY = SCHEDULER_LOCK_KEY + 1

TABLES = (
    "task_events",
    "github_outbox",
    "memory_entries",  # references runs and tasks
    "memory_tokens",
    "runs",
    "tasks",
    "repositories",
    "webhook_deliveries",
)


@pytest.fixture(scope="module")
async def sched_engine() -> AsyncIterator[AsyncEngine]:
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
async def maker(sched_engine: AsyncEngine) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    yield make_sessionmaker(sched_engine)
    async with sched_engine.begin() as conn:
        for table in TABLES:
            await conn.execute(text(f"DELETE FROM {table}"))  # noqa: S608 - constant names
        await conn.execute(text("DELETE FROM agent_profiles WHERE project_id IS NOT NULL"))
        await conn.execute(text("DELETE FROM projects"))
        await conn.execute(text("DELETE FROM teams"))


@pytest.fixture
def settings() -> Settings:
    return Settings(env="test", database_url=None, litellm_public_host="litellm.example.org")


@pytest.fixture
async def runtime() -> AsyncIterator[FakeRuntime]:
    fake = FakeRuntime(run_seconds=3600)
    yield fake
    await fake.aclose()


@pytest.fixture
def scheduler(
    maker: async_sessionmaker[AsyncSession], runtime: FakeRuntime, settings: Settings
) -> Scheduler:
    return Scheduler(maker, runtime, settings)


async def seed(
    maker: async_sessionmaker[AsyncSession], n_tasks: int = 1, **project_kw: Any
) -> tuple[Project, list[Task]]:
    async with maker() as session, session.begin():
        team = await factories.make_team(session)
        project = await factories.make_project(session, team, **project_kw)
        repo = await factories.make_repository(session, project, full_name=f"org/{project.slug}")
        tasks = [
            await factories.make_task(
                session, project, repo, number=i + 1, position=float(i), title=f"Task {i + 1}"
            )
            for i in range(n_tasks)
        ]
    return project, tasks


async def load_task(maker: async_sessionmaker[AsyncSession], task: Task) -> Task:
    async with maker() as session:
        return await session.get_one(Task, task.id)


async def runs_of(maker: async_sessionmaker[AsyncSession], task: Task) -> list[Run]:
    async with maker() as session:
        query = select(Run).where(Run.task_id == task.id).order_by(Run.attempt)
        return list((await session.scalars(query)).all())


async def events_of(maker: async_sessionmaker[AsyncSession], task: Task) -> list[TaskEvent]:
    async with maker() as session:
        query = select(TaskEvent).where(TaskEvent.task_id == task.id).order_by(TaskEvent.at)
        return list((await session.scalars(query)).all())


# --- Scheduling ---------------------------------------------------------------------------------


async def test_respects_max_concurrent_runs(
    maker: async_sessionmaker[AsyncSession], scheduler: Scheduler, runtime: FakeRuntime
) -> None:
    _, tasks = await seed(maker, 5, max_concurrent_runs=2)
    assert await scheduler.schedule_once() == 2
    assert await scheduler.schedule_once() == 0
    statuses = [(await load_task(maker, t)).status for t in tasks]
    assert statuses == [TaskStatus.running] * 2 + [TaskStatus.todo] * 3  # oldest positions first
    assert len(runtime.created) == 2
    # A slot frees up when a run ends.
    await runtime.finish(runtime.created[0].workspace, runtime.created[0].name, "failed")
    await scheduler.reconcile_once()
    assert await scheduler.schedule_once() == 1
    assert (await load_task(maker, tasks[2])).status is TaskStatus.running


async def test_started_run_and_spec(
    maker: async_sessionmaker[AsyncSession], scheduler: Scheduler, runtime: FakeRuntime
) -> None:
    project, [task] = await seed(maker, 1)
    await scheduler.schedule_once()
    task = await load_task(maker, task)
    assert task.status is TaskStatus.running and task.attempts == 1
    [run] = await runs_of(maker, task)
    assert run.attempt == 1 and run.status is RunStatus.creating and run.started_at is not None
    assert run.sandbox_name == f"t-{task.id.hex[:8]}-1"
    [spec] = runtime.created
    assert spec.name == run.sandbox_name and spec.workspace == run.workspace
    assert spec.image == "agents-platform/agent:dev"
    assert spec.command == ["/opt/agent/run.sh"]
    assert spec.timeout_seconds == 3600
    assert spec.labels == {
        "task-id": str(task.id),
        "project-id": str(project.id),
        "run-id": str(run.id),
    }
    assert spec.providers == [
        f"proj-{project.slug}-llm",
        f"proj-{project.slug}-memory",
        f"proj-{project.slug}-github",
    ]
    assert spec.env["BRANCH_NAME"] == task.branch_name
    assert spec.env["REPO_FULL_NAME"] == f"org/{project.slug}"
    assert spec.env["LLM_BASE_URL"] == "https://litellm.example.org"
    assert "MCP_URL" not in spec.env
    assert "Task 1" in spec.env["TASK_PROMPT"]
    policy = yaml.safe_load(spec.policy_yaml)
    assert "mcporal" not in policy["network_policies"]
    assert policy["network_policies"]["memory"]["endpoints"][0]["port"] == 8001
    git_endpoint = policy["network_policies"]["git"]["endpoints"][0]
    assert git_endpoint["credential_binding"] == {"provider": f"proj-{project.slug}-github"}
    kinds = [e.kind for e in await events_of(maker, task)]
    assert TaskEventKind.status_changed in kinds and TaskEventKind.run_started in kinds
    # The reconciler follows the sandbox to `running`.
    await asyncio.sleep(0)
    runtime.set_state(spec.workspace, spec.name, SandboxState.RUNNING)
    await scheduler.reconcile_once()
    assert (await runs_of(maker, task))[0].status is RunStatus.running


async def test_mcporal_adds_provider_env_and_policy(
    maker: async_sessionmaker[AsyncSession], runtime: FakeRuntime, settings: Settings
) -> None:
    settings = settings.model_copy(
        update={
            "mcporal_url": "https://mcporal.example.org/mcp",
            "mcporal_host": "mcporal.example.org",
        }
    )
    project, _ = await seed(maker, 1)
    await Scheduler(maker, runtime, settings).schedule_once()
    [spec] = runtime.created
    assert spec.env["MCP_URL"] == "https://mcporal.example.org/mcp"
    assert f"proj-{project.slug}-mcp" in spec.providers
    assert "mcporal" in yaml.safe_load(spec.policy_yaml)["network_policies"]


async def test_projects_not_ready_are_not_scheduled(
    maker: async_sessionmaker[AsyncSession], scheduler: Scheduler
) -> None:
    await seed(maker, 1, provisioning_status=ProvisioningStatus.error)
    await seed(maker, 1, provisioning_status=ProvisioningStatus.pending)
    assert await scheduler.schedule_once() == 0


async def test_create_failure_moves_task_to_needs_decision(
    maker: async_sessionmaker[AsyncSession], scheduler: Scheduler, runtime: FakeRuntime
) -> None:
    _, [task] = await seed(maker, 1)
    runtime.fail_next_create("gateway down")
    assert await scheduler.schedule_once() == 0
    task = await load_task(maker, task)
    assert task.status is TaskStatus.needs_decision
    [run] = await runs_of(maker, task)
    assert run.status is RunStatus.failed and run.ended_at is not None
    assert run.exit_reason == "sandbox creation failed: SandboxRuntimeError: gateway down"
    events = await events_of(maker, task)
    [ended] = [e for e in events if e.kind is TaskEventKind.run_ended]
    assert ended.data["detail"] == "SandboxRuntimeError: gateway down"
    last = events[-1]
    assert last.kind is TaskEventKind.status_changed
    # Generic reason only: it reaches GitHub through the outbox.
    assert last.data["reason"] == "sandbox creation failed"


async def test_missing_profile_moves_task_to_needs_decision(
    maker: async_sessionmaker[AsyncSession], scheduler: Scheduler, runtime: FakeRuntime
) -> None:
    _, [task, other] = await seed(maker, 2)
    async with maker() as session, session.begin():
        db_task = await session.get_one(Task, task.id)
        db_task.role = "unknown-role"
    # The failing task does not block the next one of the project.
    assert await scheduler.schedule_once() == 1
    assert (await load_task(maker, task)).status is TaskStatus.needs_decision
    assert [spec.labels["task-id"] for spec in runtime.created] == [str(other.id)]
    [run] = await runs_of(maker, task)
    assert run.status is RunStatus.failed and "no agent profile" in (run.exit_reason or "")


async def test_project_profile_overrides_global(
    maker: async_sessionmaker[AsyncSession], scheduler: Scheduler, runtime: FakeRuntime
) -> None:
    project, _ = await seed(maker, 1)
    async with maker() as session, session.begin():
        session.add(
            AgentProfile(
                project_id=project.id,
                role="worker",
                name="custom",
                image="custom:1",
                command=["/bin/agent"],
                policy_template="worker.yaml.j2",
                model="big",
                timeout_minutes=5,
            )
        )
    await scheduler.schedule_once()
    [spec] = runtime.created
    assert (spec.image, spec.command, spec.timeout_seconds) == ("custom:1", ["/bin/agent"], 300)
    assert spec.env["LLM_MODEL"] == "big"


async def test_concurrent_schedule_once_starts_each_task_once(
    maker: async_sessionmaker[AsyncSession], runtime: FakeRuntime, settings: Settings
) -> None:
    _, tasks = await seed(maker, 4, max_concurrent_runs=3)
    schedulers = [Scheduler(maker, runtime, settings) for _ in range(4)]
    results = await asyncio.gather(*(s.schedule_once() for s in schedulers))
    assert sum(results) == 3
    names = [spec.name for spec in runtime.created]
    assert len(names) == len(set(names)) == 3
    for task in tasks:
        assert len(await runs_of(maker, task)) <= 1
    async with maker() as session:
        active = await session.scalar(
            select(func.count(Run.id)).where(Run.status == RunStatus.creating)
        )
    assert active == 3


async def test_relaunch_creates_next_attempt(
    maker: async_sessionmaker[AsyncSession], scheduler: Scheduler, runtime: FakeRuntime
) -> None:
    _, [task] = await seed(maker, 1)
    await scheduler.schedule_once()
    await runtime.finish(runtime.created[0].workspace, runtime.created[0].name, "failed")
    await scheduler.reconcile_once()
    async with maker() as session, session.begin():
        db_task = await session.get_one(Task, task.id, with_for_update=True)
        await transition(session, db_task, TaskStatus.todo, Actor.human("u"), feedback="Try harder")
    await scheduler.schedule_once()
    runs = await runs_of(maker, task)
    assert [r.attempt for r in runs] == [1, 2]
    assert runtime.created[1].name.endswith("-2")
    assert "Try harder" in runtime.created[1].env["TASK_PROMPT"]
    assert (await load_task(maker, task)).attempts == 2


async def _relaunch_from_review(maker: async_sessionmaker[AsyncSession], task: Task) -> None:
    async with maker() as session, session.begin():
        db_task = await session.get_one(Task, task.id, with_for_update=True)
        await transition(session, db_task, TaskStatus.review, Actor.github("bot"))
        await transition(session, db_task, TaskStatus.todo, Actor.human("u"), feedback="Again")


async def test_relaunch_while_the_previous_sandbox_is_alive(
    maker: async_sessionmaker[AsyncSession], scheduler: Scheduler, runtime: FakeRuntime
) -> None:
    """The agent opened its PR and still runs: the relaunch stops it, then starts attempt 2."""
    _, [task] = await seed(maker, 1)
    await scheduler.schedule_once()
    await _relaunch_from_review(maker, task)
    await scheduler.tick()
    assert [name for _, name in runtime.deleted] == [runtime.created[0].name]
    assert [r.status for r in await runs_of(maker, task)] == [RunStatus.deleted, RunStatus.creating]
    assert (await load_task(maker, task)).status is TaskStatus.running


async def test_undeletable_sandbox_does_not_block_the_project(
    maker: async_sessionmaker[AsyncSession],
    scheduler: Scheduler,
    runtime: FakeRuntime,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A relaunched task waits for its previous sandbox; the other tasks of the project go on."""
    _, [task, other] = await seed(maker, 2, max_concurrent_runs=2)
    async with maker() as session, session.begin():
        (await session.get_one(Task, other.id)).status = TaskStatus.needs_decision
    await scheduler.schedule_once()
    await _relaunch_from_review(maker, task)
    async with maker() as session, session.begin():
        (await session.get_one(Task, other.id)).status = TaskStatus.todo

    async def broken_delete(workspace: str, name: str) -> None:
        raise RuntimeError("gateway down")

    monkeypatch.setattr(runtime, "delete", broken_delete)
    await scheduler.tick()
    assert (await load_task(maker, task)).status is TaskStatus.todo
    assert (await load_task(maker, other)).status is TaskStatus.running


# --- Reconciliation -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("outcome", "run_status"),
    [("failed", RunStatus.failed), ("succeeded", RunStatus.succeeded)],
)
async def test_terminal_state_moves_running_task_to_needs_decision(
    maker: async_sessionmaker[AsyncSession],
    scheduler: Scheduler,
    runtime: FakeRuntime,
    outcome: Any,
    run_status: RunStatus,
) -> None:
    _, [task] = await seed(maker, 1)
    await scheduler.schedule_once()
    spec = runtime.created[0]
    await runtime.finish(spec.workspace, spec.name, outcome)
    await scheduler.reconcile_once()
    assert (await load_task(maker, task)).status is TaskStatus.needs_decision
    [run] = await runs_of(maker, task)
    assert run.status is run_status and run.ended_at is not None
    events = await events_of(maker, task)
    assert TaskEventKind.run_ended in [e.kind for e in events]
    if outcome == "succeeded":
        assert events[-1].data["reason"] == "agent finished without opening a pull request"
    # Sandbox kept for diagnosis while the task waits for a decision.
    assert runtime.deleted == []


async def test_lost_sandbox(
    maker: async_sessionmaker[AsyncSession], scheduler: Scheduler, runtime: FakeRuntime
) -> None:
    _, [task] = await seed(maker, 1)
    await scheduler.schedule_once()
    spec = runtime.created[0]
    await runtime.delete(spec.workspace, spec.name)  # vanished behind our back
    await scheduler.reconcile_once()
    assert (await runs_of(maker, task))[0].status is RunStatus.lost
    assert (await load_task(maker, task)).status is TaskStatus.needs_decision


async def test_timeout(
    maker: async_sessionmaker[AsyncSession], scheduler: Scheduler, runtime: FakeRuntime
) -> None:
    _, [task] = await seed(maker, 1)
    await scheduler.schedule_once()
    spec = runtime.created[0]
    await scheduler.reconcile_once()  # not yet
    assert (await load_task(maker, task)).status is TaskStatus.running
    async with maker() as session, session.begin():
        run = (await session.scalars(select(Run).where(Run.task_id == task.id))).one()
        run.started_at = utcnow() - timedelta(minutes=61)
    await scheduler.reconcile_once()
    [run] = await runs_of(maker, task)
    assert run.status is RunStatus.timeout and run.exit_reason == "timeout after 60 min"
    assert (spec.workspace, spec.name) in runtime.deleted
    assert (await load_task(maker, task)).status is TaskStatus.needs_decision


async def test_run_ending_in_review_keeps_task_and_deletes_sandbox(
    maker: async_sessionmaker[AsyncSession], scheduler: Scheduler, runtime: FakeRuntime
) -> None:
    _, [task] = await seed(maker, 1)
    await scheduler.schedule_once()
    spec = runtime.created[0]
    async with maker() as session, session.begin():  # PR opened (webhook, T17)
        db_task = await session.get_one(Task, task.id, with_for_update=True)
        await transition(session, db_task, TaskStatus.review, Actor.github("octocat"))
    await runtime.finish(spec.workspace, spec.name, "succeeded")
    await scheduler.reconcile_once()
    assert (await load_task(maker, task)).status is TaskStatus.review
    [run] = await runs_of(maker, task)
    assert run.status is RunStatus.deleted
    # The agent delivered (its PR moved the task on): no "without opening a pull request".
    assert run.exit_reason == "agent finished"
    assert runtime.deleted == [(spec.workspace, spec.name)]


async def test_deletion_after_done(
    maker: async_sessionmaker[AsyncSession], scheduler: Scheduler, runtime: FakeRuntime
) -> None:
    _, [task] = await seed(maker, 1)
    await scheduler.schedule_once()
    spec = runtime.created[0]
    async with maker() as session, session.begin():
        db_task = await session.get_one(Task, task.id, with_for_update=True)
        await transition(session, db_task, TaskStatus.review, Actor.github("octocat"))
        await transition(session, db_task, TaskStatus.done, Actor.github("octocat"))
    await scheduler.reconcile_once()
    [run] = await runs_of(maker, task)
    assert run.status is RunStatus.deleted and run.ended_at is not None
    assert await runtime.get_state(spec.workspace, spec.name) is SandboxState.LOST
    await scheduler.reconcile_once()  # idempotent
    assert runtime.deleted == [(spec.workspace, spec.name)]


async def test_cancel_running_task_deletes_sandbox(
    maker: async_sessionmaker[AsyncSession], scheduler: Scheduler, runtime: FakeRuntime
) -> None:
    _, [task] = await seed(maker, 1)
    await scheduler.schedule_once()
    async with maker() as session, session.begin():
        db_task = await session.get_one(Task, task.id, with_for_update=True)
        await transition(session, db_task, TaskStatus.cancelled, Actor.human("u"))
    await scheduler.reconcile_once()
    assert (await runs_of(maker, task))[0].status is RunStatus.deleted
    assert (await load_task(maker, task)).status is TaskStatus.cancelled


async def test_runtime_errors_never_crash_the_loop(
    maker: async_sessionmaker[AsyncSession], runtime: FakeRuntime, settings: Settings
) -> None:
    class Broken(FakeRuntime):
        async def get_state(self, workspace: str, name: str) -> SandboxState:
            raise RuntimeError("gateway unreachable")

        async def delete(self, workspace: str, name: str) -> None:
            raise RuntimeError("gateway unreachable")

    broken = Broken(run_seconds=3600)
    scheduler = Scheduler(maker, broken, settings)
    _, [task] = await seed(maker, 1)
    await scheduler.schedule_once()
    async with maker() as session, session.begin():
        db_task = await session.get_one(Task, task.id, with_for_update=True)
        await transition(session, db_task, TaskStatus.cancelled, Actor.human("u"))
    await scheduler.tick()  # logs, does not raise
    run = (await runs_of(maker, task))[0]
    assert run.status is RunStatus.creating and run.delete_requested_at is not None
    await broken.aclose()


# --- Loop and startup ---------------------------------------------------------------------------


async def test_loop_ticks_only_with_the_advisory_lock(
    maker: async_sessionmaker[AsyncSession],
    sched_engine: AsyncEngine,
    scheduler: Scheduler,
    runtime: FakeRuntime,
) -> None:
    await seed(maker, 1)
    key = TEST_LOCK_KEY  # advisory locks are database-wide: never touch the real key
    async with sched_engine.connect() as holder:
        holder = await holder.execution_options(isolation_level="AUTOCOMMIT")
        assert await holder.scalar(text("SELECT pg_try_advisory_lock(:k)"), {"k": key})
        stop = asyncio.Event()
        loop = asyncio.create_task(
            run_scheduler_loop(sched_engine, scheduler, 0.02, stop, lock_key=key)
        )
        await asyncio.sleep(0.1)
        assert runtime.created == []  # lock held elsewhere
        await holder.scalar(text("SELECT pg_advisory_unlock(:k)"), {"k": key})
        for _ in range(200):
            if runtime.created:
                break
            await asyncio.sleep(0.01)
        stop.set()
        await asyncio.wait_for(loop, 2)
    assert len(runtime.created) == 1


async def test_adopt_active_runs(
    maker: async_sessionmaker[AsyncSession], runtime: FakeRuntime
) -> None:
    _, [task] = await seed(maker, 1)
    async with maker() as session, session.begin():
        db_task = await session.get_one(Task, task.id)
        db_task.status = TaskStatus.running
        run = await factories.make_run(session, db_task, workspace="ws-demo")
    assert await adopt_active_runs(maker, runtime) == 1
    assert await runtime.get_state("ws-demo", run.sandbox_name) is SandboxState.RUNNING
    assert await runtime.list("ws-demo", {"task-id": str(task.id)}) == [run.sandbox_name]
    await runtime.aclose()


async def test_app_lifespan_adopts_runs_and_stops_cleanly(
    maker: async_sessionmaker[AsyncSession], sched_engine: AsyncEngine, runtime: FakeRuntime
) -> None:
    from app.main import create_app

    _, [task] = await seed(maker, 1)
    async with maker() as session, session.begin():
        db_task = await session.get_one(Task, task.id)
        db_task.status = TaskStatus.running
        run = await factories.make_run(session, db_task, workspace="ws-demo")
    settings = Settings(
        env="test", auth_mode="dev", database_url=None, scheduler_interval_seconds=0.02
    )
    app = create_app(settings, engine=sched_engine, runtime=runtime)
    async with app.router.lifespan_context(app):
        assert await runtime.get_state("ws-demo", run.sandbox_name) is SandboxState.RUNNING
        await asyncio.sleep(0.05)
    # The injected runtime is not closed by the app: the adopted sandbox still exists.
    assert await runtime.get_state("ws-demo", run.sandbox_name) is SandboxState.RUNNING


async def test_agent_image_replaces_the_seed_image_only(
    maker: async_sessionmaker[AsyncSession], runtime: FakeRuntime
) -> None:
    image = "ghcr.io/acme/agents-platform-agent:latest"
    settings = Settings(
        env="test",
        database_url=None,
        litellm_public_host="litellm.example.org",
        agent_image=image,
    )
    project, _ = await seed(maker, 2)
    scheduler = Scheduler(maker, runtime, settings)
    assert await scheduler.schedule_once() == 2
    assert {spec.image for spec in runtime.created} == {image}  # global worker, seed image
    assert SEED_AGENT_IMAGE == "agents-platform/agent:dev"

    # A profile with its own image keeps it.
    project, _ = await seed(maker, 1)
    async with maker() as session, session.begin():
        session.add(
            AgentProfile(
                project_id=project.id,
                role="worker",
                name="custom",
                image="custom:1",
                command=["/bin/agent"],
                policy_template="worker.yaml.j2",
                model="big",
                timeout_minutes=5,
            )
        )
    runtime.created.clear()
    await scheduler.schedule_once()
    assert [spec.image for spec in runtime.created] == ["custom:1"]
