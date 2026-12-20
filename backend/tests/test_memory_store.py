"""PostgreSQL memory store (SPEC §2.10, §10.2): search, visibility, expiry, rate counting."""

from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import utcnow
from app.db.models import (
    MemoryEntry,
    MemoryKind,
    MemoryScope,
    MemorySourceKind,
    MemoryStatus,
    Project,
)
from app.memory.guards import MemoryGuardError
from app.memory.store import MemoryScopeRef, NewMemoryEntry, PgMemoryStore, any_terms_query
from tests import factories

LIVE = [MemoryStatus.approved, MemoryStatus.proposed]


def ref_of(project: Project) -> MemoryScopeRef:
    return MemoryScopeRef(team_id=project.team_id, project_id=project.id)


async def add(
    store: PgMemoryStore,
    project: Project,
    title: str,
    content: str = "",
    *,
    status: MemoryStatus = MemoryStatus.approved,
    kind: MemoryKind = MemoryKind.convention,
    **kw: object,
) -> MemoryEntry:
    return await store.create(
        ref_of(project),
        NewMemoryEntry(
            kind=kind,
            title=title,
            content=content,
            status=status,
            source_kind=MemorySourceKind.human,
            created_by="user-1",
            **kw,  # type: ignore[arg-type]
        ),
    )


async def team_entry(session: AsyncSession, project: Project, title: str) -> MemoryEntry:
    entry = MemoryEntry(
        team_id=project.team_id,
        project_id=None,
        scope=MemoryScope.team,
        kind=MemoryKind.convention,
        title=title,
        content="",
        status=MemoryStatus.approved,
        source_kind=MemorySourceKind.human,
        created_by="user-1",
    )
    session.add(entry)
    await session.flush()
    return entry


@pytest.fixture
async def project(db_session: AsyncSession) -> Project:
    return await factories.make_project(db_session)


@pytest.fixture
def store(db_session: AsyncSession) -> PgMemoryStore:
    return PgMemoryStore(db_session)


async def test_create_sets_provenance_and_approval(store: PgMemoryStore, project: Project) -> None:
    entry = await add(store, project, "Run tests with make it", tags=["tests", "make"])
    assert entry.scope is MemoryScope.project
    assert entry.team_id == project.team_id
    assert entry.approved_by == "user-1"
    assert entry.approved_at is not None
    assert entry.tags == ["tests", "make"]
    proposed = await add(store, project, "Maybe", status=MemoryStatus.proposed)
    assert proposed.approved_at is None


async def test_create_applies_guards(store: PgMemoryStore, project: Project) -> None:
    with pytest.raises(MemoryGuardError) as exc:
        await add(store, project, "creds", "token=" + "ab12" * 12)
    assert exc.value.code == "secret_detected"


async def test_search_relevance(store: PgMemoryStore, project: Project) -> None:
    await add(store, project, "Database migrations", "Run alembic upgrade head after pulling")
    best = await add(
        store, project, "Alembic tips", "alembic revision --autogenerate; alembic upgrade head"
    )
    await add(store, project, "Frontend lint", "npm run lint")
    hits = await store.search(ref_of(project), "alembic", statuses=LIVE)
    assert [h.entry.title for h in hits][:2] == ["Alembic tips", "Database migrations"]
    assert hits[0].entry.id == best.id
    assert hits[0].rank > 0
    assert len(hits) == 2


async def test_approved_before_proposed_at_equal_rank(
    store: PgMemoryStore, project: Project
) -> None:
    proposed = await add(store, project, "flaky test", status=MemoryStatus.proposed)
    approved = await add(store, project, "flaky test")
    hits = await store.search(ref_of(project), "flaky", statuses=LIVE)
    assert [h.entry.id for h in hits] == [approved.id, proposed.id]


async def test_archived_and_expired_are_excluded(
    store: PgMemoryStore, project: Project, db_session: AsyncSession
) -> None:
    await add(store, project, "old docker hint", status=MemoryStatus.archived)
    await add(store, project, "expired docker hint", expires_at=utcnow() - timedelta(days=1))
    live = await add(store, project, "docker hint", expires_at=utcnow() + timedelta(days=1))
    hits = await store.search(ref_of(project), "docker", statuses=LIVE)
    assert [h.entry.id for h in hits] == [live.id]
    expired = await add(store, project, "gone", expires_at=utcnow() - timedelta(seconds=1))
    assert await store.get(ref_of(project), expired.id) is None


async def test_team_entries_visible_other_team_invisible(
    store: PgMemoryStore, project: Project, db_session: AsyncSession
) -> None:
    sibling = await _sibling(db_session, project)
    team_wide = await team_entry(db_session, project, "kubernetes namespace convention")
    sibling_entry = await add(store, sibling, "kubernetes sibling secret sauce")
    other = await factories.make_project(db_session)  # another team
    other_entry = await add(store, other, "kubernetes other team")

    hits = await store.search(ref_of(project), "kubernetes", statuses=LIVE)
    assert [h.entry.id for h in hits] == [team_wide.id]
    assert await store.get(ref_of(project), team_wide.id) is not None
    assert await store.get(ref_of(project), sibling_entry.id) is None
    assert await store.get(ref_of(project), other_entry.id) is None
    other_hits = await store.search(ref_of(other), "kubernetes", statuses=LIVE)
    assert [h.entry.id for h in other_hits] == [other_entry.id]


async def _sibling(session: AsyncSession, project: Project) -> Project:
    from app.db.models import Team

    team = await session.get_one(Team, project.team_id)
    return await factories.make_project(session, team)


async def test_filters_and_limits(store: PgMemoryStore, project: Project) -> None:
    for i in range(25):
        await add(store, project, f"note {i}", kind=MemoryKind.note)
    await add(store, project, "a pitfall note", kind=MemoryKind.pitfall)
    hits = await store.search(ref_of(project), "note", statuses=LIVE, limit=100)
    assert len(hits) == 20
    pitfalls = await store.search(
        ref_of(project), "note", statuses=LIVE, kinds=[MemoryKind.pitfall]
    )
    assert [h.entry.title for h in pitfalls] == ["a pitfall note"]
    everything = await store.search(ref_of(project), None, statuses=LIVE, limit=5)
    assert len(everything) == 5
    assert everything[0].entry.title == "a pitfall note"  # most recent first without a query


async def test_any_terms_match_for_long_texts(store: PgMemoryStore, project: Project) -> None:
    await add(store, project, "Pagination", "Use cursor pagination in the API")
    text = "Add pagination to the projects endpoint, with tests (and 'quotes' & | ! :*)"
    assert await store.search(ref_of(project), text, statuses=LIVE) == []
    hits = await store.search(ref_of(project), text, statuses=LIVE, match="any")
    assert [h.entry.title for h in hits] == ["Pagination"]
    assert any_terms_query("!!! ***") is None
    assert any_terms_query("Élan d'été") == "élan | d | été"


async def test_websearch_syntax_is_safe(store: PgMemoryStore, project: Project) -> None:
    await add(store, project, "pytest fixtures")
    for query in ['"unclosed', "a & | ! b", "-pytest", "'; DROP TABLE memory_entries; --"]:
        await store.search(ref_of(project), query, statuses=LIVE)
    hits = await store.search(ref_of(project), "pytest -fixtures", statuses=LIVE)
    assert hits == []


async def test_recent_is_project_only(
    store: PgMemoryStore, project: Project, db_session: AsyncSession
) -> None:
    await team_entry(db_session, project, "team wide")
    first = await add(store, project, "first")
    await add(store, project, "draft", status=MemoryStatus.proposed)
    entries = await store.recent(ref_of(project), statuses=[MemoryStatus.approved])
    assert [e.id for e in entries] == [first.id]


async def test_agent_entries_are_proposed_with_a_run(
    store: PgMemoryStore, project: Project
) -> None:
    for kw in ({"status": MemoryStatus.approved, "source_run_id": None}, {}):
        with pytest.raises(ValueError, match="agent entries"):
            await store.create(
                ref_of(project),
                NewMemoryEntry(
                    kind=MemoryKind.note,
                    title="t",
                    content="",
                    source_kind=MemorySourceKind.agent,
                    created_by="agent:x",
                    **kw,  # type: ignore[arg-type]
                ),
            )


async def test_count_agent_writes(
    store: PgMemoryStore, project: Project, db_session: AsyncSession
) -> None:
    repo = await factories.make_repository(db_session, project)
    task = await factories.make_task(db_session, project, repo)
    run = await factories.make_run(db_session, task)
    for i in range(3):
        await store.create(
            ref_of(project),
            NewMemoryEntry(
                kind=MemoryKind.note,
                title=f"agent note {i}",
                content="",
                source_kind=MemorySourceKind.agent,
                created_by=f"agent:{task.id}",
                source_task_id=task.id,
                source_run_id=run.id,
            ),
        )
    assert await store.count_agent_writes(run.id) == 3
