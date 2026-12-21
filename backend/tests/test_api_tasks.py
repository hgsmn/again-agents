import uuid
from dataclasses import dataclass

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Project, Repository, RunStatus, TaskStatus
from tests.factories import make_project, make_repository, make_run, make_task, make_team, make_user

MEMBER_A = make_user(["equipe-a"], sub="alice")
MEMBER_B = make_user(["equipe-b"], sub="bob")
ADMIN = make_user([], admin=True, sub="admin")


@dataclass
class Ctx:
    project: Project
    repo: Repository


@pytest.fixture
async def ctx(db_session: AsyncSession) -> Ctx:
    team = await make_team(db_session, slug=f"a-{uuid.uuid4().hex[:6]}", oidc_group="equipe-a")
    project = await make_project(db_session, team)
    repo = await make_repository(db_session, project, full_name=f"org/r-{uuid.uuid4().hex[:6]}")
    return Ctx(project, repo)


async def _create(client: httpx.AsyncClient, ctx: Ctx, title: str = "Fix bug") -> dict:  # type: ignore[type-arg]
    r = await client.post(
        f"/api/projects/{ctx.project.id}/tasks",
        json={"title": title, "description": "details", "repository_id": str(ctx.repo.id)},
        headers=MEMBER_A,
    )
    assert r.status_code == 201, r.text
    return r.json()  # type: ignore[no-any-return]


# --- create / list ------------------------------------------------------------------------


async def test_create_task(app_client: httpx.AsyncClient, ctx: Ctx) -> None:
    body = await _create(app_client, ctx)
    assert body["status"] == "todo"
    assert body["number"] == 1
    assert body["role"] == "worker"
    assert body["created_by_sub"] == "alice"
    assert body["created_by_kind"] == "human"
    assert body["branch_name"].startswith("agent/task-")
    assert body["repository_full_name"] == ctx.repo.full_name
    assert set(body["allowed_transitions"]) == {"cancelled"}
    second = await _create(app_client, ctx, "Second")
    assert second["number"] == 2


async def test_create_task_repository_of_other_project(
    app_client: httpx.AsyncClient, ctx: Ctx, db_session: AsyncSession
) -> None:
    other = await make_project(db_session)
    foreign_repo = await make_repository(db_session, other)
    r = await app_client.post(
        f"/api/projects/{ctx.project.id}/tasks",
        json={"title": "x", "repository_id": str(foreign_repo.id)},
        headers=MEMBER_A,
    )
    assert r.status_code == 422
    assert "repository_id" in r.json()["error"]["message"]


@pytest.mark.parametrize(
    "payload",
    [{"title": ""}, {"title": "x" * 201}, {"title": "ok", "description": "d" * 20_001}],
)
async def test_create_task_validation(
    app_client: httpx.AsyncClient, ctx: Ctx, payload: dict[str, str]
) -> None:
    r = await app_client.post(
        f"/api/projects/{ctx.project.id}/tasks",
        json={"repository_id": str(ctx.repo.id), **payload},
        headers=MEMBER_A,
    )
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "validation_error"


async def test_list_tasks_order_and_filters(
    app_client: httpx.AsyncClient, ctx: Ctx, db_session: AsyncSession
) -> None:
    p, r = ctx.project, ctx.repo
    await make_task(db_session, p, r, number=1, title="Done one", status=TaskStatus.done)
    await make_task(db_session, p, r, number=2, title="Todo late", position=2.0)
    await make_task(db_session, p, r, number=3, title="Todo early", position=1.0)
    await make_task(db_session, p, r, number=4, title="Running", status=TaskStatus.running)

    resp = await app_client.get(f"/api/projects/{p.id}/tasks", headers=MEMBER_A)
    assert resp.status_code == 200
    assert [t["number"] for t in resp.json()] == [3, 2, 4, 1]

    resp = await app_client.get(f"/api/projects/{p.id}/tasks?status=todo", headers=MEMBER_A)
    assert [t["number"] for t in resp.json()] == [3, 2]

    resp = await app_client.get(f"/api/projects/{p.id}/tasks?q=early", headers=MEMBER_A)
    assert [t["number"] for t in resp.json()] == [3]

    resp = await app_client.get(f"/api/projects/{p.id}/tasks?q=%234", headers=MEMBER_A)
    assert [t["number"] for t in resp.json()] == [4]

    resp = await app_client.get(f"/api/projects/{p.id}/tasks?status=bogus", headers=MEMBER_A)
    assert resp.status_code == 422


@pytest.mark.parametrize("q", ["#²", "#99999999999", "##4", "\\", "50%", "a_b"])
async def test_list_tasks_odd_queries(
    app_client: httpx.AsyncClient, ctx: Ctx, db_session: AsyncSession, q: str
) -> None:
    await make_task(db_session, ctx.project, ctx.repo, number=4, title="Plain title")
    resp = await app_client.get(
        f"/api/projects/{ctx.project.id}/tasks", params={"q": q}, headers=MEMBER_A
    )
    assert resp.status_code == 200
    assert resp.json() == []


async def test_list_tasks_like_wildcards_are_literal(
    app_client: httpx.AsyncClient, ctx: Ctx, db_session: AsyncSession
) -> None:
    await make_task(db_session, ctx.project, ctx.repo, number=1, title="Reach 50% coverage")
    await make_task(db_session, ctx.project, ctx.repo, number=2, title="Reach 500 users")
    resp = await app_client.get(
        f"/api/projects/{ctx.project.id}/tasks", params={"q": "50%"}, headers=MEMBER_A
    )
    assert [t["number"] for t in resp.json()] == [1]


# --- detail / events ----------------------------------------------------------------------


async def test_get_task_with_runs_and_links(
    app_client: httpx.AsyncClient, ctx: Ctx, db_session: AsyncSession
) -> None:
    task = await make_task(
        db_session,
        ctx.project,
        ctx.repo,
        status=TaskStatus.review,
        github_issue_number=12,
        pr_number=34,
        pr_url="https://github.com/org/r/pull/34",
    )
    await make_run(db_session, task, attempt=1, status=RunStatus.failed)
    await make_run(db_session, task, attempt=2, status=RunStatus.succeeded)
    resp = await app_client.get(f"/api/tasks/{task.id}", headers=MEMBER_A)
    assert resp.status_code == 200
    body = resp.json()
    assert [run["attempt"] for run in body["runs"]] == [1, 2]
    assert body["github_issue_url"] == f"https://github.com/{ctx.repo.full_name}/issues/12"
    assert body["pr_url"].endswith("/pull/34")
    assert set(body["allowed_transitions"]) == {"todo", "cancelled"}


async def test_events_newest_first(app_client: httpx.AsyncClient, ctx: Ctx) -> None:
    task = await _create(app_client, ctx)
    await app_client.post(
        f"/api/tasks/{task['id']}/transition", json={"to": "cancelled"}, headers=MEMBER_A
    )
    resp = await app_client.get(f"/api/tasks/{task['id']}/events", headers=MEMBER_A)
    assert resp.status_code == 200
    assert [e["kind"] for e in resp.json()] == ["status_changed", "created"]
    assert resp.json()[0]["actor"] == "alice"


# --- update -------------------------------------------------------------------------------


async def test_patch_task(app_client: httpx.AsyncClient, ctx: Ctx) -> None:
    task = await _create(app_client, ctx)
    resp = await app_client.patch(
        f"/api/tasks/{task['id']}",
        json={"title": "New title", "description": "New", "position": 7.5},
        headers=MEMBER_A,
    )
    assert resp.status_code == 200
    body = resp.json()
    assert (body["title"], body["description"], body["position"]) == ("New title", "New", 7.5)


@pytest.mark.parametrize("task_status", [TaskStatus.running, TaskStatus.review, TaskStatus.done])
async def test_patch_title_refused_outside_todo_or_needs_decision(
    app_client: httpx.AsyncClient, ctx: Ctx, db_session: AsyncSession, task_status: TaskStatus
) -> None:
    task = await make_task(db_session, ctx.project, ctx.repo, status=task_status)
    resp = await app_client.patch(f"/api/tasks/{task.id}", json={"title": "x"}, headers=MEMBER_A)
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "task_not_editable"
    moved = await app_client.patch(f"/api/tasks/{task.id}", json={"position": 3}, headers=MEMBER_A)
    assert moved.status_code == 200


async def test_patch_position_rejects_nan(app_client: httpx.AsyncClient, ctx: Ctx) -> None:
    task = await _create(app_client, ctx)
    resp = await app_client.patch(
        f"/api/tasks/{task['id']}",
        content='{"position": NaN}',
        headers={**MEMBER_A, "Content-Type": "application/json"},
    )
    assert resp.status_code == 422


async def test_patch_allowed_in_needs_decision(
    app_client: httpx.AsyncClient, ctx: Ctx, db_session: AsyncSession
) -> None:
    task = await make_task(db_session, ctx.project, ctx.repo, status=TaskStatus.needs_decision)
    resp = await app_client.patch(
        f"/api/tasks/{task.id}", json={"description": "clarified"}, headers=MEMBER_A
    )
    assert resp.status_code == 200


# --- transitions --------------------------------------------------------------------------


async def test_transition_cancel(app_client: httpx.AsyncClient, ctx: Ctx) -> None:
    task = await _create(app_client, ctx)
    resp = await app_client.post(
        f"/api/tasks/{task['id']}/transition", json={"to": "cancelled"}, headers=MEMBER_A
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "cancelled"


async def test_forbidden_transition_is_409(app_client: httpx.AsyncClient, ctx: Ctx) -> None:
    task = await _create(app_client, ctx)
    # todo -> running is a system transition: a human cannot trigger it.
    resp = await app_client.post(
        f"/api/tasks/{task['id']}/transition", json={"to": "running"}, headers=MEMBER_A
    )
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "invalid_transition"


async def test_relaunch_from_review_without_feedback_is_422(
    app_client: httpx.AsyncClient, ctx: Ctx, db_session: AsyncSession
) -> None:
    task = await make_task(db_session, ctx.project, ctx.repo, status=TaskStatus.review)
    url = f"/api/tasks/{task.id}/transition"
    resp = await app_client.post(url, json={"to": "todo"}, headers=MEMBER_A)
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "feedback_required"
    resp = await app_client.post(url, json={"to": "todo", "feedback": "  "}, headers=MEMBER_A)
    assert resp.status_code == 422
    resp = await app_client.post(
        url, json={"to": "todo", "feedback": "add tests"}, headers=MEMBER_A
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "todo"
    assert resp.json()["feedback"] == "add tests"


async def test_relaunch_from_needs_decision_without_feedback(
    app_client: httpx.AsyncClient, ctx: Ctx, db_session: AsyncSession
) -> None:
    task = await make_task(db_session, ctx.project, ctx.repo, status=TaskStatus.needs_decision)
    resp = await app_client.post(
        f"/api/tasks/{task.id}/transition", json={"to": "todo"}, headers=MEMBER_A
    )
    assert resp.status_code == 200


async def test_admin_can_act_on_any_team(app_client: httpx.AsyncClient, ctx: Ctx) -> None:
    task = await _create(app_client, ctx)
    resp = await app_client.get(f"/api/tasks/{task['id']}", headers=ADMIN)
    assert resp.status_code == 200


# --- 404 for another team on every endpoint -----------------------------------------------


@pytest.mark.parametrize(
    ("method", "path", "payload"),
    [
        ("GET", "/api/projects/{project}/tasks", None),
        ("POST", "/api/projects/{project}/tasks", {"title": "x", "repository_id": "{repo}"}),
        ("GET", "/api/tasks/{task}", None),
        ("PATCH", "/api/tasks/{task}", {"title": "x"}),
        ("POST", "/api/tasks/{task}/transition", {"to": "cancelled"}),
        ("GET", "/api/tasks/{task}/events", None),
    ],
)
async def test_other_team_gets_404(
    app_client: httpx.AsyncClient,
    ctx: Ctx,
    db_session: AsyncSession,
    method: str,
    path: str,
    payload: dict[str, str] | None,
) -> None:
    task = await make_task(db_session, ctx.project, ctx.repo)
    ids = {"project": str(ctx.project.id), "task": str(task.id), "repo": str(ctx.repo.id)}
    url = path.format(**ids)
    body = {k: v.format(**ids) for k, v in payload.items()} if payload else None
    resp = await app_client.request(method, url, json=body, headers=MEMBER_B)
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "not_found"


async def test_unknown_task_is_404(app_client: httpx.AsyncClient) -> None:
    resp = await app_client.get(f"/api/tasks/{uuid.uuid4()}", headers=ADMIN)
    assert resp.status_code == 404


# --- Audit: values PostgreSQL refuses ------------------------------------------------------


async def test_nul_character_is_422_not_500(app_client: httpx.AsyncClient, ctx: Ctx) -> None:
    created = await app_client.post(
        f"/api/projects/{ctx.project.id}/tasks",
        json={"title": "a\x00b", "repository_id": str(ctx.repo.id)},
        headers=MEMBER_A,
    )
    assert created.status_code == 422
    assert created.json()["error"]["code"] == "validation_error"


@pytest.mark.parametrize("path", ["tasks", "memory"])
async def test_nul_character_in_search_is_422(
    app_client: httpx.AsyncClient, ctx: Ctx, path: str
) -> None:
    r = await app_client.get(f"/api/projects/{ctx.project.id}/{path}?q=%00", headers=MEMBER_A)
    assert r.status_code == 422


async def test_new_task_goes_after_every_task_of_the_project(
    app_client: httpx.AsyncClient, ctx: Ctx, db_session: AsyncSession
) -> None:
    """A task that comes back to `todo` keeps its position: no tie with the tasks created since."""
    await make_task(
        db_session, ctx.project, ctx.repo, number=1, position=4.0, status=TaskStatus.review
    )
    assert (await _create(app_client, ctx))["position"] == 5.0
