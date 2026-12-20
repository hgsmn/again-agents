"""Visibility rule (SPEC §3.3), implemented once.

A user sees a team, its projects, their tasks, runs and agents if `team.oidc_group` is one of the
user's groups, or if the user is platform admin. Invisible resources are reported as missing (404).
"""

from __future__ import annotations

import uuid

from sqlalchemy import ColumnElement, Select, select, true
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.models import CurrentUser, normalize_group
from app.db.models import MemoryEntry, Project, Run, Task, Team


class NotFound(LookupError):
    """The resource does not exist or is not visible to the user (always reported as 404)."""


def can_see_team(user: CurrentUser, team: Team) -> bool:
    return user.is_platform_admin or normalize_group(team.oidc_group) in user.groups


def is_team_member(user: CurrentUser, team: Team) -> bool:
    """Membership regardless of admin status."""
    return normalize_group(team.oidc_group) in user.groups


def visible_teams_clause(user: CurrentUser) -> ColumnElement[bool]:
    """WHERE clause on `teams` selecting the teams visible to the user."""
    if user.is_platform_admin:
        return true()
    # Groups are stored as configured; accept both `/x` and `x` forms.
    accepted = set(user.groups) | {f"/{g}" for g in user.groups}
    return Team.oidc_group.in_(sorted(accepted))


def visible_projects(user: CurrentUser) -> Select[Project]:
    return select(Project).join(Team, Team.id == Project.team_id).where(visible_teams_clause(user))


def visible_tasks(user: CurrentUser) -> Select[Task]:
    return (
        select(Task)
        .join(Project, Project.id == Task.project_id)
        .join(Team, Team.id == Project.team_id)
        .where(visible_teams_clause(user))
    )


async def get_visible_team(session: AsyncSession, user: CurrentUser, team_id: uuid.UUID) -> Team:
    team = await session.get(Team, team_id)
    if team is None or not can_see_team(user, team):
        raise NotFound("team")
    return team


async def get_visible_project(
    session: AsyncSession, user: CurrentUser, project_id: uuid.UUID
) -> Project:
    project = await session.scalar(visible_projects(user).where(Project.id == project_id))
    if project is None:
        raise NotFound("project")
    return project


async def get_visible_task(
    session: AsyncSession,
    user: CurrentUser,
    task_id: uuid.UUID,
    *,
    project_id: uuid.UUID | None = None,
    for_update: bool = False,
) -> Task:
    query = visible_tasks(user).where(Task.id == task_id)
    if project_id is not None:
        query = query.where(Task.project_id == project_id)
    if for_update:
        query = query.with_for_update(of=Task)
    task = await session.scalar(query)
    if task is None:
        raise NotFound("task")
    return task


async def get_visible_run(session: AsyncSession, user: CurrentUser, run_id: uuid.UUID) -> Run:
    run = await session.scalar(
        select(Run)
        .join(Task, Task.id == Run.task_id)
        .join(Project, Project.id == Task.project_id)
        .join(Team, Team.id == Project.team_id)
        .where(Run.id == run_id, visible_teams_clause(user))
    )
    if run is None:
        raise NotFound("run")
    return run


async def get_visible_memory_entry(
    session: AsyncSession, user: CurrentUser, entry_id: uuid.UUID
) -> MemoryEntry:
    """A memory entry is visible with its team (project- and team-scope entries alike)."""
    entry = await session.get(MemoryEntry, entry_id)
    if entry is None:
        raise NotFound("memory entry")
    team = await session.get(Team, entry.team_id)
    if team is None or not can_see_team(user, team):
        raise NotFound("memory entry")
    return entry
