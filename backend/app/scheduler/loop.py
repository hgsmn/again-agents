"""Background loop of the scheduler, single active instance via a Postgres advisory lock (D13)."""

from __future__ import annotations

import asyncio
import contextlib
import logging

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.db.models import ACTIVE_RUN_STATUSES, Repository, Run, Task
from app.runtime.fake import FakeRuntime
from app.runtime.ports import SandboxSpec
from app.scheduler.service import Scheduler

logger = logging.getLogger(__name__)

# Arbitrary constant identifying the scheduler lock (fits in a bigint).
SCHEDULER_LOCK_KEY = 0x6167_656E_7473  # "agents"


async def _sleep_or_stop(stop: asyncio.Event, seconds: float) -> None:
    with contextlib.suppress(TimeoutError):
        await asyncio.wait_for(stop.wait(), seconds)


async def run_scheduler_loop(
    engine: AsyncEngine,
    scheduler: Scheduler,
    interval: float,
    stop: asyncio.Event,
    *,
    lock_key: int = SCHEDULER_LOCK_KEY,
) -> None:
    """Tick every `interval` seconds while holding the advisory lock; wait for it otherwise."""
    while not stop.is_set():
        try:
            # AUTOCOMMIT: the session-level lock lives with the connection, not a transaction,
            # so the connection does not stay "idle in transaction".
            async with engine.connect() as conn:
                conn = await conn.execution_options(isolation_level="AUTOCOMMIT")
                locked = await conn.scalar(
                    text("SELECT pg_try_advisory_lock(:key)"), {"key": lock_key}
                )
                if not locked:
                    logger.debug("scheduler lock held elsewhere, waiting")
                    await _sleep_or_stop(stop, interval)
                    continue
                logger.info("scheduler lock acquired")
                try:
                    while not stop.is_set():
                        await scheduler.tick()
                        await conn.scalar(text("SELECT 1"))  # lost connection = lost lock
                        await _sleep_or_stop(stop, interval)
                finally:
                    with contextlib.suppress(Exception):
                        await conn.scalar(
                            text("SELECT pg_advisory_unlock(:key)"), {"key": lock_key}
                        )
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("scheduler loop error, retrying")
            await _sleep_or_stop(stop, interval)


async def adopt_active_runs(
    sessionmaker: async_sessionmaker[AsyncSession], runtime: FakeRuntime
) -> int:
    """Dev only: give the in-memory runtime the runs the database believes active (restart,
    demo seed), so that the reconciler does not mark them `lost`."""
    async with sessionmaker() as session:
        rows = (
            await session.execute(
                select(Run, Task, Repository.full_name)
                .join(Task, Task.id == Run.task_id)
                .join(Repository, Repository.id == Task.repository_id)
                .where(Run.status.in_(ACTIVE_RUN_STATUSES), Run.delete_requested_at.is_(None))
            )
        ).all()
    for run, task, repo_full_name in rows:
        runtime.adopt(
            SandboxSpec(
                name=run.sandbox_name,
                workspace=run.workspace,
                image="fake",
                command=[],
                env={"BRANCH_NAME": task.branch_name, "REPO_FULL_NAME": repo_full_name},
                policy_yaml="",
                labels={
                    "task-id": str(task.id),
                    "project-id": str(task.project_id),
                    "run-id": str(run.id),
                },
                timeout_seconds=0,
            )
        )
    return len(rows)
