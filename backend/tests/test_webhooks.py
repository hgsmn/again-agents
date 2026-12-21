"""GitHub webhooks (SPEC §7.1): one test per row of the table, signature and replay."""

from __future__ import annotations

import asyncio
import json
import uuid
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.db.models import (
    CreatorKind,
    GithubOutbox,
    MemoryEntry,
    MemoryKind,
    MemoryStatus,
    Project,
    Repository,
    RunStatus,
    Task,
    TaskEvent,
    TaskEventKind,
    TaskStatus,
)
from app.github.fake import FakeGitHubClient
from app.github.ports import GitHubError
from app.github.webhooks import sign
from tests import factories

SECRET = "test-webhook-secret"
REPO_ID = 424242


@pytest.fixture
def test_settings() -> Settings:
    return Settings(
        env="test",
        auth_mode="dev",
        database_url=None,
        scheduler_enabled=False,
        github_webhook_secret=SECRET,
    )


@pytest.fixture
def fake_github(app: FastAPI) -> FakeGitHubClient:
    fake = FakeGitHubClient()
    app.state.github = fake
    return fake


@pytest.fixture
async def repo(db_session: AsyncSession) -> Repository:
    project = await factories.make_project(db_session)
    return await factories.make_repository(
        db_session, project, full_name=f"org/r-{uuid.uuid4().hex[:6]}", github_repo_id=REPO_ID
    )


async def deliver(
    client: httpx.AsyncClient,
    event: str,
    payload: dict[str, Any],
    *,
    delivery: str | None = None,
    secret: str = SECRET,
    signature: str | None = None,
) -> httpx.Response:
    body = json.dumps(payload).encode()
    headers = {
        "X-GitHub-Event": event,
        "X-GitHub-Delivery": delivery or str(uuid.uuid4()),
        "X-Hub-Signature-256": signature if signature is not None else sign(secret, body),
        "Content-Type": "application/json",
    }
    return await client.post("/api/webhooks/github", content=body, headers=headers)


def issue_payload(
    repo: Repository,
    action: str,
    *,
    label: str = "agent",
    sender: str = "maintainer",
    number: int = 7,
    node_id: str = "I_node7",
    title: str = "Fix the bug",
    body: str | None = "Steps to reproduce",
    repo_id: int | None = REPO_ID,
) -> dict[str, Any]:
    repository: dict[str, Any] = {"full_name": repo.full_name}
    if repo_id is not None:
        repository["id"] = repo_id
    return {
        "action": action,
        "label": {"name": label},
        "sender": {"login": sender},
        "repository": repository,
        "issue": {"number": number, "node_id": node_id, "title": title, "body": body},
    }


def pr_payload(
    repo: Repository, action: str, *, branch: str, number: int = 55, merged: bool = False
) -> dict[str, Any]:
    return {
        "action": action,
        "sender": {"login": "agent-bot"},
        "repository": {"id": REPO_ID, "full_name": repo.full_name},
        "pull_request": {
            "number": number,
            "html_url": f"https://github.com/{repo.full_name}/pull/{number}",
            "head": {"ref": branch},
            "merged": merged,
        },
    }


async def linked_task(
    session: AsyncSession, repo: Repository, status: TaskStatus, **kw: Any
) -> Task:
    project = await session.get_one(Project, repo.project_id)
    return await factories.make_task(
        session,
        project,
        repo,
        status=status,
        github_issue_number=7,
        github_issue_node_id="I_node7",
        **kw,
    )


async def tasks_of(session: AsyncSession, repo: Repository) -> list[Task]:
    return list((await session.scalars(select(Task).where(Task.repository_id == repo.id))).all())


# --- Signature and delivery -----------------------------------------------------------------------


async def test_invalid_signature_is_401(
    app_client: httpx.AsyncClient, fake_github: FakeGitHubClient, repo: Repository
) -> None:
    payload = issue_payload(repo, "labeled")
    assert (await deliver(app_client, "issues", payload, secret="wrong")).status_code == 401
    assert (await deliver(app_client, "issues", payload, signature="")).status_code == 401
    assert (await deliver(app_client, "issues", payload, signature="sha1=abc")).status_code == 401


async def test_no_secret_configured_rejects_everything(
    app: FastAPI, app_client: httpx.AsyncClient, fake_github: FakeGitHubClient, repo: Repository
) -> None:
    app.state.settings = Settings(env="test", database_url=None, scheduler_enabled=False)
    response = await deliver(app_client, "issues", issue_payload(repo, "labeled"))
    assert response.status_code == 401


async def test_missing_delivery_header_and_bad_body_are_400(
    app_client: httpx.AsyncClient, fake_github: FakeGitHubClient
) -> None:
    body = b"not json"
    headers = {
        "X-GitHub-Event": "issues",
        "X-GitHub-Delivery": "d-1",
        "X-Hub-Signature-256": sign(SECRET, body),
    }
    response = await app_client.post("/api/webhooks/github", content=body, headers=headers)
    assert response.status_code == 400
    del headers["X-GitHub-Delivery"]
    body = b"{}"
    headers["X-Hub-Signature-256"] = sign(SECRET, body)
    response = await app_client.post("/api/webhooks/github", content=body, headers=headers)
    assert response.status_code == 400


async def test_replayed_delivery_is_ignored(
    app_client: httpx.AsyncClient,
    fake_github: FakeGitHubClient,
    repo: Repository,
    db_session: AsyncSession,
) -> None:
    fake_github.set_permission(repo.full_name, "maintainer", "write")
    payload = issue_payload(repo, "labeled")
    first = await deliver(app_client, "issues", payload, delivery="same-id")
    assert first.status_code == 200
    # Same delivery id, even with another issue: nothing is applied.
    other = issue_payload(repo, "labeled", number=8, node_id="I_node8")
    second = await deliver(app_client, "issues", other, delivery="same-id")
    assert second.status_code == 200
    assert second.json()["status"] == "duplicate"
    assert len(await tasks_of(db_session, repo)) == 1


async def test_unknown_repository_is_ignored(
    app_client: httpx.AsyncClient, fake_github: FakeGitHubClient, repo: Repository
) -> None:
    payload = issue_payload(repo, "labeled", repo_id=999)
    payload["repository"]["full_name"] = "other/unknown"
    response = await deliver(app_client, "issues", payload)
    assert response.status_code == 202
    assert response.json()["status"] == "ignored"


async def test_other_events_are_ignored(
    app_client: httpx.AsyncClient, fake_github: FakeGitHubClient, repo: Repository
) -> None:
    response = await deliver(app_client, "push", {"repository": {"id": REPO_ID}})
    assert response.status_code == 202
    response = await deliver(app_client, "issues", issue_payload(repo, "closed"))
    assert response.status_code == 202


# --- issues.labeled -------------------------------------------------------------------------------


@pytest.mark.parametrize("permission", ["write", "maintain", "admin"])
async def test_label_by_writer_creates_task(
    permission: str,
    app_client: httpx.AsyncClient,
    fake_github: FakeGitHubClient,
    repo: Repository,
    db_session: AsyncSession,
) -> None:
    fake_github.set_permission(repo.full_name, "maintainer", permission)
    response = await deliver(app_client, "issues", issue_payload(repo, "labeled"))
    assert response.status_code == 200
    [task] = await tasks_of(db_session, repo)
    assert task.status is TaskStatus.todo
    assert task.title == "Fix the bug"
    assert task.description == "Steps to reproduce"
    assert task.created_by_kind is CreatorKind.github
    assert task.created_by_sub == "github:maintainer"
    assert (task.github_issue_number, task.github_issue_node_id) == (7, "I_node7")
    assert ("get_permission", repo.full_name, None, "maintainer") in fake_github.calls


@pytest.mark.parametrize("permission", ["read", "triage", "none"])
async def test_label_without_write_access_creates_nothing(
    permission: str,
    app_client: httpx.AsyncClient,
    fake_github: FakeGitHubClient,
    repo: Repository,
    db_session: AsyncSession,
) -> None:
    fake_github.set_permission(repo.full_name, "maintainer", permission)
    response = await deliver(app_client, "issues", issue_payload(repo, "labeled"))
    assert response.status_code == 202
    assert await tasks_of(db_session, repo) == []


async def test_other_label_or_existing_task_creates_nothing(
    app_client: httpx.AsyncClient,
    fake_github: FakeGitHubClient,
    repo: Repository,
    db_session: AsyncSession,
) -> None:
    fake_github.set_permission(repo.full_name, "maintainer", "admin")
    response = await deliver(app_client, "issues", issue_payload(repo, "labeled", label="bug"))
    assert response.status_code == 202
    assert await tasks_of(db_session, repo) == []

    await deliver(app_client, "issues", issue_payload(repo, "labeled"))
    response = await deliver(app_client, "issues", issue_payload(repo, "labeled"))
    assert response.status_code == 202
    assert len(await tasks_of(db_session, repo)) == 1


async def test_label_with_sync_disabled_creates_nothing(
    app_client: httpx.AsyncClient,
    fake_github: FakeGitHubClient,
    repo: Repository,
    db_session: AsyncSession,
) -> None:
    project = await db_session.get_one(Project, repo.project_id)
    project.github_sync_enabled = False
    await db_session.flush()
    fake_github.set_permission(repo.full_name, "maintainer", "admin")
    response = await deliver(app_client, "issues", issue_payload(repo, "labeled"))
    assert response.status_code == 202
    assert await tasks_of(db_session, repo) == []


async def test_label_on_repository_declared_by_name_fills_its_id(
    app_client: httpx.AsyncClient, fake_github: FakeGitHubClient, db_session: AsyncSession
) -> None:
    project = await factories.make_project(db_session)
    repo = await factories.make_repository(
        db_session, project, full_name=f"Org/Named-{uuid.uuid4().hex[:6]}", github_repo_id=0
    )
    fake_github.set_permission(repo.full_name, "maintainer", "write")
    payload = issue_payload(repo, "labeled", repo_id=777)
    payload["repository"]["full_name"] = repo.full_name.lower()
    response = await deliver(app_client, "issues", payload)
    assert response.status_code == 200
    await db_session.refresh(repo)
    assert repo.github_repo_id == 777
    assert len(await tasks_of(db_session, repo)) == 1


async def test_long_issue_title_is_truncated_and_null_body_accepted(
    app_client: httpx.AsyncClient,
    fake_github: FakeGitHubClient,
    repo: Repository,
    db_session: AsyncSession,
) -> None:
    fake_github.set_permission(repo.full_name, "maintainer", "write")
    payload = issue_payload(repo, "labeled", title="x" * 300, body=None)
    assert (await deliver(app_client, "issues", payload)).status_code == 200
    [task] = await tasks_of(db_session, repo)
    assert len(task.title) == 200
    assert task.description == ""


# --- issues.unlabeled -----------------------------------------------------------------------------


async def test_unlabel_cancels_todo_task(
    app_client: httpx.AsyncClient,
    fake_github: FakeGitHubClient,
    repo: Repository,
    db_session: AsyncSession,
) -> None:
    task = await linked_task(db_session, repo, TaskStatus.todo)
    response = await deliver(app_client, "issues", issue_payload(repo, "unlabeled"))
    assert response.status_code == 200
    await db_session.refresh(task)
    assert task.status is TaskStatus.cancelled


async def test_unlabel_stops_running_task(
    app_client: httpx.AsyncClient,
    fake_github: FakeGitHubClient,
    repo: Repository,
    db_session: AsyncSession,
) -> None:
    task = await linked_task(db_session, repo, TaskStatus.running)
    run = await factories.make_run(db_session, task)
    response = await deliver(app_client, "issues", issue_payload(repo, "unlabeled"))
    assert response.status_code == 200
    await db_session.refresh(task)
    await db_session.refresh(run)
    assert task.status is TaskStatus.needs_decision
    assert run.delete_requested_at is not None


@pytest.mark.parametrize("status", [TaskStatus.review, TaskStatus.needs_decision, TaskStatus.done])
async def test_unlabel_in_other_states_does_nothing(
    status: TaskStatus,
    app_client: httpx.AsyncClient,
    fake_github: FakeGitHubClient,
    repo: Repository,
    db_session: AsyncSession,
) -> None:
    task = await linked_task(db_session, repo, status)
    response = await deliver(app_client, "issues", issue_payload(repo, "unlabeled"))
    assert response.status_code == 202
    await db_session.refresh(task)
    assert task.status is status


async def test_unlabel_other_label_does_nothing(
    app_client: httpx.AsyncClient,
    fake_github: FakeGitHubClient,
    repo: Repository,
    db_session: AsyncSession,
) -> None:
    task = await linked_task(db_session, repo, TaskStatus.todo)
    response = await deliver(app_client, "issues", issue_payload(repo, "unlabeled", label="bug"))
    assert response.status_code == 202
    await db_session.refresh(task)
    assert task.status is TaskStatus.todo


# --- issues.edited --------------------------------------------------------------------------------


async def test_edit_updates_todo_task(
    app_client: httpx.AsyncClient,
    fake_github: FakeGitHubClient,
    repo: Repository,
    db_session: AsyncSession,
) -> None:
    task = await linked_task(db_session, repo, TaskStatus.todo)
    payload = issue_payload(repo, "edited", title="New title", body="New body")
    assert (await deliver(app_client, "issues", payload)).status_code == 200
    await db_session.refresh(task)
    assert (task.title, task.description) == ("New title", "New body")


async def test_edit_ignored_when_not_todo(
    app_client: httpx.AsyncClient,
    fake_github: FakeGitHubClient,
    repo: Repository,
    db_session: AsyncSession,
) -> None:
    task = await linked_task(db_session, repo, TaskStatus.running, title="Old")
    payload = issue_payload(repo, "edited", title="New title")
    assert (await deliver(app_client, "issues", payload)).status_code == 202
    await db_session.refresh(task)
    assert task.title == "Old"


# --- pull_request.opened / reopened ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("action", "status"),
    [
        ("opened", TaskStatus.running),
        ("reopened", TaskStatus.running),
        ("opened", TaskStatus.needs_decision),
    ],
)
async def test_pr_on_task_branch_moves_to_review(
    action: str,
    status: TaskStatus,
    app_client: httpx.AsyncClient,
    fake_github: FakeGitHubClient,
    repo: Repository,
    db_session: AsyncSession,
) -> None:
    task = await linked_task(db_session, repo, status)
    payload = pr_payload(repo, action, branch=task.branch_name)
    assert (await deliver(app_client, "pull_request", payload)).status_code == 200
    await db_session.refresh(task)
    assert task.status is TaskStatus.review
    assert task.pr_number == 55
    assert task.pr_url == f"https://github.com/{repo.full_name}/pull/55"
    kinds = (
        await db_session.scalars(select(TaskEvent.kind).where(TaskEvent.task_id == task.id))
    ).all()
    assert TaskEventKind.pr_opened in kinds
    bodies = (
        await db_session.scalars(
            select(GithubOutbox.payload).where(GithubOutbox.task_id == task.id)
        )
    ).all()
    assert {"issue_number": 7, "body": f"PR ouverte : {task.pr_url}"} in bodies


async def test_pr_on_unknown_branch_or_wrong_state_is_ignored(
    app_client: httpx.AsyncClient,
    fake_github: FakeGitHubClient,
    repo: Repository,
    db_session: AsyncSession,
) -> None:
    task = await linked_task(db_session, repo, TaskStatus.todo)
    payload = pr_payload(repo, "opened", branch="feature/other")
    assert (await deliver(app_client, "pull_request", payload)).status_code == 202
    payload = pr_payload(repo, "opened", branch=task.branch_name)
    assert (await deliver(app_client, "pull_request", payload)).status_code == 202
    await db_session.refresh(task)
    assert task.status is TaskStatus.todo
    assert task.pr_number is None


# --- pull_request.closed --------------------------------------------------------------------------


async def test_merged_pr_moves_task_to_done(
    app_client: httpx.AsyncClient,
    fake_github: FakeGitHubClient,
    repo: Repository,
    db_session: AsyncSession,
) -> None:
    task = await linked_task(db_session, repo, TaskStatus.review, pr_number=55)
    run = await factories.make_run(db_session, task, status=RunStatus.succeeded)
    payload = pr_payload(repo, "closed", branch=task.branch_name, merged=True)
    assert (await deliver(app_client, "pull_request", payload)).status_code == 200
    await db_session.refresh(task)
    await db_session.refresh(run)
    assert task.status is TaskStatus.done
    assert run.delete_requested_at is not None
    episode = (
        await db_session.scalars(select(MemoryEntry).where(MemoryEntry.source_task_id == task.id))
    ).one()
    assert (episode.kind, episode.status) == (MemoryKind.episode, MemoryStatus.approved)
    assert "PR #55" in episode.content


async def test_closed_without_merge_needs_decision(
    app_client: httpx.AsyncClient,
    fake_github: FakeGitHubClient,
    repo: Repository,
    db_session: AsyncSession,
) -> None:
    task = await linked_task(db_session, repo, TaskStatus.review, pr_number=55)
    payload = pr_payload(repo, "closed", branch=task.branch_name, merged=False)
    assert (await deliver(app_client, "pull_request", payload)).status_code == 200
    await db_session.refresh(task)
    assert task.status is TaskStatus.needs_decision


async def test_closed_unlinked_pr_is_ignored(
    app_client: httpx.AsyncClient,
    fake_github: FakeGitHubClient,
    repo: Repository,
    db_session: AsyncSession,
) -> None:
    task = await linked_task(db_session, repo, TaskStatus.review, pr_number=55)
    payload = pr_payload(repo, "closed", branch="x", number=56, merged=True)
    assert (await deliver(app_client, "pull_request", payload)).status_code == 202
    await db_session.refresh(task)
    assert task.status is TaskStatus.review


async def test_slow_permission_check_creates_nothing(
    app_client: httpx.AsyncClient,
    fake_github: FakeGitHubClient,
    repo: Repository,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def slow(repo_name: str, login: str) -> str:
        await asyncio.sleep(1)
        return "admin"

    monkeypatch.setattr("app.github.webhooks.PERMISSION_TIMEOUT_SECONDS", 0.01)
    monkeypatch.setattr(fake_github, "get_permission", slow)
    response = await deliver(app_client, "issues", issue_payload(repo, "labeled"))
    assert response.status_code == 202
    assert await tasks_of(db_session, repo) == []


# --- Audit: spoofed, repeated and malformed deliveries ----------------------------------------


@pytest.mark.parametrize("head_repo", [{"full_name": "attacker/fork", "id": 999}, None])
async def test_pr_from_a_fork_is_ignored(
    app_client: httpx.AsyncClient,
    fake_github: FakeGitHubClient,
    repo: Repository,
    db_session: AsyncSession,
    head_repo: dict[str, Any] | None,
) -> None:
    """Anyone can open a PR from a fork whose branch has the name of a task branch."""
    task = await linked_task(db_session, repo, TaskStatus.running)
    payload = pr_payload(repo, "opened", branch=task.branch_name)
    payload["pull_request"]["head"]["repo"] = head_repo
    response = await deliver(app_client, "pull_request", payload)
    assert response.status_code == 202
    await db_session.refresh(task)
    assert task.status is TaskStatus.running and task.pr_url is None


async def test_push_on_the_open_pr_moves_a_relaunched_task_to_review(
    app_client: httpx.AsyncClient,
    fake_github: FakeGitHubClient,
    repo: Repository,
    db_session: AsyncSession,
) -> None:
    """Relaunch from review: the PR is already open, GitHub only sends `synchronize`."""
    task = await linked_task(db_session, repo, TaskStatus.running, pr_number=55, attempts=2)
    payload = pr_payload(repo, "synchronize", branch=task.branch_name)
    payload["pull_request"]["head"]["repo"] = {"id": REPO_ID, "full_name": repo.full_name}
    assert (await deliver(app_client, "pull_request", payload)).status_code == 200
    await db_session.refresh(task)
    assert task.status is TaskStatus.review
    kinds = (
        await db_session.scalars(select(TaskEvent.kind).where(TaskEvent.task_id == task.id))
    ).all()
    assert list(kinds) == [TaskEventKind.status_changed]  # not a new pull request


@pytest.mark.parametrize("status", [TaskStatus.todo, TaskStatus.needs_decision, TaskStatus.review])
async def test_push_on_the_pr_of_a_task_without_agent_is_ignored(
    app_client: httpx.AsyncClient,
    fake_github: FakeGitHubClient,
    repo: Repository,
    db_session: AsyncSession,
    status: TaskStatus,
) -> None:
    task = await linked_task(db_session, repo, status, pr_number=55)
    payload = pr_payload(repo, "synchronize", branch=task.branch_name)
    assert (await deliver(app_client, "pull_request", payload)).status_code == 202
    await db_session.refresh(task)
    assert task.status is status


async def test_failed_permission_check_can_be_redelivered(
    app_client: httpx.AsyncClient,
    fake_github: FakeGitHubClient,
    repo: Repository,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_github.set_permission(repo.full_name, "maintainer", "write")

    async def down(repo: str, login: str) -> str:
        raise GitHubError("unreachable")

    with monkeypatch.context() as patch:
        patch.setattr(fake_github, "get_permission", down)
        first = await deliver(app_client, "issues", issue_payload(repo, "labeled"), delivery="d-1")
    assert first.status_code == 202
    assert await tasks_of(db_session, repo) == []
    again = await deliver(app_client, "issues", issue_payload(repo, "labeled"), delivery="d-1")
    assert again.json()["status"] == "processed"
    assert len(await tasks_of(db_session, repo)) == 1


async def test_text_postgres_cannot_store_is_cleaned(
    app_client: httpx.AsyncClient,
    fake_github: FakeGitHubClient,
    repo: Repository,
    db_session: AsyncSession,
) -> None:
    fake_github.set_permission(repo.full_name, "maintainer", "write")
    payload = issue_payload(repo, "labeled", title="A\x00B", body="lone \ud800 surrogate")
    assert (await deliver(app_client, "issues", payload)).status_code == 200
    [task] = await tasks_of(db_session, repo)
    assert (task.title, task.description) == ("AB", "lone ? surrogate")


async def test_non_ascii_signature_is_401(app_client: httpx.AsyncClient, repo: Repository) -> None:
    body = json.dumps(issue_payload(repo, "labeled")).encode()
    headers = [(b"X-Hub-Signature-256", "sha256=é".encode("latin-1"))]
    response = await app_client.post("/api/webhooks/github", content=body, headers=headers)
    assert response.status_code == 401


async def test_oversized_body_is_413(
    app_client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("app.api.webhooks.MAX_BODY_BYTES", 10)
    response = await app_client.post("/api/webhooks/github", content=b"x" * 11)
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "payload_too_large"
