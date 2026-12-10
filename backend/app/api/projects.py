"""Projects and repositories (SPEC §5.2)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request, status

from app.api.deps import SessionDep, VisibleProject
from app.api.errors import ERROR_RESPONSES, conflict, forbidden
from app.api.schemas import ProjectCreate, ProjectOut, ProjectUpdate, RepositoryCreate
from app.auth.dependencies import CurrentUserDep
from app.auth.models import CurrentUser
from app.db.models import Project
from app.domain.projects import AlreadyExists, add_repository, create_project, project_views
from app.domain.visibility import get_visible_team, visible_projects
from app.provisioning.ports import ProjectProvisioner

router = APIRouter(prefix="/projects", tags=["projects"], responses=ERROR_RESPONSES)


def _require_admin(user: CurrentUser) -> None:
    if not user.is_platform_admin:
        raise forbidden("platform admin only")


def _provisioner(request: Request) -> ProjectProvisioner:
    provisioner: ProjectProvisioner = request.app.state.provisioner
    return provisioner


async def _view(session: SessionDep, project: Project) -> dict[str, Any]:
    return (await project_views(session, [project]))[0]


@router.get("", response_model=list[ProjectOut], operation_id="listProjects")
async def list_projects(user: CurrentUserDep, session: SessionDep) -> list[dict[str, Any]]:
    projects = (await session.scalars(visible_projects(user).order_by(Project.name))).all()
    return await project_views(session, projects)


@router.post(
    "",
    response_model=ProjectOut,
    status_code=status.HTTP_201_CREATED,
    operation_id="createProject",
)
async def post_project(
    body: ProjectCreate, user: CurrentUserDep, session: SessionDep, request: Request
) -> dict[str, Any]:
    _require_admin(user)
    team = await get_visible_team(session, user, body.team_id)
    try:
        project = await create_project(
            session,
            team=team,
            slug=body.slug,
            name=body.name,
            repositories=body.repositories,
            max_concurrent_runs=body.max_concurrent_runs,
            github_installation_id=body.github_installation_id,
        )
    except AlreadyExists as exc:
        raise conflict(str(exc)) from exc
    await session.commit()
    await _provisioner(request).start(session, project)
    await session.commit()
    return await _view(session, project)


@router.get("/{project_id}", response_model=ProjectOut, operation_id="getProject")
async def get_project(project: VisibleProject, session: SessionDep) -> dict[str, Any]:
    return await _view(session, project)


@router.patch("/{project_id}", response_model=ProjectOut, operation_id="updateProject")
async def patch_project(
    body: ProjectUpdate, project: VisibleProject, user: CurrentUserDep, session: SessionDep
) -> dict[str, Any]:
    _require_admin(user)
    for field, value in body.model_dump(exclude_unset=True).items():
        if value is None:
            continue
        setattr(project, field, value)
    await session.commit()
    return await _view(session, project)


@router.post(
    "/{project_id}/repositories",
    response_model=ProjectOut,
    status_code=status.HTTP_201_CREATED,
    operation_id="addRepository",
)
async def post_repository(
    body: RepositoryCreate,
    project: VisibleProject,
    user: CurrentUserDep,
    session: SessionDep,
    request: Request,
) -> dict[str, Any]:
    _require_admin(user)
    try:
        await add_repository(session, project, body.full_name, body.default_branch)
    except AlreadyExists as exc:
        raise conflict(str(exc)) from exc
    await session.commit()
    await _provisioner(request).start(session, project)
    await session.commit()
    return await _view(session, project)
