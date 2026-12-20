"""Memory API models (SPEC §5.7)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.db.models import MemoryKind, MemoryScope, MemorySourceKind, MemoryStatus


class MemoryEntryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    team_id: uuid.UUID
    project_id: uuid.UUID | None
    scope: MemoryScope
    kind: MemoryKind
    title: str
    content: str
    tags: list[str]
    status: MemoryStatus
    source_kind: MemorySourceKind
    source_task_id: uuid.UUID | None
    source_run_id: uuid.UUID | None
    created_by: str
    approved_by: str | None
    approved_at: datetime | None
    expires_at: datetime | None
    created_at: datetime
    updated_at: datetime


# Sizes and secrets are checked by the memory guards (SPEC §10.5), which return precise codes.
class MemoryEntryCreate(BaseModel):
    kind: MemoryKind
    title: str = Field(max_length=1000)
    content: str = Field(default="", max_length=20000)
    tags: list[str] = Field(default_factory=list, max_length=50)


class MemoryEntryUpdate(BaseModel):
    title: str | None = Field(default=None, max_length=1000)
    content: str | None = Field(default=None, max_length=20000)
    tags: list[str] | None = Field(default=None, max_length=50)
    kind: MemoryKind | None = None
    status: Literal["approved", "archived"] | None = None
    scope: Literal["team"] | None = None
