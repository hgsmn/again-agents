"""Request and response models for tasks (SPEC §5.3)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.db.models import CreatorKind, RunStatus, TaskEventKind, TaskStatus

Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Description = Annotated[str, StringConstraints(max_length=20_000)]
Role = Annotated[str, StringConstraints(pattern=r"^[a-z0-9-]{1,40}$")]


class TaskCreate(BaseModel):
    title: Title
    description: Description = ""
    repository_id: uuid.UUID
    role: Role = "worker"


class TaskUpdate(BaseModel):
    title: Title | None = None
    description: Description | None = None
    position: float | None = Field(default=None, allow_inf_nan=False)


class TransitionRequest(BaseModel):
    to: TaskStatus
    feedback: Annotated[str, StringConstraints(max_length=20_000)] | None = None


class TaskOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    repository_id: uuid.UUID
    repository_full_name: str
    number: int
    title: str
    description: str
    role: str
    status: TaskStatus
    position: float
    created_by_sub: str
    created_by_kind: CreatorKind
    github_issue_number: int | None
    github_issue_url: str | None
    branch_name: str
    pr_number: int | None
    pr_url: str | None
    attempts: int
    feedback: str | None
    allowed_transitions: list[TaskStatus] = Field(
        description="Statuses a human may move this task to (SPEC §4.2)"
    )
    created_at: datetime
    updated_at: datetime


class RunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    attempt: int
    runtime: str
    sandbox_name: str
    status: RunStatus
    started_at: datetime | None
    ended_at: datetime | None
    exit_reason: str | None


class TaskDetail(TaskOut):
    runs: list[RunOut]


class TaskEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    at: datetime
    kind: TaskEventKind
    actor: str
    data: dict[str, Any]
