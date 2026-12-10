"""Test data builders (flush only: the db_session transaction is rolled back after each test)."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    CreatorKind,
    Project,
    ProvisioningStatus,
    Repository,
    Run,
    RunStatus,
    Task,
    TaskStatus,
    Team,
)


def _short() -> str:
    return uuid.uuid4().hex[:8]


async def make_team(session: AsyncSession, **kw: Any) -> Team:
    slug = kw.pop("slug", f"team-{_short()}")
    team = Team(
        slug=slug,
        name=kw.pop("name", slug),
        oidc_group=kw.pop("oidc_group", slug),
        openshell_workspace=kw.pop("openshell_workspace", slug),
        **kw,
    )
    session.add(team)
    await session.flush()
    return team


async def make_project(session: AsyncSession, team: Team | None = None, **kw: Any) -> Project:
    team = team or await make_team(session)
    slug = kw.pop("slug", f"proj-{_short()}")
    project = Project(
        team_id=team.id,
        slug=slug,
        name=kw.pop("name", slug),
        provisioning_status=kw.pop("provisioning_status", ProvisioningStatus.ready),
        **kw,
    )
    session.add(project)
    await session.flush()
    return project


async def make_repository(session: AsyncSession, project: Project, **kw: Any) -> Repository:
    repo = Repository(
        project_id=project.id,
        full_name=kw.pop("full_name", f"org/repo-{_short()}"),
        github_repo_id=kw.pop("github_repo_id", 1000),
        **kw,
    )
    session.add(repo)
    await session.flush()
    return repo


async def make_task(
    session: AsyncSession,
    project: Project | None = None,
    repository: Repository | None = None,
    **kw: Any,
) -> Task:
    project = project or await make_project(session)
    repository = repository or await make_repository(session, project)
    task_id = kw.pop("id", uuid.uuid4())
    task = Task(
        id=task_id,
        project_id=project.id,
        repository_id=repository.id,
        number=kw.pop("number", 1),
        title=kw.pop("title", "Do something"),
        description=kw.pop("description", ""),
        status=kw.pop("status", TaskStatus.todo),
        created_by_sub=kw.pop("created_by_sub", "user-1"),
        created_by_kind=kw.pop("created_by_kind", CreatorKind.human),
        branch_name=kw.pop("branch_name", f"agent/task-{task_id.hex[:8]}"),
        **kw,
    )
    session.add(task)
    await session.flush()
    return task


async def make_run(session: AsyncSession, task: Task, **kw: Any) -> Run:
    attempt = kw.pop("attempt", 1)
    run = Run(
        task_id=task.id,
        attempt=attempt,
        runtime=kw.pop("runtime", "fake"),
        sandbox_name=kw.pop("sandbox_name", f"t-{task.id.hex[:8]}-{attempt}"),
        workspace=kw.pop("workspace", "ws"),
        status=kw.pop("status", RunStatus.running),
        **kw,
    )
    session.add(run)
    await session.flush()
    return run


def make_user(
    groups: list[str] | None = None, *, admin: bool = False, sub: str = "user-1"
) -> dict[str, str]:
    """Dev-mode headers for a user (SPEC §3.2)."""
    headers = {"X-Dev-User": sub, "X-Dev-Groups": ",".join(groups or [])}
    if admin:
        headers["X-Dev-Admin"] = "true"
    return headers
