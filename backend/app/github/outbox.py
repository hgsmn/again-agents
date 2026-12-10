"""GitHub outbox: rows written in the same transaction as a task transition (SPEC §7.3).

The worker that pushes them to GitHub comes with T16; this module only enqueues.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import GithubOutbox, OutboxAction, Task, TaskStatus


def status_label(status: TaskStatus) -> str | None:
    """`agent:<state>` label for a status; `todo` has no label."""
    if status is TaskStatus.todo:
        return None
    return "agent:" + status.value.replace("_", "-")


def enqueue(
    session: AsyncSession, task: Task, action: OutboxAction, payload: dict[str, Any]
) -> GithubOutbox:
    row = GithubOutbox(task_id=task.id, action=action, payload=payload)
    session.add(row)
    return row


def enqueue_transition(
    session: AsyncSession,
    task: Task,
    from_status: TaskStatus,
    to_status: TaskStatus,
    reason: str | None = None,
) -> list[GithubOutbox]:
    """Outbox rows for a transition of a task linked to an issue (hook called by transition())."""
    rows = [
        enqueue(
            session,
            task,
            OutboxAction.set_label,
            {
                "issue_number": task.github_issue_number,
                "add": status_label(to_status),
                "remove": status_label(from_status),
            },
        )
    ]
    comment = _comment_for(task, to_status, reason)
    if comment is not None:
        rows.append(
            enqueue(
                session,
                task,
                OutboxAction.comment,
                {"issue_number": task.github_issue_number, "body": comment},
            )
        )
    return rows


def _comment_for(task: Task, to_status: TaskStatus, reason: str | None) -> str | None:
    if to_status is TaskStatus.running:
        return f"Agent démarré, tentative {task.attempts}."
    if to_status is TaskStatus.review and task.pr_url:
        return f"PR ouverte : {task.pr_url}"
    if to_status is TaskStatus.needs_decision:
        return f"Agent arrêté : {reason or 'raison inconnue'}, à décider dans le kanban."
    return None
