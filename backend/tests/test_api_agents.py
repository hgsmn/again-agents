import uuid
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Project, RunStatus, TaskStatus, Team
from app.domain.agents import Activity, activity_for
from tests.factories import make_project, make_run, make_task, make_team, make_user

R, T = RunStatus, TaskStatus
MEMBER_A = make_user(["equipe-a"])
MEMBER_B = make_user(["equipe-b"])
ADMIN = make_user([], admin=True)


@pytest.mark.parametrize(
    ("run_status", "task_status", "expected"),
    [
        (R.creating, T.running, Activity.starting),
        (R.running, T.running, Activity.working),
        (R.running, T.review, Activity.waiting_review),
        (R.failed, T.running, Activity.blocked),
        (R.lost, T.running, Activity.blocked),
        (R.timeout, T.running, Activity.blocked),
        (R.failed, T.needs_decision, None),  # already handled by the reconciler
        (R.succeeded, T.review, None),
        (R.succeeded, T.running, None),
        (R.deleted, T.review, None),
        (R.running, T.cancelled, None),
        (R.running, T.done, None),
        (R.running, T.todo, None),  # relaunched from review, old sandbox not yet deleted
        (R.running, T.needs_decision, None),
    ],
)
def test_activity(
    run_status: RunStatus, task_status: TaskStatus, expected: Activity | None
) -> None:
    assert activity_for(run_status, task_status) is expected


async def _team(session: AsyncSession, group: str) -> Team:
    return await make_team(session, slug=f"{group}-{uuid.uuid4().hex[:6]}", oidc_group=group)


async def _agent(
    session: AsyncSession,
    project: Project,
    number: int,
    task_status: TaskStatus,
    run_status: RunStatus,
) -> uuid.UUID:
    task = await make_task(session, project, number=number, status=task_status, title=f"T{number}")
    run = await make_run(
        session,
        task,
        status=run_status,
        started_at=datetime.now(UTC) - timedelta(minutes=10 - number),
    )
    return run.id


async def test_list_agents_with_activity(
    app_client: httpx.AsyncClient, db_session: AsyncSession
) -> None:
    project = await make_project(db_session, await _team(db_session, "equipe-a"))
    working = await _agent(db_session, project, 1, T.running, R.running)
    waiting = await _agent(db_session, project, 2, T.review, R.running)
    blocked = await _agent(db_session, project, 3, T.running, R.failed)
    starting = await _agent(db_session, project, 4, T.running, R.creating)
    await _agent(db_session, project, 5, T.review, R.succeeded)  # sandbox gone: not an agent
    await _agent(db_session, project, 6, T.done, R.deleted)
    doomed = await make_task(db_session, project, number=7, status=T.running)
    await make_run(db_session, doomed, status=R.running, delete_requested_at=datetime.now(UTC))

    r = await app_client.get(f"/api/agents?project_id={project.id}", headers=MEMBER_A)
    assert r.status_code == 200
    agents = {a["run_id"]: a for a in r.json()}
    assert set(agents) == {str(working), str(waiting), str(blocked), str(starting)}
    assert agents[str(working)]["activity"] == "working"
    assert agents[str(waiting)]["activity"] == "waiting_review"
    assert agents[str(blocked)]["activity"] == "blocked"
    assert agents[str(starting)]["activity"] == "starting"
    one = agents[str(working)]
    assert one["task_number"] == 1
    assert one["task_title"] == "T1"
    assert one["project_slug"] == project.slug
    assert one["role"] == "worker"
    assert one["status"] == "running"
    assert one["started_at"] is not None


async def test_relaunched_task_old_failed_run_is_not_an_agent(
    app_client: httpx.AsyncClient, db_session: AsyncSession
) -> None:
    project = await make_project(db_session, await _team(db_session, "equipe-a"))
    task = await make_task(db_session, project, number=1, status=T.running)
    await make_run(db_session, task, attempt=1, status=R.failed)
    current = await make_run(db_session, task, attempt=2, status=R.running)

    r = await app_client.get(f"/api/agents?project_id={project.id}", headers=MEMBER_A)
    assert r.status_code == 200
    assert [(a["run_id"], a["activity"]) for a in r.json()] == [(str(current.id), "working")]


async def test_filter_by_project_and_visibility(
    app_client: httpx.AsyncClient, db_session: AsyncSession
) -> None:
    team_a = await _team(db_session, "equipe-a")
    p1 = await make_project(db_session, team_a)
    p2 = await make_project(db_session, team_a)
    p_b = await make_project(db_session, await _team(db_session, "equipe-b"))
    a1 = await _agent(db_session, p1, 1, T.running, R.running)
    a2 = await _agent(db_session, p2, 1, T.running, R.running)
    b1 = await _agent(db_session, p_b, 1, T.running, R.running)

    def ids(resp: httpx.Response) -> set[str]:
        return {a["run_id"] for a in resp.json()}

    all_a = ids(await app_client.get("/api/agents", headers=MEMBER_A))
    assert {str(a1), str(a2)} <= all_a
    assert str(b1) not in all_a

    only_p1 = ids(await app_client.get(f"/api/agents?project_id={p1.id}", headers=MEMBER_A))
    assert only_p1 == {str(a1)}

    hidden = await app_client.get(f"/api/agents?project_id={p_b.id}", headers=MEMBER_A)
    assert hidden.status_code == 404

    admin_all = ids(await app_client.get("/api/agents", headers=ADMIN))
    assert {str(a1), str(a2), str(b1)} <= admin_all

    assert str(a1) not in ids(await app_client.get("/api/agents", headers=MEMBER_B))
