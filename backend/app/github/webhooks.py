"""Incoming GitHub webhooks (SPEC §7.1).

`verify_signature()` checks `X-Hub-Signature-256`; `WebhookProcessor.process()` records the delivery
and applies its effects in the caller's transaction (the caller commits), so a delivery is either
fully applied and recorded, or neither.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import logging
from dataclasses import dataclass
from typing import Any, Literal

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    CreatorKind,
    Project,
    Repository,
    Task,
    TaskEvent,
    TaskEventKind,
    TaskStatus,
    WebhookDelivery,
)
from app.domain.task_creation import create_task
from app.domain.tasks import Actor, transition
from app.github.ports import GitHubClient, GitHubError, has_write_access
from app.memory.episodes import write_episode

logger = logging.getLogger(__name__)

TITLE_MAX = 200
# GitHub gives up on a delivery after 10 s (SPEC §7.1): bound the only outgoing call.
PERMISSION_TIMEOUT_SECONDS = 5.0
DESCRIPTION_MAX = 20000

Outcome = Literal["processed", "duplicate", "ignored"]


@dataclass(frozen=True)
class WebhookResult:
    outcome: Outcome
    detail: str = ""
    # The effects could not be decided (GitHub unreachable): the delivery is not recorded, so that
    # "Redeliver" on GitHub, which keeps the delivery id, is not taken for a duplicate.
    retry: bool = False


def verify_signature(secret: str | None, body: bytes, header: str | None) -> bool:
    """HMAC SHA-256 of the raw body, compared in constant time. No secret configured → reject."""
    if not secret or not header or not header.startswith("sha256="):
        return False
    expected = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    # Bytes: compare_digest() raises on a non-ASCII str, which a header can contain.
    return hmac.compare_digest(expected.encode(), header.encode())


def sign(secret: str, body: bytes) -> str:
    """`X-Hub-Signature-256` value for `body` (used by tests and local tooling)."""
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def _str(value: Any) -> str:
    """Text that PostgreSQL can store: no NUL character nor lone surrogate."""
    if not isinstance(value, str):
        return ""
    return value.encode("utf-8", "replace").decode().replace("\x00", "")


def _from_fork(repository: Repository, head: dict[str, Any]) -> bool:
    """Whether a PR comes from another repository. Its branch then proves nothing: anyone can fork
    and name a branch like a task's. `head.repo` is null when the fork was deleted, and absent only
    from the fake runtime's payloads."""
    if "repo" not in head:
        return False
    full_name = _str(_dict(head["repo"]).get("full_name"))
    return full_name.lower() != repository.full_name.lower()


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


class WebhookProcessor:
    def __init__(self, github: GitHubClient, trigger_label: str) -> None:
        self.github = github
        self.trigger_label = trigger_label

    async def process(
        self, session: AsyncSession, *, delivery_id: str, event: str, payload: dict[str, Any]
    ) -> WebhookResult:
        """Record the delivery and apply its effects (flush, no commit)."""
        inserted = await session.scalar(
            insert(WebhookDelivery)
            .values(delivery_id=delivery_id, event=event)
            .on_conflict_do_nothing(index_elements=["delivery_id"])
            .returning(WebhookDelivery.id)
        )
        if inserted is None:
            return WebhookResult("duplicate")

        repository = await self._find_repository(session, _dict(payload.get("repository")))
        if repository is None:
            return WebhookResult("ignored", "unknown repository")

        action = _str(payload.get("action"))
        handler = {
            ("issues", "labeled"): self._issue_labeled,
            ("issues", "unlabeled"): self._issue_unlabeled,
            ("issues", "edited"): self._issue_edited,
            ("pull_request", "opened"): self._pr_opened,
            ("pull_request", "reopened"): self._pr_opened,
            ("pull_request", "synchronize"): self._pr_updated,
            ("pull_request", "closed"): self._pr_closed,
        }.get((event, action))
        if handler is None:
            return WebhookResult("ignored", f"unhandled event {event}.{action}")
        result = await handler(session, repository, payload)
        if result.retry:
            await session.execute(delete(WebhookDelivery).where(WebhookDelivery.id == inserted))
        await session.flush()
        return result

    async def _find_repository(
        self, session: AsyncSession, data: dict[str, Any]
    ) -> Repository | None:
        repo_id = data.get("id")
        if isinstance(repo_id, int) and repo_id > 0:
            found = await session.scalar(
                select(Repository).where(Repository.github_repo_id == repo_id)
            )
            if found is not None:
                return found
        # Repositories declared by name have github_repo_id = 0 (DECISIONS, T09): match the name
        # and fill in the id.
        full_name = _str(data.get("full_name"))
        if not full_name:
            return None
        has_id = isinstance(repo_id, int) and repo_id > 0
        query = select(Repository).where(func.lower(Repository.full_name) == full_name.lower())
        if has_id:
            # A known id that does not match is another repository with the same name.
            query = query.where(Repository.github_repo_id == 0)
        found = await session.scalar(query)
        if found is not None and has_id:
            assert isinstance(repo_id, int)
            found.github_repo_id = repo_id
        return found

    async def _task_by_issue(self, session: AsyncSession, issue: dict[str, Any]) -> Task | None:
        node_id = _str(issue.get("node_id"))
        if not node_id:
            return None
        return await session.scalar(
            select(Task).where(Task.github_issue_node_id == node_id).with_for_update()
        )

    def _is_trigger(self, payload: dict[str, Any]) -> bool:
        return _str(_dict(payload.get("label")).get("name")) == self.trigger_label

    # --- issues -------------------------------------------------------------------------------

    async def _issue_labeled(
        self, session: AsyncSession, repository: Repository, payload: dict[str, Any]
    ) -> WebhookResult:
        if not self._is_trigger(payload):
            return WebhookResult("ignored", "not the trigger label")
        project = await session.get_one(Project, repository.project_id)
        if not project.github_sync_enabled:
            return WebhookResult("ignored", "github sync disabled for the project")
        issue = _dict(payload.get("issue"))
        number = issue.get("number")
        node_id = _str(issue.get("node_id"))
        if not isinstance(number, int) or not node_id or "pull_request" in issue:
            return WebhookResult("ignored", "not an issue")
        if await self._task_by_issue(session, issue) is not None:
            return WebhookResult("ignored", "task already exists for this issue")

        login = _str(_dict(payload.get("sender")).get("login"))
        try:
            permission = await asyncio.wait_for(
                self.github.get_permission(repository.full_name, login),
                PERMISSION_TIMEOUT_SECONDS,
            )
        except (GitHubError, TimeoutError):
            # Invalid login or GitHub unreachable: never create a task without a verified right.
            logger.warning(
                "permission check failed",
                exc_info=True,
                extra={"project_id": str(project.id), "issue": number},
            )
            return WebhookResult("ignored", "permission check failed", retry=True)
        if not has_write_access(permission):
            return WebhookResult("ignored", "sender lacks write access")

        title = (_str(issue.get("title")).strip() or f"Issue #{number}")[:TITLE_MAX]
        task = await create_task(
            session,
            project=project,
            repository=repository,
            title=title,
            description=_str(issue.get("body"))[:DESCRIPTION_MAX],
            created_by_sub=f"github:{login}",
            created_by_kind=CreatorKind.github,
            actor=Actor.github(login).name,
            github_issue_number=number,
            github_issue_node_id=node_id,
        )
        logger.info(
            "task created from issue",
            extra={"task_id": str(task.id), "project_id": str(project.id), "issue": number},
        )
        return WebhookResult("processed", "task created")

    async def _issue_unlabeled(
        self, session: AsyncSession, repository: Repository, payload: dict[str, Any]
    ) -> WebhookResult:
        if not self._is_trigger(payload):
            return WebhookResult("ignored", "not the trigger label")
        task = await self._task_by_issue(session, _dict(payload.get("issue")))
        if task is None:
            return WebhookResult("ignored", "no linked task")
        actor = Actor.github(_str(_dict(payload.get("sender")).get("login")) or "unknown")
        reason = f"label {self.trigger_label} removed"
        if task.status is TaskStatus.todo:
            await transition(session, task, TaskStatus.cancelled, actor, reason=reason)
        elif task.status is TaskStatus.running:
            await transition(session, task, TaskStatus.needs_decision, actor, reason=reason)
        else:
            return WebhookResult("ignored", f"task is {task.status.value}")
        return WebhookResult("processed", f"task {task.status.value}")

    async def _issue_edited(
        self, session: AsyncSession, repository: Repository, payload: dict[str, Any]
    ) -> WebhookResult:
        issue = _dict(payload.get("issue"))
        task = await self._task_by_issue(session, issue)
        if task is None or task.status is not TaskStatus.todo:
            return WebhookResult("ignored", "no linked todo task")
        title = _str(issue.get("title")).strip()[:TITLE_MAX]
        if title:
            task.title = title
        task.description = _str(issue.get("body"))[:DESCRIPTION_MAX]
        return WebhookResult("processed", "task updated")

    # --- pull requests ------------------------------------------------------------------------

    async def _pr_opened(
        self, session: AsyncSession, repository: Repository, payload: dict[str, Any]
    ) -> WebhookResult:
        pr = _dict(payload.get("pull_request"))
        head = _dict(pr.get("head"))
        head_ref = _str(head.get("ref"))
        number = pr.get("number")
        if not head_ref or not isinstance(number, int):
            return WebhookResult("ignored", "malformed pull request")
        if _from_fork(repository, head):
            return WebhookResult("ignored", "pull request from a fork")
        task = await session.scalar(
            select(Task)
            .where(
                Task.branch_name == head_ref,
                Task.repository_id == repository.id,
                Task.status.in_([TaskStatus.running, TaskStatus.needs_decision]),
            )
            .with_for_update()
        )
        if task is None:
            return WebhookResult("ignored", "no running task for this branch")
        task.pr_number = number
        task.pr_url = _str(pr.get("html_url")) or None
        login = _str(_dict(payload.get("sender")).get("login")) or "unknown"
        session.add(
            TaskEvent(
                task_id=task.id,
                kind=TaskEventKind.pr_opened,
                actor=Actor.github(login).name,
                data={"pr_number": number, "pr_url": task.pr_url},
            )
        )
        await transition(session, task, TaskStatus.review, Actor.github(login))
        return WebhookResult("processed", "task in review")

    async def _pr_updated(
        self, session: AsyncSession, repository: Repository, payload: dict[str, Any]
    ) -> WebhookResult:
        """Push on an open PR. After a relaunch from `review` the PR already exists: GitHub sends
        no `opened`, the push of the new attempt is what delivers the work."""
        number = _dict(payload.get("pull_request")).get("number")
        if not isinstance(number, int):
            return WebhookResult("ignored", "malformed pull request")
        task = await session.scalar(
            select(Task)
            .where(
                Task.repository_id == repository.id,
                Task.pr_number == number,
                Task.status == TaskStatus.running,
            )
            .with_for_update()
        )
        if task is None:
            return WebhookResult("ignored", "no running task for this pull request")
        login = _str(_dict(payload.get("sender")).get("login")) or "unknown"
        await transition(
            session, task, TaskStatus.review, Actor.github(login), reason="PR mise à jour"
        )
        return WebhookResult("processed", "task in review")

    async def _pr_closed(
        self, session: AsyncSession, repository: Repository, payload: dict[str, Any]
    ) -> WebhookResult:
        pr = _dict(payload.get("pull_request"))
        number = pr.get("number")
        if not isinstance(number, int):
            return WebhookResult("ignored", "malformed pull request")
        task = await session.scalar(
            select(Task)
            .where(Task.repository_id == repository.id, Task.pr_number == number)
            .with_for_update()
        )
        if task is None:
            return WebhookResult("ignored", "no linked task")
        if task.status is not TaskStatus.review:
            return WebhookResult("ignored", f"task is {task.status.value}")
        login = _str(_dict(payload.get("sender")).get("login")) or "unknown"
        actor = Actor.github(login)
        merged = pr.get("merged") is True
        session.add(
            TaskEvent(
                task_id=task.id,
                kind=TaskEventKind.pr_merged if merged else TaskEventKind.pr_closed,
                actor=actor.name,
                data={"pr_number": number},
            )
        )
        if merged:
            await transition(session, task, TaskStatus.done, actor)
            await write_episode(
                session,
                task=task,
                pr_title=_str(pr.get("title")),
                pr_body=_str(pr.get("body")),
                pr_number=number,
            )
        else:
            await transition(
                session, task, TaskStatus.needs_decision, actor, reason="PR fermée sans fusion"
            )
        return WebhookResult("processed", f"task {task.status.value}")


def fake_pr_payload(
    *, action: Literal["opened", "merged"], pr_number: int, repo_full_name: str, branch: str
) -> tuple[str, dict[str, Any]]:
    """Synthetic `pull_request` payload for the fake runtime's simulated PRs (dev mode)."""
    return "pull_request", {
        "action": "opened" if action == "opened" else "closed",
        "repository": {"full_name": repo_full_name},
        "sender": {"login": "fake-agent"},
        "pull_request": {
            "number": pr_number,
            "html_url": f"https://github.com/{repo_full_name}/pull/{pr_number}",
            "title": f"Agent work on {branch}",
            "body": "Simulated pull request (fake runtime).",
            "head": {"ref": branch},
            "merged": action == "merged",
        },
    }
