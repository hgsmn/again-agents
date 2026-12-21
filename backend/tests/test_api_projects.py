import uuid

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import ProvisioningStatus, TaskStatus, Team
from tests.factories import make_project, make_repository, make_task, make_team, make_user

ADMIN = make_user([], admin=True, sub="admin")
MEMBER_A = make_user(["equipe-a"], sub="alice")
MEMBER_B = make_user(["equipe-b"], sub="bob")


def _uniq(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:6]}"


@pytest.fixture
async def team_a(db_session: AsyncSession) -> Team:
    return await make_team(db_session, slug=_uniq("a"), oidc_group="equipe-a")


# --- /api/me ------------------------------------------------------------------------------


async def test_me(app_client: httpx.AsyncClient, team_a: Team, db_session: AsyncSession) -> None:
    await make_team(db_session, slug=_uniq("b"), oidc_group="equipe-b")
    r = await app_client.get("/api/me", headers=MEMBER_A)
    assert r.status_code == 200
    body = r.json()
    assert body["sub"] == "alice"
    assert body["groups"] == ["equipe-a"]
    assert body["is_platform_admin"] is False
    assert [t["id"] for t in body["teams"]] == [str(team_a.id)]


async def test_me_requires_auth_in_oidc_mode(engine: object) -> None:
    from app.config import Settings
    from app.main import create_app

    app = create_app(Settings(env="test", auth_mode="oidc", database_url=None))
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        r = await client.get("/api/me")
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "unauthorized"


# --- /api/teams -----------------------------------------------------------------------------


async def test_list_teams_filters_by_visibility(
    app_client: httpx.AsyncClient, team_a: Team, db_session: AsyncSession
) -> None:
    team_b = await make_team(db_session, slug=_uniq("b"), oidc_group="equipe-b")
    r = await app_client.get("/api/teams", headers=MEMBER_A)
    ids = {t["id"] for t in r.json()}
    assert str(team_a.id) in ids and str(team_b.id) not in ids
    r = await app_client.get("/api/teams", headers=ADMIN)
    assert {str(team_a.id), str(team_b.id)} <= {t["id"] for t in r.json()}


async def test_create_team_admin(app_client: httpx.AsyncClient) -> None:
    slug = _uniq("new")
    r = await app_client.post(
        "/api/teams", json={"slug": slug, "name": "New", "oidc_group": "/new"}, headers=ADMIN
    )
    assert r.status_code == 201
    assert r.json()["openshell_workspace"] == slug
    assert r.json()["oidc_group"] == "new"
    same_group = await app_client.post(
        "/api/teams", json={"slug": _uniq("n2"), "name": "N2", "oidc_group": "new"}, headers=ADMIN
    )
    assert same_group.status_code == 409
    dup = await app_client.post(
        "/api/teams", json={"slug": slug, "name": "Dup", "oidc_group": "other"}, headers=ADMIN
    )
    assert dup.status_code == 409


async def test_create_team_forbidden_for_non_admin(app_client: httpx.AsyncClient) -> None:
    r = await app_client.post(
        "/api/teams", json={"slug": _uniq("x"), "name": "X", "oidc_group": "x"}, headers=MEMBER_A
    )
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "forbidden"


async def test_create_team_invalid_slug(app_client: httpx.AsyncClient) -> None:
    r = await app_client.post(
        "/api/teams", json={"slug": "Bad Slug", "name": "X", "oidc_group": "x"}, headers=ADMIN
    )
    assert r.status_code == 422


# --- /api/projects --------------------------------------------------------------------------


async def test_create_project_and_provisioning(
    app: FastAPI, app_client: httpx.AsyncClient, team_a: Team
) -> None:
    slug = _uniq("portail")
    r = await app_client.post(
        "/api/projects",
        json={
            "team_id": str(team_a.id),
            "slug": slug,
            "name": "Portail",
            "repositories": [f"org/{slug}-front", f"org/{slug}-back"],
            "max_concurrent_runs": 2,
        },
        headers=ADMIN,
    )
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["provisioning_status"] == ProvisioningStatus.ready
    assert body["max_concurrent_runs"] == 2
    assert body["team_slug"] == team_a.slug
    assert sorted(x["full_name"] for x in body["repositories"]) == [
        f"org/{slug}-back",
        f"org/{slug}-front",
    ]
    assert body["task_counts"] == dict.fromkeys([s.value for s in TaskStatus], 0)
    assert app.state.provisioner.calls == [slug]


async def test_create_project_forbidden_for_non_admin(
    app_client: httpx.AsyncClient, team_a: Team
) -> None:
    r = await app_client.post(
        "/api/projects",
        json={"team_id": str(team_a.id), "slug": _uniq("p"), "name": "P"},
        headers=MEMBER_A,
    )
    assert r.status_code == 403


async def test_create_project_conflicts(
    app_client: httpx.AsyncClient, team_a: Team, db_session: AsyncSession
) -> None:
    project = await make_project(db_session, team_a)
    repo = await make_repository(db_session, project)
    same_slug = await app_client.post(
        "/api/projects",
        json={"team_id": str(team_a.id), "slug": project.slug, "name": "P"},
        headers=ADMIN,
    )
    assert same_slug.status_code == 409
    taken_repo = await app_client.post(
        "/api/projects",
        json={
            "team_id": str(team_a.id),
            "slug": _uniq("p"),
            "name": "P",
            "repositories": [repo.full_name.upper()],
        },
        headers=ADMIN,
    )
    assert taken_repo.status_code == 409


async def test_create_project_unknown_team(app_client: httpx.AsyncClient) -> None:
    r = await app_client.post(
        "/api/projects",
        json={"team_id": str(uuid.uuid4()), "slug": _uniq("p"), "name": "P"},
        headers=ADMIN,
    )
    assert r.status_code == 404


@pytest.mark.parametrize(
    "bad",
    [{"max_concurrent_runs": 0}, {"max_concurrent_runs": 21}, {"repositories": ["not-a-repo"]}],
)
async def test_create_project_validation(
    app_client: httpx.AsyncClient, team_a: Team, bad: dict[str, object]
) -> None:
    payload = {"team_id": str(team_a.id), "slug": _uniq("p"), "name": "P", **bad}
    r = await app_client.post("/api/projects", json=payload, headers=ADMIN)
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "validation_error"


async def test_list_projects_with_counters(
    app_client: httpx.AsyncClient, team_a: Team, db_session: AsyncSession
) -> None:
    project = await make_project(db_session, team_a)
    repo = await make_repository(db_session, project)
    await make_task(db_session, project, repo, number=1, status=TaskStatus.todo)
    await make_task(db_session, project, repo, number=2, status=TaskStatus.todo)
    await make_task(db_session, project, repo, number=3, status=TaskStatus.done)
    team_b = await make_team(db_session, slug=_uniq("b"), oidc_group="equipe-b")
    hidden = await make_project(db_session, team_b)

    r = await app_client.get("/api/projects", headers=MEMBER_A)
    assert r.status_code == 200
    by_id = {p["id"]: p for p in r.json()}
    assert str(hidden.id) not in by_id
    counts = by_id[str(project.id)]["task_counts"]
    assert counts["todo"] == 2 and counts["done"] == 1 and counts["running"] == 0


async def test_get_project(
    app_client: httpx.AsyncClient, team_a: Team, db_session: AsyncSession
) -> None:
    project = await make_project(db_session, team_a)
    r = await app_client.get(f"/api/projects/{project.id}", headers=MEMBER_A)
    assert r.status_code == 200
    assert r.json()["slug"] == project.slug


@pytest.mark.parametrize(
    ("method", "suffix", "payload"),
    [
        ("GET", "", None),
        ("PATCH", "", {"name": "x"}),
        ("POST", "/repositories", {"full_name": "org/other-team-repo"}),
    ],
)
async def test_other_team_gets_404(
    app_client: httpx.AsyncClient,
    team_a: Team,
    db_session: AsyncSession,
    method: str,
    suffix: str,
    payload: dict[str, str] | None,
) -> None:
    project = await make_project(db_session, team_a)
    r = await app_client.request(
        method, f"/api/projects/{project.id}{suffix}", json=payload, headers=MEMBER_B
    )
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "not_found"


async def test_patch_project(
    app_client: httpx.AsyncClient, team_a: Team, db_session: AsyncSession
) -> None:
    project = await make_project(db_session, team_a)
    r = await app_client.patch(
        f"/api/projects/{project.id}",
        json={"name": "Renamed", "max_concurrent_runs": 5, "github_sync_enabled": False},
        headers=ADMIN,
    )
    assert r.status_code == 200
    body = r.json()
    assert (body["name"], body["max_concurrent_runs"], body["github_sync_enabled"]) == (
        "Renamed",
        5,
        False,
    )
    forbidden = await app_client.patch(
        f"/api/projects/{project.id}", json={"name": "Nope"}, headers=MEMBER_A
    )
    assert forbidden.status_code == 403
    invalid = await app_client.patch(
        f"/api/projects/{project.id}", json={"max_concurrent_runs": 99}, headers=ADMIN
    )
    assert invalid.status_code == 422


async def test_add_repository(
    app: FastAPI, app_client: httpx.AsyncClient, team_a: Team, db_session: AsyncSession
) -> None:
    project = await make_project(db_session, team_a)
    name = f"org/{_uniq('repo')}"
    r = await app_client.post(
        f"/api/projects/{project.id}/repositories", json={"full_name": name}, headers=ADMIN
    )
    assert r.status_code == 201
    assert [x["full_name"] for x in r.json()["repositories"]] == [name]
    assert app.state.provisioner.calls == [project.slug]
    dup = await app_client.post(
        f"/api/projects/{project.id}/repositories", json={"full_name": name}, headers=ADMIN
    )
    assert dup.status_code == 409
    forbidden = await app_client.post(
        f"/api/projects/{project.id}/repositories",
        json={"full_name": f"org/{_uniq('r')}"},
        headers=MEMBER_A,
    )
    assert forbidden.status_code == 403


async def test_openapi_is_served(app_client: httpx.AsyncClient) -> None:
    r = await app_client.get("/api/openapi.json")
    assert r.status_code == 200
    assert "/api/projects/{project_id}" in r.json()["paths"]


# --- Audit: values refused by validation ---------------------------------------------------


@pytest.mark.parametrize("group", ["/", " // "])
async def test_team_group_empty_once_normalized_is_422(
    app_client: httpx.AsyncClient, group: str
) -> None:
    body = {"slug": _uniq("t"), "name": "T", "oidc_group": group}
    assert (await app_client.post("/api/teams", json=body, headers=ADMIN)).status_code == 422


@pytest.mark.parametrize("installation_id", [0, 2**63])
async def test_installation_id_out_of_range_is_422(
    app_client: httpx.AsyncClient, team_a: Team, installation_id: int
) -> None:
    body = {
        "team_id": str(team_a.id),
        "slug": _uniq("p"),
        "name": "P",
        "github_installation_id": installation_id,
    }
    assert (await app_client.post("/api/projects", json=body, headers=ADMIN)).status_code == 422
