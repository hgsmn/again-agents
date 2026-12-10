import asyncio
import uuid

import pytest
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.db.models import (
    AgentProfile,
    CreatorKind,
    Project,
    Repository,
    Task,
    TaskEvent,
    TaskEventKind,
    Team,
)
from app.domain.naming import branch_name, is_dns_label, sandbox_name, short_id
from app.domain.profiles import ProfileNotFound, resolve_profile
from app.domain.task_creation import RepositoryNotInProject, create_task
from tests.factories import make_project, make_repository

TASK_ID = uuid.UUID("0123abcd-4567-89ef-0123-456789abcdef")


def test_short_id_and_branch_name() -> None:
    assert short_id(TASK_ID) == "0123abcd"
    assert branch_name(TASK_ID) == "agent/task-0123abcd"


def test_sandbox_name() -> None:
    assert sandbox_name(TASK_ID, 1) == "t-0123abcd-1"
    name = sandbox_name(TASK_ID, 10**30)
    assert len(name) <= 50 and is_dns_label(name)
    for _ in range(50):
        name = sandbox_name(uuid.uuid4(), 3)
        assert is_dns_label(name) and len(name) <= 50


def test_sandbox_name_rejects_invalid() -> None:
    with pytest.raises(ValueError):
        sandbox_name(TASK_ID, 0)
    with pytest.raises(ValueError):
        sandbox_name(TASK_ID, 10**60)  # longer than 50 characters


def test_dns_label() -> None:
    assert is_dns_label("t-abc-1")
    assert not is_dns_label("T-abc")
    assert not is_dns_label("-abc")
    assert not is_dns_label("abc-")
    assert not is_dns_label("a_b")


async def test_resolve_global_profile(db_session: AsyncSession) -> None:
    project = await make_project(db_session)
    profile = await resolve_profile(db_session, project.id, "worker")
    assert profile.project_id is None
    assert profile.image == "agents-platform/agent:dev"


async def test_project_profile_overrides_global(db_session: AsyncSession) -> None:
    project = await make_project(db_session)
    other = await make_project(db_session)
    own = AgentProfile(
        project_id=project.id,
        role="worker",
        name="Custom",
        image="custom:1",
        command=["/run"],
        policy_template="worker.yaml.j2",
        model="big",
    )
    db_session.add(own)
    await db_session.flush()
    assert (await resolve_profile(db_session, project.id, "worker")).id == own.id
    assert (await resolve_profile(db_session, other.id, "worker")).project_id is None


async def test_unknown_role_raises(db_session: AsyncSession) -> None:
    project = await make_project(db_session)
    with pytest.raises(ProfileNotFound):
        await resolve_profile(db_session, project.id, "reviewer")


async def test_create_task_sets_number_branch_and_event(db_session: AsyncSession) -> None:
    project = await make_project(db_session)
    repo = await make_repository(db_session, project)
    first = await create_task(
        db_session,
        project=project,
        repository=repo,
        title="First",
        created_by_sub="u1",
        created_by_kind=CreatorKind.human,
        actor="u1",
    )
    second = await create_task(
        db_session,
        project=project,
        repository=repo,
        title="Second",
        created_by_sub="u1",
        created_by_kind=CreatorKind.human,
        actor="u1",
    )
    assert (first.number, second.number) == (1, 2)
    assert second.position > first.position
    assert first.branch_name == branch_name(first.id)
    events = (
        await db_session.scalars(select(TaskEvent).where(TaskEvent.task_id == first.id))
    ).all()
    assert [e.kind for e in events] == [TaskEventKind.created]


async def test_numbering_is_per_project(db_session: AsyncSession) -> None:
    for _ in range(2):
        project = await make_project(db_session)
        repo = await make_repository(db_session, project)
        task = await create_task(
            db_session,
            project=project,
            repository=repo,
            title="T",
            created_by_sub="u",
            created_by_kind=CreatorKind.human,
            actor="u",
        )
        assert task.number == 1


async def test_repository_must_belong_to_project(db_session: AsyncSession) -> None:
    project = await make_project(db_session)
    other = await make_project(db_session)
    repo = await make_repository(db_session, other)
    with pytest.raises(RepositoryNotInProject):
        await create_task(
            db_session,
            project=project,
            repository=repo,
            title="T",
            created_by_sub="u",
            created_by_kind=CreatorKind.human,
            actor="u",
        )


async def test_concurrent_creation_numbers_without_gap_or_duplicate(engine: AsyncEngine) -> None:
    """20 tasks created concurrently in separate transactions get numbers 1..20."""
    prefix = f"conc-{uuid.uuid4().hex[:6]}"
    async with AsyncSession(engine, expire_on_commit=False) as setup:
        team = Team(slug=prefix, name=prefix, oidc_group=prefix, openshell_workspace=prefix)
        setup.add(team)
        await setup.flush()
        project = Project(team_id=team.id, slug=prefix, name=prefix)
        setup.add(project)
        await setup.flush()
        repo = Repository(project_id=project.id, full_name=f"org/{prefix}", github_repo_id=1)
        setup.add(repo)
        await setup.commit()

    async def create_one(i: int) -> int:
        async with AsyncSession(engine, expire_on_commit=False) as session:
            task = await create_task(
                session,
                project=project,
                repository=repo,
                title=f"Task {i}",
                created_by_sub="u",
                created_by_kind=CreatorKind.human,
                actor="u",
            )
            await session.commit()
            return task.number

    try:
        # return_exceptions: every creation has finished before cleanup starts,
        # so a failure is reported as is instead of being masked by the cleanup.
        results = await asyncio.gather(*(create_one(i) for i in range(20)), return_exceptions=True)
        errors = [r for r in results if isinstance(r, BaseException)]
        assert errors == []
        assert sorted(r for r in results if isinstance(r, int)) == list(range(1, 21))
    finally:
        async with AsyncSession(engine) as cleanup:
            task_ids = select(Task.id).where(Task.project_id == project.id)
            await cleanup.execute(delete(TaskEvent).where(TaskEvent.task_id.in_(task_ids)))
            await cleanup.execute(delete(Task).where(Task.project_id == project.id))
            await cleanup.execute(delete(Repository).where(Repository.id == repo.id))
            await cleanup.execute(delete(Project).where(Project.id == project.id))
            await cleanup.execute(delete(Team).where(Team.id == team.id))
            await cleanup.commit()
