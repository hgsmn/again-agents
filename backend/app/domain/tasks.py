"""Task state machine (SPEC §4).

Every status change goes through `transition()`, which in the caller's transaction:
- checks the transition table (and who may trigger it),
- writes a `status_changed` task event,
- enqueues GitHub outbox rows when the task is linked to an issue and sync is enabled,
- applies the side effects on `feedback` and on runs.

Callers load the task with `SELECT ... FOR UPDATE` (or hold an equivalent lock) so that a webhook
and the reconciler cannot apply two transitions from the same stale status.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import utcnow
from app.db.models import (
    ACTIVE_RUN_STATUSES,
    Project,
    Run,
    RunStatus,
    Task,
    TaskEvent,
    TaskEventKind,
    TaskStatus,
)
from app.github import outbox

ActorKind = Literal["system", "github", "human"]


@dataclass(frozen=True)
class Actor:
    kind: ActorKind
    name: str

    @classmethod
    def system(cls) -> Actor:
        return cls("system", "system")

    @classmethod
    def github(cls, login: str) -> Actor:
        return cls("github", f"github:{login}")

    @classmethod
    def human(cls, sub: str) -> Actor:
        return cls("human", sub)


class InvalidTransition(Exception):
    code = "invalid_transition"

    def __init__(self, from_status: TaskStatus, to_status: TaskStatus, actor: Actor) -> None:
        super().__init__(f"transition {from_status} -> {to_status} not allowed for {actor.kind}")
        self.from_status = from_status
        self.to_status = to_status
        self.actor = actor


class FeedbackRequired(ValueError):
    """Relaunching from `review` requires a feedback (SPEC §4.2)."""


S = TaskStatus

# (from, to) -> actor kinds allowed to trigger it (SPEC §4.2).
TRANSITIONS: dict[tuple[TaskStatus, TaskStatus], frozenset[ActorKind]] = {
    (S.todo, S.running): frozenset({"system"}),
    (S.running, S.review): frozenset({"github"}),
    # SPEC §7.1: a PR opened/reopened on the branch of a `needs_decision` task also goes to review.
    (S.needs_decision, S.review): frozenset({"github"}),
    # system: sandbox failed/lost/timeout or succeeded without PR; github: `agent` label removed.
    (S.running, S.needs_decision): frozenset({"system", "github"}),
    (S.review, S.done): frozenset({"github"}),
    (S.review, S.needs_decision): frozenset({"github"}),
    (S.review, S.todo): frozenset({"human"}),
    (S.needs_decision, S.todo): frozenset({"human"}),
    # human cancellation; github only from todo (`agent` label removed).
    (S.todo, S.cancelled): frozenset({"human", "github"}),
    (S.needs_decision, S.cancelled): frozenset({"human"}),
    (S.review, S.cancelled): frozenset({"human"}),
    (S.running, S.cancelled): frozenset({"human"}),
}


def is_allowed(from_status: TaskStatus, to_status: TaskStatus, actor_kind: ActorKind) -> bool:
    return actor_kind in TRANSITIONS.get((from_status, to_status), frozenset())


def allowed_targets(from_status: TaskStatus, actor_kind: ActorKind) -> list[TaskStatus]:
    return [
        to for (frm, to), kinds in TRANSITIONS.items() if frm is from_status and actor_kind in kinds
    ]


async def transition(
    session: AsyncSession,
    task: Task,
    to: TaskStatus,
    actor: Actor,
    feedback: str | None = None,
    *,
    reason: str | None = None,
    data: dict[str, Any] | None = None,
) -> TaskEvent:
    """Apply a status change (flushes, never commits).

    Raises InvalidTransition or FeedbackRequired.
    """
    from_status = task.status
    if not is_allowed(from_status, to, actor.kind):
        raise InvalidTransition(from_status, to, actor)

    feedback = feedback.strip() if feedback else None
    if from_status is S.review and to is S.todo and not feedback:
        raise FeedbackRequired("feedback is required to relaunch a task from review")

    task.status = to
    if to is S.todo:
        # Relaunch: attempts unchanged, feedback replaced by the new instruction (None clears it).
        task.feedback = feedback
        # The previous agent may still be alive (it opened its PR, or its deletion is pending): a
        # task has one active run at most, so stop it before the next attempt.
        await _mark_runs_for_deletion(session, task, only_active=True)

    if to in (S.cancelled, S.done):
        await _mark_runs_for_deletion(session, task, only_active=False)
    elif from_status is S.running and to is S.needs_decision and actor.kind == "github":
        # `agent` label removed while running: stop the sandbox.
        await _mark_runs_for_deletion(session, task, only_active=True)

    # Caller data first: it can never overwrite from/to/feedback/reason.
    event_data: dict[str, Any] = dict(data or {})
    event_data.update({"from": from_status.value, "to": to.value})
    if feedback:
        event_data["feedback"] = feedback
    if reason:
        event_data["reason"] = reason
    event = TaskEvent(
        task_id=task.id, kind=TaskEventKind.status_changed, actor=actor.name, data=event_data
    )
    session.add(event)

    if task.github_issue_number is not None:
        project = await session.get(Project, task.project_id)
        if project is not None and project.github_sync_enabled:
            outbox.enqueue_transition(session, task, from_status, to, reason)

    await session.flush()
    return event


async def _mark_runs_for_deletion(session: AsyncSession, task: Task, *, only_active: bool) -> None:
    query = select(Run).where(
        Run.task_id == task.id,
        Run.status != RunStatus.deleted,
        Run.delete_requested_at.is_(None),
    )
    if only_active:
        query = query.where(Run.status.in_(ACTIVE_RUN_STATUSES))
    now = utcnow()
    for run in (await session.scalars(query)).all():
        run.delete_requested_at = now
