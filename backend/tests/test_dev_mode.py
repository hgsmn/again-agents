import uuid

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import VisibleProject, VisibleTask
from app.auth.dependencies import CurrentUserDep
from tests.factories import make_project, make_task, make_team, make_user


@pytest.fixture
def probe_app(app: FastAPI) -> FastAPI:
    """Adds probe routes using the real dependencies (current_user, visibility loaders)."""

    @app.get("/api/_probe/me")
    async def me(user: CurrentUserDep) -> dict[str, object]:
        return {"sub": user.sub, "groups": sorted(user.groups), "admin": user.is_platform_admin}

    @app.get("/api/_probe/projects/{project_id}")
    async def project(p: VisibleProject) -> dict[str, str]:
        return {"id": str(p.id)}

    @app.get("/api/_probe/projects/{project_id}/tasks/{task_id}")
    async def task(t: VisibleTask) -> dict[str, str]:
        return {"id": str(t.id)}

    return app


async def test_dev_headers(probe_app: FastAPI, app_client: httpx.AsyncClient) -> None:
    response = await app_client.get(
        "/api/_probe/me",
        headers={"X-Dev-User": "bob", "X-Dev-Groups": "/equipe-a, equipe-b", "X-Dev-Admin": "true"},
    )
    assert response.status_code == 200
    assert response.json() == {"sub": "bob", "groups": ["equipe-a", "equipe-b"], "admin": True}


async def test_dev_defaults(probe_app: FastAPI, app_client: httpx.AsyncClient) -> None:
    response = await app_client.get("/api/_probe/me")
    assert response.json() == {"sub": "dev-user", "groups": ["equipe-demo"], "admin": False}


async def test_dev_empty_groups(probe_app: FastAPI, app_client: httpx.AsyncClient) -> None:
    response = await app_client.get("/api/_probe/me", headers={"X-Dev-Groups": ""})
    assert response.json()["groups"] == []


@pytest.mark.parametrize(
    ("headers", "status"),
    [
        pytest.param(make_user(["equipe-a"]), 200, id="member"),
        pytest.param(make_user(["/equipe-a"]), 200, id="member-slash"),
        pytest.param(make_user(["equipe-b"]), 404, id="non-member"),
        pytest.param(make_user([]), 404, id="no-group"),
        pytest.param(make_user([], admin=True), 200, id="platform-admin"),
    ],
)
async def test_visibility_matrix_over_http(
    probe_app: FastAPI,
    app_client: httpx.AsyncClient,
    db_session: AsyncSession,
    headers: dict[str, str],
    status: int,
) -> None:
    team = await make_team(db_session, slug=f"a-{uuid.uuid4().hex[:6]}", oidc_group="equipe-a")
    project = await make_project(db_session, team)
    task = await make_task(db_session, project)

    r = await app_client.get(f"/api/_probe/projects/{project.id}", headers=headers)
    assert r.status_code == status
    r = await app_client.get(f"/api/_probe/projects/{project.id}/tasks/{task.id}", headers=headers)
    assert r.status_code == status
    if status == 404:
        assert r.json() == {"error": {"code": "not_found", "message": "resource not found"}}


async def test_task_of_other_project_is_404(
    probe_app: FastAPI, app_client: httpx.AsyncClient, db_session: AsyncSession
) -> None:
    team = await make_team(db_session, oidc_group="equipe-a")
    project = await make_project(db_session, team)
    other = await make_project(db_session, team)
    task = await make_task(db_session, project)
    r = await app_client.get(
        f"/api/_probe/projects/{other.id}/tasks/{task.id}", headers=make_user(["equipe-a"])
    )
    assert r.status_code == 404


async def test_oidc_mode_ignores_dev_headers() -> None:
    from app.config import Settings
    from app.main import create_app

    application = create_app(Settings(env="test", auth_mode="oidc", database_url=None))

    @application.get("/api/_probe/me")
    async def me(user: CurrentUserDep) -> dict[str, str]:
        return {"sub": user.sub}

    transport = httpx.ASGITransport(app=application)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        r = await client.get("/api/_probe/me", headers=make_user(["equipe-a"], admin=True))
    assert r.status_code == 401
    assert r.headers["WWW-Authenticate"] == "Bearer"
    assert r.json()["error"]["code"] == "unauthorized"
