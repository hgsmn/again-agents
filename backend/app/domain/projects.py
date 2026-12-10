"""Teams, projects and repositories: creation and read models."""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Sequence
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.models import normalize_group
from app.db.models import Project, Repository, Task, TaskStatus, Team

# github_repo_id is unknown when a repository is declared by name; it is resolved later
# (provisioning or first webhook matched by full name).
UNKNOWN_GITHUB_REPO_ID = 0


class AlreadyExists(Exception):
    pass


async def create_team(session: AsyncSession, *, slug: str, name: str, oidc_group: str) -> Team:
    # `/x` and `x` designate the same group: store the normalized form.
    oidc_group = normalize_group(oidc_group)
    existing = await session.scalar(
        select(Team).where(
            (Team.slug == slug) | Team.oidc_group.in_([oidc_group, f"/{oidc_group}"])
        )
    )
    if existing is not None:
        raise AlreadyExists("a team with this slug or OIDC group already exists")
    team = Team(slug=slug, name=name, oidc_group=oidc_group, openshell_workspace=slug)
    session.add(team)
    await session.flush()
    return team


async def add_repository(
    session: AsyncSession, project: Project, full_name: str, default_branch: str = "main"
) -> Repository:
    existing = await session.scalar(
        select(Repository).where(func.lower(Repository.full_name) == full_name.lower())
    )
    if existing is not None:
        raise AlreadyExists(f"repository {full_name} already belongs to a project")
    repo = Repository(
        project_id=project.id,
        full_name=full_name,
        github_repo_id=UNKNOWN_GITHUB_REPO_ID,
        default_branch=default_branch,
    )
    session.add(repo)
    await session.flush()
    return repo


async def create_project(
    session: AsyncSession,
    *,
    team: Team,
    slug: str,
    name: str,
    repositories: Sequence[str],
    max_concurrent_runs: int,
    github_installation_id: int | None,
) -> Project:
    duplicate = await session.scalar(
        select(Project.id).where(Project.team_id == team.id, Project.slug == slug)
    )
    if duplicate is not None:
        raise AlreadyExists(f"project {slug} already exists in team {team.slug}")
    if len({r.lower() for r in repositories}) != len(repositories):
        raise AlreadyExists("duplicate repository in the request")
    project = Project(
        team_id=team.id,
        slug=slug,
        name=name,
        max_concurrent_runs=max_concurrent_runs,
        github_installation_id=github_installation_id,
    )
    session.add(project)
    await session.flush()
    for full_name in repositories:
        await add_repository(session, project, full_name)
    return project


async def project_views(session: AsyncSession, projects: Sequence[Project]) -> list[dict[str, Any]]:
    """Read models with team slug, repositories and task counters per status (batched)."""
    if not projects:
        return []
    ids = [p.id for p in projects]
    teams = {
        t.id: t
        for t in (
            await session.scalars(select(Team).where(Team.id.in_({p.team_id for p in projects})))
        ).all()
    }
    repos: dict[uuid.UUID, list[Repository]] = defaultdict(list)
    for repo in (
        await session.scalars(
            select(Repository).where(Repository.project_id.in_(ids)).order_by(Repository.full_name)
        )
    ).all():
        repos[repo.project_id].append(repo)
    counts: dict[uuid.UUID, dict[TaskStatus, int]] = {
        pid: dict.fromkeys(TaskStatus, 0) for pid in ids
    }
    rows = await session.execute(
        select(Task.project_id, Task.status, func.count())
        .where(Task.project_id.in_(ids))
        .group_by(Task.project_id, Task.status)
    )
    for project_id, task_status, count in rows.all():
        counts[project_id][task_status] = count
    return [
        {
            "id": p.id,
            "team_id": p.team_id,
            "team_slug": teams[p.team_id].slug,
            "slug": p.slug,
            "name": p.name,
            "max_concurrent_runs": p.max_concurrent_runs,
            "github_sync_enabled": p.github_sync_enabled,
            "github_installation_id": p.github_installation_id,
            "provisioning_status": p.provisioning_status,
            "provisioning_error": p.provisioning_error,
            "repositories": repos[p.id],
            "task_counts": counts[p.id],
            "created_at": p.created_at,
            "updated_at": p.updated_at,
        }
        for p in projects
    ]
