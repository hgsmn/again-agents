"""Request and response models of the REST API."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints

from app.auth.models import normalize_group
from app.db.models import ProvisioningStatus, TaskStatus

Slug = Annotated[str, StringConstraints(pattern=r"^[a-z0-9-]{2,40}$")]
RepoFullName = Annotated[
    str, StringConstraints(pattern=r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$", max_length=200)
]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


def _group(value: str) -> str:
    """`/x` and `x` are the same group (SPEC §3.1): `/` alone names none."""
    group = normalize_group(value)
    if not group:
        raise ValueError("the OIDC group is empty")
    return group


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# --- identity / teams ----------------------------------------------------------------------


class TeamSummary(ORMModel):
    id: uuid.UUID
    slug: str
    name: str


class TeamOut(TeamSummary):
    oidc_group: str
    openshell_workspace: str


class TeamCreate(BaseModel):
    slug: Slug
    name: Name
    oidc_group: Annotated[str, StringConstraints(max_length=200), AfterValidator(_group)]


class MeOut(BaseModel):
    sub: str
    name: str
    groups: list[str]
    is_platform_admin: bool
    teams: list[TeamSummary]


# --- projects ------------------------------------------------------------------------------


class RepositoryOut(ORMModel):
    id: uuid.UUID
    full_name: str
    github_repo_id: int
    default_branch: str


class RepositoryCreate(BaseModel):
    full_name: RepoFullName
    default_branch: Annotated[str, StringConstraints(min_length=1, max_length=200)] = "main"


class ProjectOut(ORMModel):
    id: uuid.UUID
    team_id: uuid.UUID
    team_slug: str
    slug: str
    name: str
    max_concurrent_runs: int
    github_sync_enabled: bool
    github_installation_id: int | None
    provisioning_status: ProvisioningStatus
    provisioning_error: str | None
    repositories: list[RepositoryOut]
    task_counts: dict[TaskStatus, int]
    created_at: datetime
    updated_at: datetime


class ProjectCreate(BaseModel):
    team_id: uuid.UUID
    slug: Slug
    name: Name
    repositories: list[RepoFullName] = Field(default_factory=list, max_length=50)
    max_concurrent_runs: int = Field(default=3, ge=1, le=20)
    github_installation_id: int | None = Field(default=None, ge=1, le=2**63 - 1)


class ProjectUpdate(BaseModel):
    name: Name | None = None
    max_concurrent_runs: int | None = Field(default=None, ge=1, le=20)
    github_sync_enabled: bool | None = None
