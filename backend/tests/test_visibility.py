import uuid

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.models import CurrentUser, normalize_groups
from app.db.models import Team
from app.domain.visibility import (
    NotFound,
    can_see_team,
    get_visible_project,
    get_visible_run,
    get_visible_task,
    get_visible_team,
    is_team_member,
    visible_projects,
    visible_tasks,
)
from tests.factories import make_project, make_run, make_task, make_team


def user(*groups: str, admin: bool = False) -> CurrentUser:
    return CurrentUser(sub="u", name="u", groups=normalize_groups(groups), is_platform_admin=admin)


MEMBER = user("equipe-a")
MEMBER_SLASH = user("/equipe-a")
OUTSIDER = user("equipe-b")
ADMIN = user(admin=True)
NOBODY = user()

# (user, sees team A)
MATRIX = [
    pytest.param(MEMBER, True, id="member"),
    pytest.param(MEMBER_SLASH, True, id="member-with-slash"),
    pytest.param(OUTSIDER, False, id="non-member"),
    pytest.param(NOBODY, False, id="no-group"),
    pytest.param(ADMIN, True, id="platform-admin"),
]


async def _team_a(session: AsyncSession, oidc_group: str = "equipe-a") -> Team:
    return await make_team(session, slug=f"a-{uuid.uuid4().hex[:6]}", oidc_group=oidc_group)


@pytest.mark.parametrize(("u", "sees"), MATRIX)
@pytest.mark.parametrize("stored_group", ["equipe-a", "/equipe-a"])
async def test_team_matrix(
    db_session: AsyncSession, u: CurrentUser, sees: bool, stored_group: str
) -> None:
    team = await _team_a(db_session, stored_group)
    assert can_see_team(u, team) is sees
    if sees:
        assert (await get_visible_team(db_session, u, team.id)).id == team.id
    else:
        with pytest.raises(NotFound):
            await get_visible_team(db_session, u, team.id)


@pytest.mark.parametrize(("u", "sees"), MATRIX)
async def test_project_task_run_matrix(
    db_session: AsyncSession, u: CurrentUser, sees: bool
) -> None:
    team = await _team_a(db_session, "/equipe-a")
    project = await make_project(db_session, team)
    task = await make_task(db_session, project)
    run = await make_run(db_session, task)

    if sees:
        assert (await get_visible_project(db_session, u, project.id)).id == project.id
        assert (await get_visible_task(db_session, u, task.id)).id == task.id
        assert (await get_visible_run(db_session, u, run.id)).id == run.id
    else:
        with pytest.raises(NotFound):
            await get_visible_project(db_session, u, project.id)
        with pytest.raises(NotFound):
            await get_visible_task(db_session, u, task.id)
        with pytest.raises(NotFound):
            await get_visible_run(db_session, u, run.id)

    projects = (await db_session.scalars(visible_projects(u))).all()
    tasks = (await db_session.scalars(visible_tasks(u))).all()
    assert (project in projects) is sees
    assert (task in tasks) is sees


async def test_lists_only_contain_visible_teams(db_session: AsyncSession) -> None:
    team_a = await _team_a(db_session)
    team_b = await make_team(db_session, slug=f"b-{uuid.uuid4().hex[:6]}", oidc_group="equipe-b")
    project_a = await make_project(db_session, team_a)
    project_b = await make_project(db_session, team_b)
    seen = {p.id for p in (await db_session.scalars(visible_projects(MEMBER))).all()}
    assert project_a.id in seen
    assert project_b.id not in seen
    seen_admin = {p.id for p in (await db_session.scalars(visible_projects(ADMIN))).all()}
    assert {project_a.id, project_b.id} <= seen_admin


async def test_task_scoped_to_project(db_session: AsyncSession) -> None:
    team = await _team_a(db_session)
    project = await make_project(db_session, team)
    other_project = await make_project(db_session, team)
    task = await make_task(db_session, project)
    with pytest.raises(NotFound):
        await get_visible_task(db_session, MEMBER, task.id, project_id=other_project.id)
    found = await get_visible_task(db_session, MEMBER, task.id, project_id=project.id)
    assert found.id == task.id


async def test_unknown_ids_are_not_found(db_session: AsyncSession) -> None:
    for getter in (get_visible_team, get_visible_project, get_visible_task, get_visible_run):
        with pytest.raises(NotFound):
            await getter(db_session, ADMIN, uuid.uuid4())


async def test_admin_is_not_member(db_session: AsyncSession) -> None:
    team = await _team_a(db_session)
    assert not is_team_member(ADMIN, team)
    assert is_team_member(MEMBER, team)
