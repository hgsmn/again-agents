"""Outbox worker: pushes `github_outbox` rows to GitHub (SPEC §7.3).

- Rows of a task are applied in creation order: a row waits while an older row of the same task
  is still pending, so labels never end up in the wrong order after a retry.
- Each row is processed in its own transaction, locked with `FOR UPDATE SKIP LOCKED`: several
  workers can run without sending the same row twice.
- Transient failures are retried with exponential backoff; after `max_attempts` (or on an error
  retrying cannot fix) the row is `failed` and a `github_synced` event is written on the task.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import aliased

from app.db.base import utcnow
from app.db.models import (
    GithubOutbox,
    OutboxAction,
    OutboxStatus,
    Repository,
    Task,
    TaskEvent,
    TaskEventKind,
)
from app.github.ports import GitHubClient, GitHubError

logger = logging.getLogger(__name__)

OUTBOX_INTERVAL_SECONDS = 5.0
MAX_ATTEMPTS = 10
BASE_DELAY = timedelta(seconds=5)
MAX_DELAY = timedelta(hours=1)
BATCH_SIZE = 50
ERROR_MAX_CHARS = 500


def backoff_delay(attempts: int) -> timedelta:
    """Delay before the next try after `attempts` failed tries (5 s, 10 s, 20 s... capped)."""
    exponent = min(max(attempts - 1, 0), 20)  # bounded: avoids overflowing timedelta
    delay: timedelta = BASE_DELAY * (2**exponent)
    return min(delay, MAX_DELAY)


class _PermanentError(Exception):
    """Row that can never succeed (malformed payload, unknown action)."""


class OutboxWorker:
    def __init__(
        self,
        sessionmaker: async_sessionmaker[AsyncSession],
        client: GitHubClient,
        *,
        max_attempts: int = MAX_ATTEMPTS,
        batch_size: int = BATCH_SIZE,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._sessionmaker = sessionmaker
        self._client = client
        self._max_attempts = max_attempts
        self._batch_size = batch_size
        self._clock = clock

    async def process_once(self) -> int:
        """Process the due rows (at most `batch_size`); returns the number of rows handled."""
        handled = 0
        while handled < self._batch_size:
            if not await self._process_next():
                break
            handled += 1
        return handled

    async def _process_next(self) -> bool:
        async with self._sessionmaker() as session, session.begin():
            now = self._clock()
            older = aliased(GithubOutbox)
            older_pending = (
                select(older.id)
                .where(
                    older.task_id == GithubOutbox.task_id,
                    older.status == OutboxStatus.pending,
                    older.seq < GithubOutbox.seq,
                )
                .correlate(GithubOutbox)
            )
            row = await session.scalar(
                select(GithubOutbox)
                .where(
                    GithubOutbox.status == OutboxStatus.pending,
                    GithubOutbox.next_attempt_at <= now,
                    ~exists(older_pending),
                )
                .order_by(GithubOutbox.seq)
                .limit(1)
                .with_for_update(skip_locked=True)
            )
            if row is None:
                return False
            task = await session.get_one(Task, row.task_id)
            repo = await session.get_one(Repository, task.repository_id)
            log_extra = {
                "task_id": str(task.id),
                "project_id": str(task.project_id),
                "outbox_id": str(row.id),
                "action": row.action.value,
            }
            row.attempts += 1
            try:
                await self._apply(repo.full_name, row)
            except (GitHubError, _PermanentError) as exc:
                retryable = isinstance(exc, GitHubError) and exc.retryable
                final = self._record_failure(session, task, row, str(exc), retryable, now)
                logger.warning(
                    "github outbox row failed",
                    extra={**log_extra, "attempts": row.attempts, "final": final},
                )
            except Exception as exc:  # unexpected bug in a client: retry, never crash the loop
                self._record_failure(session, task, row, type(exc).__name__, True, now)
                logger.exception("github outbox row crashed", extra=log_extra)
            else:
                row.status = OutboxStatus.done
                row.last_error = None
                logger.info("github outbox row sent", extra=log_extra)
            return True

    async def _apply(self, repo: str, row: GithubOutbox) -> None:
        payload: dict[str, Any] = row.payload or {}
        issue_number = payload.get("issue_number")
        if not isinstance(issue_number, int):
            raise _PermanentError("payload without issue_number")
        if row.action is OutboxAction.set_label:
            add, remove = payload.get("add"), payload.get("remove")
            if remove and remove != add:
                await self._client.remove_label(repo, issue_number, str(remove))
            if add:
                await self._client.add_labels(repo, issue_number, [str(add)])
        elif row.action is OutboxAction.comment:
            body = payload.get("body")
            if not isinstance(body, str) or not body:
                raise _PermanentError("comment payload without body")
            await self._client.create_comment(repo, issue_number, body)
        else:  # pragma: no cover - enum is closed
            raise _PermanentError(f"unknown action {row.action}")

    def _record_failure(
        self,
        session: AsyncSession,
        task: Task,
        row: GithubOutbox,
        error: str,
        retryable: bool,
        now: datetime,
    ) -> bool:
        """Plan the next try, or give up; returns whether the failure is final."""
        row.last_error = error[:ERROR_MAX_CHARS]
        if retryable and row.attempts < self._max_attempts:
            row.next_attempt_at = now + backoff_delay(row.attempts)
            return False
        row.status = OutboxStatus.failed
        session.add(
            TaskEvent(
                task_id=task.id,
                kind=TaskEventKind.github_synced,
                actor="system",
                data={
                    "status": "failed",
                    "outbox_id": str(row.id),
                    "action": row.action.value,
                    "attempts": row.attempts,
                    "error": row.last_error,
                },
            )
        )
        return True


async def run_outbox_loop(worker: OutboxWorker, interval: float, stop: asyncio.Event) -> None:
    """Process the outbox every `interval` seconds until `stop` is set."""
    while not stop.is_set():
        try:
            await worker.process_once()
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("github outbox loop error, retrying")
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(stop.wait(), interval)
