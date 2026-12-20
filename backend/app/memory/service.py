"""Memory operations exposed to agents (SPEC §10.2), independent of the MCP transport.

Every operation is scoped by the project resolved from the bearer token. Errors are raised as
`MemoryToolError(code, message)`; the MCP layer turns them into tool errors.
"""

from __future__ import annotations

import hashlib
import logging
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    ACTIVE_RUN_STATUSES,
    MemoryEntry,
    MemoryKind,
    MemorySourceKind,
    MemoryStatus,
    MemoryToken,
    Project,
    Run,
    Task,
)
from app.memory.guards import MemoryGuardError, check_rate
from app.memory.store import MemoryScopeRef, NewMemoryEntry, PgMemoryStore

logger = logging.getLogger(__name__)

EXCERPT = 300
SEARCH_DEFAULT = 8
SEARCH_MAX = 20
OVERVIEW_SIZE = 20
AGENT_KINDS = frozenset({MemoryKind.convention, MemoryKind.pitfall, MemoryKind.note})
LIVE = (MemoryStatus.approved, MemoryStatus.proposed)


class MemoryToolError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code


async def resolve_token(session: AsyncSession, token: str) -> MemoryScopeRef | None:
    """Project of a memory token, by its SHA-256 (the token itself is never stored)."""
    if not token:
        return None
    digest = hashlib.sha256(token.encode()).hexdigest()
    row = (
        await session.execute(
            select(Project.id, Project.team_id)
            .join(MemoryToken, MemoryToken.project_id == Project.id)
            .where(MemoryToken.token_sha256 == digest)
        )
    ).first()
    return MemoryScopeRef(team_id=row.team_id, project_id=row.id) if row else None


def _summary(entry: MemoryEntry) -> dict[str, Any]:
    item: dict[str, Any] = {
        "id": str(entry.id),
        "title": entry.title,
        "excerpt": entry.content[:EXCERPT],
        "kind": entry.kind.value,
        "status": entry.status.value,
        "scope": entry.scope.value,
        "created_at": entry.created_at.isoformat(),
    }
    if entry.status is MemoryStatus.proposed:
        item["unverified"] = True
    return item


def _full(entry: MemoryEntry) -> dict[str, Any]:
    item = _summary(entry)
    del item["excerpt"]
    item.update(
        {
            "content": entry.content,
            "tags": list(entry.tags),
            "source_kind": entry.source_kind.value,
            "source_task_id": str(entry.source_task_id) if entry.source_task_id else None,
            "expires_at": entry.expires_at.isoformat() if entry.expires_at else None,
        }
    )
    return item


def _uuid(value: str, field: str) -> uuid.UUID:
    try:
        return uuid.UUID(str(value))
    except ValueError:
        raise MemoryToolError("validation_error", f"{field} must be a UUID") from None


class MemoryService:
    def __init__(self, session: AsyncSession, ref: MemoryScopeRef, *, rate_limit: int) -> None:
        self.session = session
        self.ref = ref
        self.store = PgMemoryStore(session)
        self.rate_limit = rate_limit

    async def search(
        self, query: str, kind: str | None = None, limit: int | None = None
    ) -> list[dict[str, Any]]:
        kinds = [self._kind(kind)] if kind else None
        size = SEARCH_DEFAULT if limit is None else max(1, min(int(limit), SEARCH_MAX))
        hits = await self.store.search(self.ref, query, statuses=LIVE, kinds=kinds, limit=size)
        return [_summary(hit.entry) for hit in hits]

    async def read(self, entry_id: str) -> dict[str, Any]:
        entry = await self.store.get(self.ref, _uuid(entry_id, "id"), statuses=LIVE)
        if entry is None:
            raise MemoryToolError("not_found", "no such memory entry")
        return _full(entry)

    async def overview(self) -> list[dict[str, str]]:
        entries = await self.store.recent(
            self.ref, statuses=[MemoryStatus.approved], limit=OVERVIEW_SIZE
        )
        return [{"id": str(e.id), "title": e.title, "kind": e.kind.value} for e in entries]

    async def write(
        self, *, title: str, content: str, kind: str, task_id: str, tags: list[str] | None = None
    ) -> dict[str, str]:
        memory_kind = self._kind(kind)
        if memory_kind not in AGENT_KINDS:
            raise MemoryToolError(
                "validation_error", "kind must be one of convention, pitfall, note"
            )
        task_uuid = _uuid(task_id, "task_id")
        task = await self.session.scalar(
            select(Task).where(Task.id == task_uuid, Task.project_id == self.ref.project_id)
        )
        # Locking the active run serializes the writes of one run: the rate limit holds.
        run = (
            await self.session.scalar(
                select(Run)
                .where(Run.task_id == task_uuid, Run.status.in_(ACTIVE_RUN_STATUSES))
                .with_for_update()
            )
            if task is not None
            else None
        )
        if task is None or run is None:
            # Same answer for "other project" and "no active run": nothing to learn by probing.
            raise MemoryToolError("invalid_task", "task_id is not an active task of this project")
        try:
            check_rate(await self.store.count_agent_writes(run.id), self.rate_limit)
            entry = await self.store.create(
                self.ref,
                NewMemoryEntry(
                    kind=memory_kind,
                    title=title,
                    content=content,
                    tags=list(tags or []),
                    status=MemoryStatus.proposed,
                    source_kind=MemorySourceKind.agent,
                    created_by=f"agent:{task.id}",
                    source_task_id=task.id,
                    source_run_id=run.id,
                ),
            )
        except MemoryGuardError as exc:
            logger.info(
                "memory write refused",
                extra={
                    "project_id": str(self.ref.project_id),
                    "task_id": str(task.id),
                    "code": exc.code,
                },
            )
            raise MemoryToolError(exc.code, str(exc)) from None
        return {"id": str(entry.id), "status": entry.status.value}

    @staticmethod
    def _kind(kind: str) -> MemoryKind:
        try:
            return MemoryKind(kind)
        except ValueError:
            # The value is not echoed: tool errors are logged by the MCP SDK.
            raise MemoryToolError("validation_error", "unknown kind") from None
