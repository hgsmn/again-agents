"""Project memory for humans (SPEC §5.7). Writes go through the same guards as agents (§10.5)."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query, status

from app.api.deps import SessionDep, VisibleProject
from app.api.errors import ERROR_RESPONSES, conflict, unprocessable
from app.api.memory_schemas import MemoryEntryCreate, MemoryEntryOut, MemoryEntryUpdate
from app.auth.dependencies import CurrentUserDep
from app.db.models import MemoryEntry, MemoryKind, MemoryScope, MemoryStatus
from app.domain.visibility import get_visible_memory_entry
from app.memory.admin import (
    InvalidMemoryChange,
    MemoryPatch,
    create_human_entry,
    list_entries,
    update_entry,
)
from app.memory.guards import MemoryGuardError

router = APIRouter(tags=["memory"], responses=ERROR_RESPONSES)


@router.get(
    "/projects/{project_id}/memory",
    response_model=list[MemoryEntryOut],
    operation_id="listMemoryEntries",
)
async def get_memory(
    project: VisibleProject,
    session: SessionDep,
    status_filter: Annotated[list[MemoryStatus] | None, Query(alias="status")] = None,
    kind: MemoryKind | None = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
) -> list[MemoryEntry]:
    return await list_entries(session, project, statuses=status_filter, kind=kind, q=q)


@router.post(
    "/projects/{project_id}/memory",
    response_model=MemoryEntryOut,
    status_code=status.HTTP_201_CREATED,
    operation_id="createMemoryEntry",
)
async def post_memory(
    body: MemoryEntryCreate, project: VisibleProject, user: CurrentUserDep, session: SessionDep
) -> MemoryEntry:
    try:
        entry = await create_human_entry(
            session,
            project,
            sub=user.sub,
            kind=body.kind,
            title=body.title,
            content=body.content,
            tags=body.tags,
        )
    except MemoryGuardError as exc:
        raise unprocessable(str(exc), exc.code) from None
    await session.commit()
    return entry


@router.patch("/memory/{entry_id}", response_model=MemoryEntryOut, operation_id="updateMemoryEntry")
async def patch_memory(
    entry_id: uuid.UUID, body: MemoryEntryUpdate, user: CurrentUserDep, session: SessionDep
) -> MemoryEntry:
    entry = await get_visible_memory_entry(session, user, entry_id)
    patch = MemoryPatch(
        title=body.title,
        content=body.content,
        tags=body.tags,
        kind=body.kind,
        status=MemoryStatus(body.status) if body.status else None,
        scope=MemoryScope(body.scope) if body.scope else None,
    )
    try:
        await update_entry(session, entry, patch, sub=user.sub)
    except MemoryGuardError as exc:
        raise unprocessable(str(exc), exc.code) from None
    except InvalidMemoryChange as exc:
        raise conflict(str(exc), InvalidMemoryChange.code) from None
    await session.commit()
    return entry
