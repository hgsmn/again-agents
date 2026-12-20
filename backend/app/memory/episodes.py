"""Episodes written by the orchestrator when a linked PR is merged (SPEC §10.4)."""

from __future__ import annotations

import logging
from datetime import timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import utcnow
from app.db.models import (
    MemoryEntry,
    MemoryKind,
    MemorySourceKind,
    MemoryStatus,
    Project,
    Repository,
    Task,
)
from app.memory.guards import MemoryGuardError, find_secret
from app.memory.store import MemoryScopeRef, NewMemoryEntry, PgMemoryStore

logger = logging.getLogger(__name__)

PR_TEXT_MAX = 4000
EPISODE_TTL = timedelta(days=180)
BODY_WITHHELD = "(Corps de la PR non repris : il ressemble à un secret.)"


def episode_content(
    *, pr_title: str, pr_body: str, repository: str, pr_number: int, attempts: int
) -> str:
    full = f"{pr_title}\n\n{pr_body}".strip()
    text = full[:PR_TEXT_MAX]
    if find_secret(full):  # checked before truncation: a cut secret must not slip through
        text = (
            f"{pr_title[:200]}\n\n{BODY_WITHHELD}" if not find_secret(pr_title) else BODY_WITHHELD
        )
    return f"{text}\n\nDépôt : {repository} · PR #{pr_number} · tentatives : {attempts}"


async def write_episode(
    session: AsyncSession,
    *,
    task: Task,
    pr_title: str,
    pr_body: str,
    pr_number: int,
) -> MemoryEntry | None:
    """Approved `episode` entry for a merged task; never makes the caller fail."""
    project = await session.get_one(Project, task.project_id)
    repository = await session.get_one(Repository, task.repository_id)
    content = episode_content(
        pr_title=pr_title,
        pr_body=pr_body,
        repository=repository.full_name,
        pr_number=pr_number,
        attempts=task.attempts,
    )
    try:
        async with session.begin_nested():
            return await PgMemoryStore(session).create(
                MemoryScopeRef(team_id=project.team_id, project_id=project.id),
                NewMemoryEntry(
                    kind=MemoryKind.episode,
                    title=task.title,
                    content=content,
                    status=MemoryStatus.approved,
                    source_kind=MemorySourceKind.orchestrator,
                    created_by="system",
                    approved_by="system",
                    source_task_id=task.id,
                    expires_at=utcnow() + EPISODE_TTL,
                ),
            )
    except MemoryGuardError as exc:  # e.g. a task title that looks like a secret
        logger.warning(
            "episode not written",
            extra={"task_id": str(task.id), "project_id": str(project.id), "code": exc.code},
        )
        return None
    except Exception:  # the savepoint is rolled back; the merge itself must go through
        logger.exception(
            "episode not written", extra={"task_id": str(task.id), "project_id": str(project.id)}
        )
        return None
