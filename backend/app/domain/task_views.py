"""Task queries and read models used by the API."""

from __future__ import annotations

import re
import uuid
from collections.abc import Sequence
from typing import Any

from sqlalchemy import ColumnElement, Select, case, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Repository, Run, Task, TaskEvent, TaskStatus
from app.domain.tasks import allowed_targets

# Kanban column order (SPEC §4.1).
STATUS_ORDER = list(TaskStatus)
EDITABLE_STATUSES = (TaskStatus.todo, TaskStatus.needs_decision)


# `12` or `#12`; ASCII digits only and at most 9 of them (fits in an int4 column).
_TASK_NUMBER = re.compile(r"#?([0-9]{1,9})")


def escape_like(term: str) -> str:
    """Escape LIKE wildcards; the escape character itself first."""
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


class TaskNotEditable(Exception):
    pass


def project_tasks_query(
    project_id: uuid.UUID, status: TaskStatus | None = None, q: str | None = None
) -> Select[Task]:
    order = case({s: i for i, s in enumerate(STATUS_ORDER)}, value=Task.status)
    query = select(Task).where(Task.project_id == project_id)
    if status is not None:
        query = query.where(Task.status == status)
    if q and q.strip():
        term = q.strip()
        like = f"%{escape_like(term)}%"
        conditions: list[ColumnElement[bool]] = [
            Task.title.ilike(like, escape="\\"),
            Task.description.ilike(like, escape="\\"),
        ]
        number = _TASK_NUMBER.fullmatch(term)
        if number is not None:
            conditions.append(Task.number == int(number.group(1)))
        query = query.where(or_(*conditions))
    return query.order_by(order, Task.position, Task.number)


async def task_views(session: AsyncSession, tasks: Sequence[Task]) -> list[dict[str, Any]]:
    repo_ids = {t.repository_id for t in tasks}
    repos: dict[uuid.UUID, str] = {}
    if repo_ids:
        rows = await session.execute(
            select(Repository.id, Repository.full_name).where(Repository.id.in_(repo_ids))
        )
        repos = {rid: name for rid, name in rows.all()}
    views = []
    for t in tasks:
        full_name = repos.get(t.repository_id, "")
        views.append(
            {
                **{c: getattr(t, c) for c in _TASK_COLUMNS},
                "repository_full_name": full_name,
                "github_issue_url": (
                    f"https://github.com/{full_name}/issues/{t.github_issue_number}"
                    if t.github_issue_number is not None and full_name
                    else None
                ),
                "allowed_transitions": allowed_targets(t.status, "human"),
            }
        )
    return views


_TASK_COLUMNS = (
    "id",
    "project_id",
    "repository_id",
    "number",
    "title",
    "description",
    "role",
    "status",
    "position",
    "created_by_sub",
    "created_by_kind",
    "github_issue_number",
    "branch_name",
    "pr_number",
    "pr_url",
    "attempts",
    "feedback",
    "created_at",
    "updated_at",
)


async def task_detail(session: AsyncSession, task: Task) -> dict[str, Any]:
    view = (await task_views(session, [task]))[0]
    runs = (
        await session.scalars(select(Run).where(Run.task_id == task.id).order_by(Run.attempt))
    ).all()
    view["runs"] = list(runs)
    return view


async def task_events(session: AsyncSession, task: Task) -> list[TaskEvent]:
    query = (
        select(TaskEvent)
        .where(TaskEvent.task_id == task.id)
        .order_by(TaskEvent.at.desc(), TaskEvent.created_at.desc(), TaskEvent.id.desc())
    )
    return list((await session.scalars(query)).all())


def update_task(
    task: Task, *, title: str | None, description: str | None, position: float | None
) -> None:
    if (title is not None or description is not None) and task.status not in EDITABLE_STATUSES:
        raise TaskNotEditable(
            f"title and description can only change in todo or needs_decision (now {task.status})"
        )
    if title is not None:
        task.title = title
    if description is not None:
        task.description = description
    if position is not None:
        task.position = position
