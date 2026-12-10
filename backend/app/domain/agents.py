"""Active agents for the game view (SPEC §5.4)."""

from __future__ import annotations

import enum
import uuid
from typing import Any

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.auth.models import CurrentUser
from app.db.models import Project, Run, RunStatus, Task, TaskStatus, Team
from app.domain.visibility import visible_teams_clause


class Activity(enum.StrEnum):
    starting = "starting"
    working = "working"
    waiting_review = "waiting_review"
    blocked = "blocked"


FAILED_RUN_STATUSES = (RunStatus.failed, RunStatus.lost, RunStatus.timeout)
ACTIVE_RUN_STATUSES = (RunStatus.creating, RunStatus.running)
AGENT_TASK_STATUSES = (TaskStatus.running, TaskStatus.review)


def activity_for(run_status: RunStatus, task_status: TaskStatus) -> Activity | None:
    """Activity shown for a run, or None if the run is not an active agent.

    - `creating` -> starting
    - `running` with the task in `review` (sandbox alive after the PR) -> waiting_review
    - `running` otherwise -> working
    - failed/lost/timeout while the task is still `running` (not yet handled) -> blocked
    A sandbox still alive while the task is back in `todo`/`needs_decision` is not an agent.
    """
    if task_status not in AGENT_TASK_STATUSES:
        return None
    if run_status is RunStatus.creating:
        return Activity.starting
    if run_status is RunStatus.running:
        return Activity.waiting_review if task_status is TaskStatus.review else Activity.working
    if run_status in FAILED_RUN_STATUSES and task_status is TaskStatus.running:
        return Activity.blocked
    return None


async def list_agents(
    session: AsyncSession, user: CurrentUser, project_id: uuid.UUID | None = None
) -> list[dict[str, Any]]:
    # Only the latest run of a task is an agent: an old failed attempt of a relaunched task is not.
    newer = aliased(Run)
    has_newer_run = (
        select(newer.id).where(newer.task_id == Run.task_id, newer.attempt > Run.attempt).exists()
    )
    query = (
        select(Run, Task, Project)
        .join(Task, Task.id == Run.task_id)
        .join(Project, Project.id == Task.project_id)
        .join(Team, Team.id == Project.team_id)
        .where(
            visible_teams_clause(user),
            Task.status.in_(AGENT_TASK_STATUSES),
            Run.delete_requested_at.is_(None),
            ~has_newer_run,
            or_(
                Run.status.in_(ACTIVE_RUN_STATUSES),
                and_(Run.status.in_(FAILED_RUN_STATUSES), Task.status == TaskStatus.running),
            ),
        )
        .order_by(Run.started_at.nulls_last(), Run.created_at)
    )
    if project_id is not None:
        query = query.where(Project.id == project_id)
    agents = []
    for run, task, project in (await session.execute(query)).all():
        activity = activity_for(run.status, task.status)
        if activity is None:
            continue
        agents.append(
            {
                "run_id": run.id,
                "task_id": task.id,
                "task_number": task.number,
                "task_title": task.title,
                "project_id": project.id,
                "project_slug": project.slug,
                "role": task.role,
                "status": run.status,
                "activity": activity,
                "started_at": run.started_at,
            }
        )
    return agents
