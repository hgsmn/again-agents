"""Task creation: per-project numbering and derived names."""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    CreatorKind,
    Project,
    Repository,
    Task,
    TaskEvent,
    TaskEventKind,
    TaskStatus,
)
from app.domain.naming import branch_name


class RepositoryNotInProject(ValueError):
    """The repository targeted by a task must belong to the task's project (SPEC §2.5)."""


async def next_task_number(session: AsyncSession, project_id: uuid.UUID) -> int:
    """Next number for a project, without gap or duplicate under concurrency.

    Locks the project row until the end of the caller's transaction, so concurrent creations
    in the same project are serialized (other projects are not affected).
    """
    await session.execute(select(Project.id).where(Project.id == project_id).with_for_update())
    current = await session.scalar(
        select(func.coalesce(func.max(Task.number), 0)).where(Task.project_id == project_id)
    )
    return int(current or 0) + 1


async def create_task(
    session: AsyncSession,
    *,
    project: Project,
    repository: Repository,
    title: str,
    created_by_sub: str,
    created_by_kind: CreatorKind,
    actor: str,
    description: str = "",
    role: str = "worker",
    github_issue_number: int | None = None,
    github_issue_node_id: str | None = None,
) -> Task:
    """Create a `todo` task with its number, branch name and `created` event (flush, no commit)."""
    if repository.project_id != project.id:
        raise RepositoryNotInProject(
            f"{repository.full_name} does not belong to project {project.slug}"
        )
    number = await next_task_number(session, project.id)
    max_position = await session.scalar(
        # Every status: a task relaunched later keeps its position, which must stay unique.
        select(func.max(Task.position)).where(Task.project_id == project.id)
    )
    task_id = uuid.uuid4()
    task = Task(
        id=task_id,
        project_id=project.id,
        repository_id=repository.id,
        number=number,
        title=title,
        description=description,
        role=role,
        status=TaskStatus.todo,
        position=float(max_position or 0) + 1.0,
        created_by_sub=created_by_sub,
        created_by_kind=created_by_kind,
        branch_name=branch_name(task_id),
        github_issue_number=github_issue_number,
        github_issue_node_id=github_issue_node_id,
    )
    session.add(task)
    session.add(
        TaskEvent(
            task_id=task_id,
            kind=TaskEventKind.created,
            actor=actor,
            data={"number": number, "title": title},
        )
    )
    await session.flush()
    return task
