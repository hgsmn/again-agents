"""SQLAlchemy models for every table of SPEC §2.

Enumerations are stored as text with a CHECK constraint (simpler migrations than native PG enums).
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Computed,
    Enum,
    Float,
    ForeignKey,
    Identity,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, CommonColumns, utcnow


def _enum(cls: type[enum.Enum], name: str) -> Enum:
    return Enum(
        cls,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=32,
        values_callable=lambda e: [m.value for m in e],
    )


class ProvisioningStatus(enum.StrEnum):
    pending = "pending"
    ready = "ready"
    error = "error"


class TaskStatus(enum.StrEnum):
    todo = "todo"
    running = "running"
    review = "review"
    needs_decision = "needs_decision"
    done = "done"
    cancelled = "cancelled"


class CreatorKind(enum.StrEnum):
    human = "human"
    github = "github"


class RunStatus(enum.StrEnum):
    creating = "creating"
    running = "running"
    succeeded = "succeeded"
    failed = "failed"
    lost = "lost"
    timeout = "timeout"
    deleted = "deleted"


ACTIVE_RUN_STATUSES = (RunStatus.creating, RunStatus.running)


class TaskEventKind(enum.StrEnum):
    created = "created"
    status_changed = "status_changed"
    run_started = "run_started"
    run_ended = "run_ended"
    pr_opened = "pr_opened"
    pr_merged = "pr_merged"
    pr_closed = "pr_closed"
    comment = "comment"
    github_synced = "github_synced"


class OutboxAction(enum.StrEnum):
    set_label = "set_label"
    comment = "comment"


class OutboxStatus(enum.StrEnum):
    pending = "pending"
    done = "done"
    failed = "failed"


class MemoryScope(enum.StrEnum):
    project = "project"
    team = "team"


class MemoryKind(enum.StrEnum):
    convention = "convention"
    pitfall = "pitfall"
    decision = "decision"
    episode = "episode"
    note = "note"


class MemoryStatus(enum.StrEnum):
    proposed = "proposed"
    approved = "approved"
    archived = "archived"


class MemorySourceKind(enum.StrEnum):
    agent = "agent"
    orchestrator = "orchestrator"
    human = "human"


class Team(CommonColumns, Base):
    __tablename__ = "teams"
    __table_args__ = (CheckConstraint("slug ~ '^[a-z0-9-]{2,40}$'", name="slug_format"),)

    slug: Mapped[str] = mapped_column(Text, unique=True)
    name: Mapped[str] = mapped_column(Text)
    oidc_group: Mapped[str] = mapped_column(Text, unique=True)
    openshell_workspace: Mapped[str] = mapped_column(Text)


class Project(CommonColumns, Base):
    __tablename__ = "projects"
    __table_args__ = (
        UniqueConstraint("team_id", "slug", name="uq_projects_team_id_slug"),
        CheckConstraint("max_concurrent_runs BETWEEN 1 AND 20", name="max_concurrent_runs_range"),
    )

    team_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("teams.id"), index=True)
    slug: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)
    max_concurrent_runs: Mapped[int] = mapped_column(Integer, default=3, server_default="3")
    github_sync_enabled: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=text("true")
    )
    github_installation_id: Mapped[int | None] = mapped_column(BigInteger)
    litellm_key_alias: Mapped[str | None] = mapped_column(Text)
    provisioning_status: Mapped[ProvisioningStatus] = mapped_column(
        _enum(ProvisioningStatus, "provisioning_status"), default=ProvisioningStatus.pending
    )
    provisioning_error: Mapped[str | None] = mapped_column(Text)


class Repository(CommonColumns, Base):
    __tablename__ = "repositories"

    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id"), index=True)
    full_name: Mapped[str] = mapped_column(Text, unique=True)
    github_repo_id: Mapped[int] = mapped_column(BigInteger)
    default_branch: Mapped[str] = mapped_column(Text, default="main", server_default="main")


class AgentProfile(CommonColumns, Base):
    __tablename__ = "agent_profiles"
    __table_args__ = (
        UniqueConstraint("project_id", "role", name="uq_agent_profiles_project_id_role"),
        Index(
            "uq_agent_profiles_global_role",
            "role",
            unique=True,
            postgresql_where=text("project_id IS NULL"),
        ),
    )

    project_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("projects.id"), index=True)
    role: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)
    image: Mapped[str] = mapped_column(Text)
    command: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list)
    policy_template: Mapped[str] = mapped_column(Text)
    model: Mapped[str] = mapped_column(Text)
    mcp_profile: Mapped[str | None] = mapped_column(Text)
    timeout_minutes: Mapped[int] = mapped_column(Integer, default=60, server_default="60")


class Task(CommonColumns, Base):
    __tablename__ = "tasks"
    __table_args__ = (
        UniqueConstraint("project_id", "number", name="uq_tasks_project_id_number"),
        CheckConstraint("char_length(title) BETWEEN 1 AND 200", name="title_length"),
        CheckConstraint("char_length(description) <= 20000", name="description_length"),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id"), index=True)
    repository_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("repositories.id"))
    number: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text, default="", server_default="")
    role: Mapped[str] = mapped_column(Text, default="worker", server_default="worker")
    status: Mapped[TaskStatus] = mapped_column(
        _enum(TaskStatus, "task_status"), default=TaskStatus.todo, index=True
    )
    position: Mapped[float] = mapped_column(Float, default=0.0, server_default="0")
    created_by_sub: Mapped[str] = mapped_column(Text)
    created_by_kind: Mapped[CreatorKind] = mapped_column(_enum(CreatorKind, "creator_kind"))
    github_issue_number: Mapped[int | None] = mapped_column(Integer)
    github_issue_node_id: Mapped[str | None] = mapped_column(Text, unique=True)
    branch_name: Mapped[str] = mapped_column(Text, unique=True)
    pr_number: Mapped[int | None] = mapped_column(Integer)
    pr_url: Mapped[str | None] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    feedback: Mapped[str | None] = mapped_column(Text)


class Run(CommonColumns, Base):
    __tablename__ = "runs"
    __table_args__ = (
        UniqueConstraint("task_id", "attempt", name="uq_runs_task_id_attempt"),
        # At most one non-terminal run per task (SPEC §2.6).
        Index(
            "uq_runs_one_active_per_task",
            "task_id",
            unique=True,
            postgresql_where=text("status IN ('creating', 'running')"),
        ),
        CheckConstraint("char_length(sandbox_name) <= 50", name="sandbox_name_length"),
    )

    task_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tasks.id"), index=True)
    attempt: Mapped[int] = mapped_column(Integer)
    runtime: Mapped[str] = mapped_column(Text)
    sandbox_name: Mapped[str] = mapped_column(Text, unique=True)
    workspace: Mapped[str] = mapped_column(Text)
    status: Mapped[RunStatus] = mapped_column(
        _enum(RunStatus, "run_status"), default=RunStatus.creating, index=True
    )
    started_at: Mapped[datetime | None]
    ended_at: Mapped[datetime | None]
    exit_reason: Mapped[str | None] = mapped_column(Text)
    # Set when the task reaches done/cancelled: the reconciler deletes the sandbox (SPEC §4.2).
    delete_requested_at: Mapped[datetime | None]


class TaskEvent(CommonColumns, Base):
    __tablename__ = "task_events"

    task_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tasks.id"), index=True)
    at: Mapped[datetime] = mapped_column(default=utcnow)
    kind: Mapped[TaskEventKind] = mapped_column(_enum(TaskEventKind, "task_event_kind"))
    actor: Mapped[str] = mapped_column(Text)
    data: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default="{}")


class GithubOutbox(CommonColumns, Base):
    __tablename__ = "github_outbox"
    __table_args__ = (
        Index("ix_github_outbox_pending", "status", "next_attempt_at"),
        Index("ix_github_outbox_task_id_seq", "task_id", "seq"),
    )

    task_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tasks.id"), index=True)
    # Insertion order (rows of a task are sent in this order), independent of replica clocks.
    seq: Mapped[int] = mapped_column(BigInteger, Identity(always=False))
    action: Mapped[OutboxAction] = mapped_column(_enum(OutboxAction, "outbox_action"))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default="{}")
    status: Mapped[OutboxStatus] = mapped_column(
        _enum(OutboxStatus, "outbox_status"), default=OutboxStatus.pending
    )
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    next_attempt_at: Mapped[datetime] = mapped_column(default=utcnow)
    last_error: Mapped[str | None] = mapped_column(Text)


class WebhookDelivery(CommonColumns, Base):
    __tablename__ = "webhook_deliveries"

    delivery_id: Mapped[str] = mapped_column(String(64), unique=True)
    event: Mapped[str] = mapped_column(Text)
    received_at: Mapped[datetime] = mapped_column(default=utcnow)


# Immutable wrapper: array_to_string is only STABLE, generated columns need IMMUTABLE.
MEMORY_TAGS_TEXT_FUNCTION = "memory_tags_text"
MEMORY_SEARCH_EXPRESSION = (
    "to_tsvector('simple'::regconfig, "
    f"title || ' ' || content || ' ' || {MEMORY_TAGS_TEXT_FUNCTION}(tags))"
)


class MemoryEntry(CommonColumns, Base):
    __tablename__ = "memory_entries"
    __table_args__ = (
        CheckConstraint("char_length(title) BETWEEN 1 AND 200", name="title_length"),
        CheckConstraint("char_length(content) <= 8000", name="content_length"),
        CheckConstraint("cardinality(tags) <= 10", name="tags_count"),
        CheckConstraint(
            "(scope = 'project' AND project_id IS NOT NULL)"
            " OR (scope = 'team' AND project_id IS NULL)",
            name="scope_matches_project",
        ),
        Index("ix_memory_entries_search", "search", postgresql_using="gin"),
        Index("ix_memory_entries_team_project_status", "team_id", "project_id", "status"),
    )

    team_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("teams.id"))
    project_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("projects.id"))
    scope: Mapped[MemoryScope] = mapped_column(_enum(MemoryScope, "memory_scope"))
    kind: Mapped[MemoryKind] = mapped_column(_enum(MemoryKind, "memory_kind"))
    title: Mapped[str] = mapped_column(Text)
    content: Mapped[str] = mapped_column(Text)
    tags: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list, server_default="{}")
    status: Mapped[MemoryStatus] = mapped_column(
        _enum(MemoryStatus, "memory_status"), default=MemoryStatus.proposed
    )
    source_kind: Mapped[MemorySourceKind] = mapped_column(
        _enum(MemorySourceKind, "memory_source_kind")
    )
    source_task_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("tasks.id"))
    source_run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("runs.id"))
    created_by: Mapped[str] = mapped_column(Text)
    approved_by: Mapped[str | None] = mapped_column(Text)
    approved_at: Mapped[datetime | None]
    expires_at: Mapped[datetime | None]
    search: Mapped[str] = mapped_column(
        TSVECTOR, Computed(MEMORY_SEARCH_EXPRESSION, persisted=True)
    )


class MemoryToken(CommonColumns, Base):
    __tablename__ = "memory_tokens"

    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id"), unique=True)
    token_sha256: Mapped[str] = mapped_column(String(64), unique=True)
    rotated_at: Mapped[datetime | None]
