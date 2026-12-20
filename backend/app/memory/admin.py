"""Human operations on the memory (SPEC §5.7): list, create, review, promote."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import case, func, select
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
from app.memory.guards import check_entry
from app.memory.store import MemoryScopeRef, NewMemoryEntry, PgMemoryStore

logger = logging.getLogger(__name__)

LIST_LIMIT = 200
DEFAULT_STATUSES = (MemoryStatus.proposed, MemoryStatus.approved)


class InvalidMemoryChange(Exception):
    """A status or scope change that the rules forbid (reported as 409)."""

    code = "invalid_memory_change"


@dataclass
class MemoryPatch:
    title: str | None = None
    content: str | None = None
    tags: list[str] | None = None
    kind: MemoryKind | None = None
    status: MemoryStatus | None = None
    scope: MemoryScope | None = None


def ref_of(project: Project) -> MemoryScopeRef:
    return MemoryScopeRef(team_id=project.team_id, project_id=project.id)


async def list_entries(
    session: AsyncSession,
    project: Project,
    *,
    statuses: Sequence[MemoryStatus] | None = None,
    kind: MemoryKind | None = None,
    q: str | None = None,
) -> list[MemoryEntry]:
    """Entries of the project and of its team; proposed first, then the most recent."""
    ref = ref_of(project)
    statuses = list(statuses or DEFAULT_STATUSES)
    conditions = [
        PgMemoryStore.visible(ref),
        PgMemoryStore.not_expired(),
        MemoryEntry.status.in_(statuses),
    ]
    if kind is not None:
        conditions.append(MemoryEntry.kind == kind)
    if q and q.strip():
        conditions.append(
            MemoryEntry.search.op("@@")(func.websearch_to_tsquery("simple", q.strip()))
        )
    order = case(
        (MemoryEntry.status == MemoryStatus.proposed, 0),
        (MemoryEntry.status == MemoryStatus.approved, 1),
        else_=2,
    )
    query = (
        select(MemoryEntry)
        .where(*conditions)
        .order_by(order, MemoryEntry.created_at.desc())
        .limit(LIST_LIMIT)
    )
    return list((await session.scalars(query)).all())


async def create_human_entry(
    session: AsyncSession,
    project: Project,
    *,
    sub: str,
    kind: MemoryKind,
    title: str,
    content: str,
    tags: list[str],
) -> MemoryEntry:
    """A human's entry is approved directly (raises `MemoryGuardError`)."""
    return await PgMemoryStore(session).create(
        ref_of(project),
        NewMemoryEntry(
            kind=kind,
            title=title,
            content=content,
            tags=tags,
            status=MemoryStatus.approved,
            source_kind=MemorySourceKind.human,
            created_by=sub,
            approved_by=sub,
        ),
    )


async def update_entry(
    session: AsyncSession, entry: MemoryEntry, patch: MemoryPatch, *, sub: str
) -> MemoryEntry:
    """Edit, approve, archive or promote an entry. Provenance is never changed.

    Raises `MemoryGuardError` (content refused) or `InvalidMemoryChange`.
    """
    original_status = entry.status
    title = patch.title if patch.title is not None else entry.title
    content = patch.content if patch.content is not None else entry.content
    tags = patch.tags if patch.tags is not None else list(entry.tags)
    if patch.title is not None or patch.content is not None or patch.tags is not None:
        tags = check_entry(title, content, tags)
        entry.title, entry.content, entry.tags = title.strip(), content, tags
    if patch.kind is not None:
        entry.kind = patch.kind

    if patch.status is not None and patch.status is not entry.status:
        if patch.status is MemoryStatus.proposed:
            raise InvalidMemoryChange("an entry cannot go back to proposed")
        entry.status = patch.status
        if patch.status is MemoryStatus.approved:
            entry.approved_by = sub
            entry.approved_at = utcnow()

    if patch.scope is not None and patch.scope is not entry.scope:
        if patch.scope is MemoryScope.project:
            raise InvalidMemoryChange("a team entry cannot be moved back to a project")
        if (
            original_status is not MemoryStatus.approved
            or entry.status is not MemoryStatus.approved
        ):
            raise InvalidMemoryChange("only an approved entry can be promoted to the team")
        entry.scope = MemoryScope.team
        entry.project_id = None

    await session.flush()
    logger.info(
        "memory entry updated",
        extra={
            "memory_entry_id": str(entry.id),
            "by": sub,
            "status": entry.status.value,
            "previous_status": original_status.value,
            "kind": entry.kind.value,
            "scope": entry.scope.value,
        },
    )
    return entry
