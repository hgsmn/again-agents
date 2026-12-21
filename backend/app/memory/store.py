"""Memory store (SPEC §2.10, §10): port and PostgreSQL implementation.

Visibility for a project: its own entries (scope `project`) and the team-scope entries of its team.
Expired entries (`expires_at` passed) are never returned by searches nor reads.
"""

from __future__ import annotations

import logging
import re
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal, Protocol

from sqlalchemy import ColumnElement, and_, case, func, literal, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import utcnow
from app.db.models import (
    MemoryEntry,
    MemoryKind,
    MemoryScope,
    MemorySourceKind,
    MemoryStatus,
)
from app.memory.guards import check_entry

logger = logging.getLogger(__name__)

SEARCH_LIMIT_MAX = 20
_WORD = re.compile(r"[^\W_]+", re.UNICODE)
ANY_TERMS_MAX = 30


@dataclass(frozen=True)
class MemoryScopeRef:
    """Whose memory: a project and its team."""

    team_id: uuid.UUID
    project_id: uuid.UUID


@dataclass
class NewMemoryEntry:
    kind: MemoryKind
    title: str
    content: str
    source_kind: MemorySourceKind
    created_by: str
    status: MemoryStatus = MemoryStatus.proposed
    tags: list[str] = field(default_factory=list)
    source_task_id: uuid.UUID | None = None
    source_run_id: uuid.UUID | None = None
    expires_at: datetime | None = None
    approved_by: str | None = None


@dataclass(frozen=True)
class SearchHit:
    entry: MemoryEntry
    rank: float


class MemoryStore(Protocol):
    async def create(self, ref: MemoryScopeRef, new: NewMemoryEntry) -> MemoryEntry: ...

    async def get(
        self,
        ref: MemoryScopeRef,
        entry_id: uuid.UUID,
        statuses: Sequence[MemoryStatus] | None = None,
    ) -> MemoryEntry | None: ...

    async def search(
        self,
        ref: MemoryScopeRef,
        query: str | None,
        *,
        statuses: Sequence[MemoryStatus],
        kinds: Sequence[MemoryKind] | None = None,
        limit: int = 8,
        match: Literal["all", "any"] = "all",
    ) -> list[SearchHit]: ...

    async def recent(
        self, ref: MemoryScopeRef, *, statuses: Sequence[MemoryStatus], limit: int = 20
    ) -> list[MemoryEntry]: ...

    async def count_agent_writes(self, run_id: uuid.UUID) -> int: ...


def any_terms_query(text: str) -> str | None:
    """A `to_tsquery` string matching any word of `text` (only letters/digits are kept)."""
    words = list(dict.fromkeys(w.lower() for w in _WORD.findall(text)))[:ANY_TERMS_MAX]
    return " | ".join(words) if words else None


class PgMemoryStore:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    # --- filters ------------------------------------------------------------------------------

    @staticmethod
    def visible(ref: MemoryScopeRef) -> ColumnElement[bool]:
        return or_(
            MemoryEntry.project_id == ref.project_id,
            and_(
                MemoryEntry.scope == MemoryScope.team,
                MemoryEntry.team_id == ref.team_id,
                MemoryEntry.project_id.is_(None),
            ),
        )

    @staticmethod
    def not_expired() -> ColumnElement[bool]:
        return or_(MemoryEntry.expires_at.is_(None), MemoryEntry.expires_at > utcnow())

    # --- writes -------------------------------------------------------------------------------

    async def create(self, ref: MemoryScopeRef, new: NewMemoryEntry) -> MemoryEntry:
        """Create a project-scope entry after the guards (raises `MemoryGuardError`)."""
        if new.source_kind is MemorySourceKind.agent and (
            new.status is not MemoryStatus.proposed or new.source_run_id is None
        ):
            # Agents only propose (D16), and their writes are counted per run (rate limit).
            raise ValueError("agent entries must be proposed and carry their run id")
        tags = check_entry(new.title, new.content, new.tags)
        entry = MemoryEntry(
            team_id=ref.team_id,
            project_id=ref.project_id,
            scope=MemoryScope.project,
            kind=new.kind,
            title=new.title.strip(),
            content=new.content,
            tags=tags,
            status=new.status,
            source_kind=new.source_kind,
            source_task_id=new.source_task_id,
            source_run_id=new.source_run_id,
            created_by=new.created_by,
            expires_at=new.expires_at,
        )
        if new.status is MemoryStatus.approved:
            entry.approved_by = new.approved_by or new.created_by
            entry.approved_at = utcnow()
        self.session.add(entry)
        await self.session.flush()
        logger.info(
            "memory entry created",
            extra={
                "memory_entry_id": str(entry.id),
                "project_id": str(ref.project_id),
                "task_id": str(new.source_task_id) if new.source_task_id else None,
                "kind": entry.kind.value,
                "status": entry.status.value,
                "source_kind": entry.source_kind.value,
            },
        )
        return entry

    # --- reads --------------------------------------------------------------------------------

    async def get(
        self,
        ref: MemoryScopeRef,
        entry_id: uuid.UUID,
        statuses: Sequence[MemoryStatus] | None = None,
    ) -> MemoryEntry | None:
        query = select(MemoryEntry).where(
            MemoryEntry.id == entry_id, self.visible(ref), self.not_expired()
        )
        if statuses is not None:
            query = query.where(MemoryEntry.status.in_(list(statuses)))
        return await self.session.scalar(query)

    async def search(
        self,
        ref: MemoryScopeRef,
        query: str | None,
        *,
        statuses: Sequence[MemoryStatus],
        kinds: Sequence[MemoryKind] | None = None,
        limit: int = 8,
        match: Literal["all", "any"] = "all",
    ) -> list[SearchHit]:
        limit = max(1, min(limit, SEARCH_LIMIT_MAX))
        status_order = case(
            (MemoryEntry.status == MemoryStatus.approved, 0),
            (MemoryEntry.status == MemoryStatus.proposed, 1),
            else_=2,
        )
        conditions = [
            self.visible(ref),
            self.not_expired(),
            MemoryEntry.status.in_(list(statuses)),
        ]
        if kinds:
            conditions.append(MemoryEntry.kind.in_(list(kinds)))

        text = (query or "").replace("\x00", " ").strip()  # PostgreSQL refuses NUL
        tsquery = None
        if text and match == "all":
            tsquery = func.websearch_to_tsquery("simple", text)
        elif text:
            terms = any_terms_query(text)
            if terms is None:
                return []
            tsquery = func.to_tsquery("simple", terms)

        if tsquery is None:
            rank: ColumnElement[float] = literal(0.0)
        else:
            rank = func.ts_rank(MemoryEntry.search, tsquery)
            conditions.append(MemoryEntry.search.op("@@")(tsquery))
        statement = (
            select(MemoryEntry, rank.label("rank"))
            .where(*conditions)
            .order_by(rank.desc(), status_order, MemoryEntry.created_at.desc())
            .limit(limit)
        )
        rows = (await self.session.execute(statement)).all()
        return [SearchHit(entry=row[0], rank=float(row[1])) for row in rows]

    async def recent(
        self, ref: MemoryScopeRef, *, statuses: Sequence[MemoryStatus], limit: int = 20
    ) -> list[MemoryEntry]:
        """Most recent entries of the project itself (not the team), e.g. for `memory_overview`."""
        statement = (
            select(MemoryEntry)
            .where(
                MemoryEntry.project_id == ref.project_id,
                MemoryEntry.status.in_(list(statuses)),
                self.not_expired(),
            )
            .order_by(MemoryEntry.created_at.desc())
            .limit(limit)
        )
        return list((await self.session.scalars(statement)).all())

    async def count_agent_writes(self, run_id: uuid.UUID) -> int:
        count = await self.session.scalar(
            select(func.count())
            .select_from(MemoryEntry)
            .where(
                MemoryEntry.source_run_id == run_id,
                MemoryEntry.source_kind == MemorySourceKind.agent,
            )
        )
        return int(count or 0)
