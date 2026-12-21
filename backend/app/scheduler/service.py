"""Scheduling and reconciliation of task runs (SPEC §6.2).

`schedule_once()` starts runs for `todo` tasks within each project's concurrency limit;
`reconcile_once()` follows sandboxes and ends, times out and deletes runs. Both are safe to call
concurrently: the project row is locked while its active runs are counted and a task is picked,
tasks are locked (`FOR UPDATE`) before any transition. A runtime failure never escapes: it is
logged and retried at the next tick.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Literal
from urllib.parse import urlsplit

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import Settings
from app.db.base import utcnow
from app.db.models import (
    ACTIVE_RUN_STATUSES,
    AgentProfile,
    MemoryStatus,
    Project,
    ProvisioningStatus,
    Repository,
    Run,
    RunStatus,
    Task,
    TaskEvent,
    TaskEventKind,
    TaskStatus,
    Team,
)
from app.domain.naming import sandbox_name
from app.domain.profiles import ProfileNotFound, resolve_profile
from app.domain.tasks import Actor, transition
from app.logs import log_context
from app.memory.store import MemoryScopeRef, PgMemoryStore
from app.prompts.render import PromptMemoryEntry, TaskPromptContext, render_task_prompt
from app.runtime.policy import PolicyContext, render_policy
from app.runtime.ports import SandboxRuntime, SandboxSpec, SandboxState

logger = logging.getLogger(__name__)

DEFAULT_TIMEOUT_MINUTES = 60
SEED_AGENT_IMAGE = (
    "agents-platform/agent:dev"  # image of the global `worker` profile (migration 0002)
)
MAX_DETAIL_LENGTH = 500
TERMINAL_RUN_STATUSES = (RunStatus.succeeded, RunStatus.failed, RunStatus.lost, RunStatus.timeout)
DELETABLE_TASK_STATUSES = (TaskStatus.review, TaskStatus.done, TaskStatus.cancelled)

_END_REASONS = {
    SandboxState.SUCCEEDED: "agent finished without opening a pull request",
    SandboxState.FAILED: "sandbox failed",
    SandboxState.LOST: "sandbox lost",
}


@dataclass(frozen=True)
class _Started:
    run_id: uuid.UUID
    task_id: uuid.UUID
    project_id: uuid.UUID
    spec: SandboxSpec


class Scheduler:
    def __init__(
        self,
        sessionmaker: async_sessionmaker[AsyncSession],
        runtime: SandboxRuntime,
        settings: Settings,
        *,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self.sessionmaker = sessionmaker
        self.runtime = runtime
        self.settings = settings
        self.clock = clock

    async def tick(self) -> None:
        for step in (self.reconcile_once, self.schedule_once):
            try:
                await step()
            except Exception:
                logger.exception("scheduler step failed", extra={"step": step.__name__})

    # --- Scheduling -----------------------------------------------------------------------------

    async def schedule_once(self) -> int:
        """Start runs for `todo` tasks; returns the number of sandboxes created."""
        async with self.sessionmaker() as session:
            project_ids = (
                await session.scalars(
                    select(Project.id)
                    .where(Project.provisioning_status == ProvisioningStatus.ready)
                    .order_by(Project.created_at)
                )
            ).all()
        started = 0
        for project_id in project_ids:
            while True:
                try:
                    run = await self._start_next(project_id)
                    if run is None:
                        break
                    if run != "failed" and await self._create_sandbox(run):
                        started += 1
                except Exception:
                    logger.exception("could not start a run", extra={"project_id": str(project_id)})
                    break
        return started

    async def _start_next(self, project_id: uuid.UUID) -> _Started | Literal["failed"] | None:
        """In one transaction: pick the oldest `todo` task, create its run, move it to running."""
        async with self.sessionmaker() as session, session.begin():
            # Serializes concurrent schedulers on this project (count + pick + insert).
            project = await session.scalar(
                # NO KEY UPDATE: inserts referencing the project (tasks, outbox) are not blocked.
                select(Project).where(Project.id == project_id).with_for_update(key_share=True)
            )
            if project is None or project.provisioning_status is not ProvisioningStatus.ready:
                return None
            active = await session.scalar(
                select(func.count(Run.id))
                .join(Task, Task.id == Run.task_id)
                .where(Task.project_id == project_id, Run.status.in_(ACTIVE_RUN_STATUSES))
            )
            if (active or 0) >= project.max_concurrent_runs:
                return None
            task = await session.scalar(
                select(Task)
                .where(
                    Task.project_id == project_id,
                    Task.status == TaskStatus.todo,
                    # A relaunched task waits until its previous sandbox is deleted (one active
                    # run per task), without holding up the other tasks of the project.
                    ~select(Run.id)
                    .where(Run.task_id == Task.id, Run.status.in_(ACTIVE_RUN_STATUSES))
                    .exists(),
                )
                .order_by(Task.position, Task.created_at)
                .limit(1)
                .with_for_update(skip_locked=True)
            )
            if task is None:
                return None
            team = await session.get_one(Team, project.team_id)
            repository = await session.get_one(Repository, task.repository_id)
            attempt = task.attempts + 1
            run = Run(
                task_id=task.id,
                attempt=attempt,
                runtime=self.settings.runtime,
                sandbox_name=sandbox_name(task.id, attempt),
                workspace=team.openshell_workspace,
                status=RunStatus.creating,
                started_at=self.clock(),
            )
            session.add(run)
            task.attempts = attempt
            await session.flush()
            await transition(session, task, TaskStatus.running, Actor.system())
            try:
                spec = await self._build_spec(session, project, task, repository, run)
            except Exception as exc:  # profile missing, invalid policy input...
                logger.warning(
                    "run preparation failed",
                    extra={"task_id": str(task.id), "project_id": str(project.id)},
                    exc_info=True,
                )
                await self._fail_run(session, task, run, "run preparation failed", exc)
                return "failed"
            session.add(
                TaskEvent(
                    task_id=task.id,
                    kind=TaskEventKind.run_started,
                    actor=Actor.system().name,
                    data={"run_id": str(run.id), "attempt": attempt, "sandbox": run.sandbox_name},
                )
            )
            return _Started(run.id, task.id, project.id, spec)

    async def _create_sandbox(self, started: _Started) -> bool:
        with log_context(task_id=started.task_id, project_id=started.project_id):
            try:
                await self.runtime.create(started.spec)
            except Exception as exc:
                logger.warning("sandbox creation failed", exc_info=True)
                async with self.sessionmaker() as session, session.begin():
                    task = await _lock_task(session, started.task_id)
                    run = await session.get_one(Run, started.run_id)
                    if run.status in ACTIVE_RUN_STATUSES:
                        await self._fail_run(session, task, run, "sandbox creation failed", exc)
                return False
            logger.info("sandbox created", extra={"sandbox": started.spec.name})
            return True

    async def _fail_run(
        self, session: AsyncSession, task: Task, run: Run, reason: str, exc: Exception
    ) -> None:
        detail = f"{type(exc).__name__}: {exc}"[:MAX_DETAIL_LENGTH]
        await self._end_run(session, task, run, RunStatus.failed, reason, detail)

    async def _prompt_memory(
        self, session: AsyncSession, project: Project, task: Task
    ) -> list[PromptMemoryEntry]:
        """Most relevant approved entries of the project and its team (SPEC §10.3)."""
        size = self.settings.memory_prompt_entries
        if size <= 0:
            return []
        hits = await PgMemoryStore(session).search(
            MemoryScopeRef(team_id=project.team_id, project_id=project.id),
            f"{task.title}\n{task.description}",
            statuses=[MemoryStatus.approved],
            limit=size,
            match="any",
        )
        return [
            PromptMemoryEntry(id=str(h.entry.id), kind=h.entry.kind.value, title=h.entry.title)
            for h in hits
        ]

    async def _build_spec(
        self,
        session: AsyncSession,
        project: Project,
        task: Task,
        repository: Repository,
        run: Run,
    ) -> SandboxSpec:
        settings = self.settings
        profile = await resolve_profile(session, project.id, task.role)
        mcp_enabled = settings.mcporal_enabled
        prompt = render_task_prompt(
            TaskPromptContext(
                task_id=str(task.id),
                number=task.number,
                title=task.title,
                description=task.description,
                repo_full_name=repository.full_name,
                branch_name=task.branch_name,
                default_branch=repository.default_branch,
                issue_number=task.github_issue_number,
                feedback=task.feedback,
                memory=await self._prompt_memory(session, project, task),
                mcp_enabled=mcp_enabled,
            )
        )
        memory_url = urlsplit(settings.memory_public_url)
        llm_host = settings.litellm_public_host or "localhost"
        policy = render_policy(
            profile.policy_template,
            PolicyContext(
                repo_full_name=repository.full_name,
                llm_host=llm_host,
                memory_host=settings.memory_host,
                memory_port=memory_url.port or (443 if memory_url.scheme == "https" else 80),
                mcp_host=settings.mcporal_host if mcp_enabled else "",
                mcp_path=f"/{profile.mcp_profile}/**" if profile.mcp_profile else "/**",
                github_provider=f"proj-{project.slug}-github",
            ),
        )
        env = {
            "TASK_PROMPT": prompt,
            "TASK_ID": str(task.id),
            "REPO_FULL_NAME": repository.full_name,
            "BRANCH_NAME": task.branch_name,
            "DEFAULT_BRANCH": repository.default_branch,
            "LLM_BASE_URL": f"https://{llm_host}",
            "LLM_MODEL": profile.model,
            "MEMORY_MCP_URL": settings.memory_public_url,
        }
        providers = [f"proj-{project.slug}-llm", f"proj-{project.slug}-memory"]
        if mcp_enabled:
            env["MCP_URL"] = settings.mcporal_url
            providers.append(f"proj-{project.slug}-mcp")
        providers.append(f"proj-{project.slug}-github")
        return SandboxSpec(
            name=run.sandbox_name,
            workspace=run.workspace,
            image=(
                settings.agent_image
                if settings.agent_image and profile.image == SEED_AGENT_IMAGE
                else profile.image
            ),
            command=list(profile.command),
            env=env,
            providers=providers,
            policy_yaml=policy,
            labels={"task-id": str(task.id), "project-id": str(project.id), "run-id": str(run.id)},
            timeout_seconds=profile.timeout_minutes * 60,
        )

    # --- Reconciliation -------------------------------------------------------------------------

    async def reconcile_once(self) -> None:
        async with self.sessionmaker() as session:
            active = (
                await session.execute(
                    select(Run.id, Run.workspace, Run.sandbox_name, Run.started_at, Task)
                    .join(Task, Task.id == Run.task_id)
                    .where(Run.status.in_(ACTIVE_RUN_STATUSES))
                    .order_by(Run.created_at)
                )
            ).all()
            timeouts = {
                row.Task.id: await self._timeout_minutes(session, row.Task) for row in active
            }
        for row in active:
            with log_context(task_id=row.Task.id, project_id=row.Task.project_id):
                try:
                    await self._reconcile_run(
                        row.id, row.Task.id, row.workspace, row.sandbox_name, row.started_at,
                        timeouts[row.Task.id],
                    )  # fmt: skip
                except Exception:
                    logger.exception("run reconciliation failed", extra={"run_id": str(row.id)})
        await self._delete_finished()

    async def _timeout_minutes(self, session: AsyncSession, task: Task) -> int:
        try:
            profile: AgentProfile = await resolve_profile(session, task.project_id, task.role)
        except ProfileNotFound:
            return DEFAULT_TIMEOUT_MINUTES
        return profile.timeout_minutes

    async def _reconcile_run(
        self,
        run_id: uuid.UUID,
        task_id: uuid.UUID,
        workspace: str,
        name: str,
        started_at: datetime | None,
        timeout_minutes: int,
    ) -> None:
        state = await self.runtime.get_state(workspace, name)
        timed_out = (
            state in (SandboxState.CREATING, SandboxState.RUNNING)
            and started_at is not None
            and self.clock() > started_at + timedelta(minutes=timeout_minutes)
        )
        if timed_out:
            await self.runtime.delete(workspace, name)
        async with self.sessionmaker() as session, session.begin():
            task = await _lock_task(session, task_id)
            run = await session.get_one(Run, run_id, with_for_update=True)
            if run.status not in ACTIVE_RUN_STATUSES:
                return  # handled concurrently
            if timed_out:
                await self._end_run(
                    session, task, run, RunStatus.timeout, f"timeout after {timeout_minutes} min"
                )
            elif state in _END_REASONS:
                reason = _END_REASONS[state]
                if state is SandboxState.SUCCEEDED and task.status is not TaskStatus.running:
                    reason = "agent finished"  # the PR moved the task on: it did deliver
                await self._end_run(session, task, run, RunStatus(state.value), reason)
            elif state is SandboxState.RUNNING and run.status is RunStatus.creating:
                run.status = RunStatus.running

    async def _end_run(
        self,
        session: AsyncSession,
        task: Task,
        run: Run,
        status: RunStatus,
        reason: str,
        detail: str | None = None,
    ) -> None:
        """`reason` is generic (it reaches GitHub through the outbox); `detail` (e.g. a runtime
        error) stays in the run and its `run_ended` event."""
        run.status = status
        run.ended_at = self.clock()
        run.exit_reason = f"{reason}: {detail}" if detail else reason
        data: dict[str, Any] = {"run_id": str(run.id), "status": status.value, "reason": reason}
        if detail:
            data["detail"] = detail
        session.add(
            TaskEvent(
                task_id=task.id, kind=TaskEventKind.run_ended, actor=Actor.system().name, data=data
            )
        )
        if task.status is TaskStatus.running:
            await transition(
                session, task, TaskStatus.needs_decision, Actor.system(), reason=reason
            )
        await session.flush()
        logger.info("run ended", extra={"run_id": str(run.id), "status": status.value})

    async def _delete_finished(self) -> None:
        """Delete sandboxes of runs marked for deletion, or ended while the task is in
        review/done/cancelled (SPEC §6.2 step 4)."""
        async with self.sessionmaker() as session:
            rows = (
                await session.execute(
                    select(Run.id, Run.workspace, Run.sandbox_name, Task.project_id, Task.id)
                    .join(Task, Task.id == Run.task_id)
                    .where(
                        Run.status != RunStatus.deleted,
                        (Run.delete_requested_at.is_not(None))
                        | (
                            Run.status.in_(TERMINAL_RUN_STATUSES)
                            & Task.status.in_(DELETABLE_TASK_STATUSES)
                        ),
                    )
                )
            ).all()
        for run_id, workspace, name, project_id, task_id in rows:
            with log_context(task_id=task_id, project_id=project_id):
                try:
                    await self.runtime.delete(workspace, name)
                except Exception:
                    logger.exception("sandbox deletion failed", extra={"sandbox": name})
                    continue
                async with self.sessionmaker() as session, session.begin():
                    # Same lock order as everywhere else: task, then run.
                    await _lock_task(session, task_id)
                    run = await session.get_one(Run, run_id, with_for_update=True)
                    if run.status is RunStatus.deleted:
                        continue
                    if run.ended_at is None:  # still active: stopped by the deletion
                        run.ended_at = self.clock()
                        run.exit_reason = "sandbox deleted"
                        session.add(
                            TaskEvent(
                                task_id=task_id,
                                kind=TaskEventKind.run_ended,
                                actor=Actor.system().name,
                                data={
                                    "run_id": str(run.id),
                                    "status": RunStatus.deleted.value,
                                    "reason": run.exit_reason,
                                },
                            )
                        )
                    run.status = RunStatus.deleted
                logger.info("sandbox deleted", extra={"sandbox": name})


async def _lock_task(session: AsyncSession, task_id: uuid.UUID) -> Task:
    task = await session.scalar(select(Task).where(Task.id == task_id).with_for_update())
    if task is None:
        raise LookupError(f"task {task_id} not found")
    return task
