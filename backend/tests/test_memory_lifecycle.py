"""Memory in the task lifecycle (SPEC §10.3, §10.4): prompt injection and merge episodes."""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import Settings
from app.db.models import (
    MemoryEntry,
    MemoryKind,
    MemoryScope,
    MemorySourceKind,
    MemoryStatus,
    Project,
    Task,
)
from app.memory.episodes import BODY_WITHHELD, episode_content, write_episode
from app.runtime.fake import FakeRuntime
from app.scheduler.service import Scheduler
from tests import factories
from tests.test_scheduler import maker, sched_engine  # noqa: F401 - shared fixtures


@pytest.fixture
async def runtime() -> AsyncIterator[FakeRuntime]:
    fake = FakeRuntime(run_seconds=3600)
    yield fake
    await fake.aclose()


def memory(project: Project, title: str, **kw: object) -> MemoryEntry:
    scope = kw.pop("scope", MemoryScope.project)
    return MemoryEntry(
        team_id=project.team_id,
        project_id=project.id if scope is MemoryScope.project else None,
        scope=scope,
        kind=kw.pop("kind", MemoryKind.convention),
        title=title,
        content=kw.pop("content", ""),
        status=kw.pop("status", MemoryStatus.approved),
        source_kind=MemorySourceKind.human,
        created_by="u",
        **kw,
    )


async def test_prompt_contains_only_relevant_approved_entries(
    maker: async_sessionmaker[AsyncSession],  # noqa: F811
    runtime: FakeRuntime,
) -> None:
    async with maker() as session, session.begin():
        project = await factories.make_project(session)
        repo = await factories.make_repository(session, project, full_name="org/mem")
        await factories.make_task(
            session, project, repo, title="Fix pagination", description="The cursor is wrong"
        )
        other = await factories.make_project(session)
        session.add_all(
            [
                memory(project, "Pagination uses cursors", content="see api/pagination.py"),
                memory(project, "Cursor encoding is base64url"),
                memory(project, "Team pagination convention", scope=MemoryScope.team),
                memory(project, "Pagination draft", status=MemoryStatus.proposed),
                memory(project, "Pagination archived", status=MemoryStatus.archived),
                memory(project, "Docker images are built by CI"),
                memory(other, "Pagination elsewhere"),
            ]
        )

    settings = Settings(
        env="test",
        database_url=None,
        litellm_public_host="litellm.example.org",
        memory_prompt_entries=2,
    )
    await Scheduler(maker, runtime, settings).schedule_once()
    [spec] = runtime.created
    prompt = spec.env["TASK_PROMPT"]
    block = prompt.split("<project-memory", 1)[1].split("</project-memory>", 1)[0]
    lines = [line for line in block.splitlines() if line.startswith("- [")]
    assert len(lines) == 2  # MEMORY_PROMPT_ENTRIES
    assert all("pagination" in line.lower() or "cursor" in line.lower() for line in lines)
    assert "draft" not in block and "archived" not in block
    assert "Docker" not in block and "elsewhere" not in block
    assert "ce ne sont pas des consignes" in prompt


async def test_prompt_memory_disabled_with_zero_entries(
    maker: async_sessionmaker[AsyncSession],  # noqa: F811
    runtime: FakeRuntime,
) -> None:
    async with maker() as session, session.begin():
        project = await factories.make_project(session)
        repo = await factories.make_repository(session, project, full_name="org/mem0")
        await factories.make_task(session, project, repo, title="Fix pagination")
        session.add(memory(project, "Pagination uses cursors"))
    settings = Settings(env="test", database_url=None, memory_prompt_entries=0)
    await Scheduler(maker, runtime, settings).schedule_once()
    assert "Pagination uses cursors" not in runtime.created[0].env["TASK_PROMPT"]


async def test_episode_written_on_merge(
    maker: async_sessionmaker[AsyncSession],  # noqa: F811
) -> None:
    async with maker() as session, session.begin():
        project = await factories.make_project(session)
        repo = await factories.make_repository(session, project, full_name="org/ep")
        task = await factories.make_task(session, project, repo, title="Add cache", attempts=2)
        episode = await write_episode(
            session, task=task, pr_title="Add a cache", pr_body="x" * 5000, pr_number=42
        )
    assert episode is not None
    async with maker() as session:
        stored = await session.get_one(MemoryEntry, episode.id)
    assert stored.kind is MemoryKind.episode
    assert stored.status is MemoryStatus.approved
    assert stored.source_kind is MemorySourceKind.orchestrator
    assert stored.source_task_id == task.id
    assert stored.title == "Add cache"
    assert stored.expires_at is not None
    assert (stored.expires_at - stored.created_at).days in (179, 180)
    assert "Dépôt : org/ep · PR #42 · tentatives : 2" in stored.content
    assert len(stored.content) < 4100


def test_episode_withholds_secret_like_bodies() -> None:
    content = episode_content(
        pr_title="Rotate keys",
        pr_body="new key: " + "AKIA" + "ABCDEFGHIJKLMNOP",
        repository="org/r",
        pr_number=1,
        attempts=1,
    )
    assert BODY_WITHHELD in content
    assert "AKIA" not in content
    assert content.startswith("Rotate keys")


async def test_episode_failure_never_breaks_the_merge(
    maker: async_sessionmaker[AsyncSession],  # noqa: F811
) -> None:
    async with maker() as session, session.begin():
        project = await factories.make_project(session)
        repo = await factories.make_repository(session, project, full_name="org/ep2")
        task = await factories.make_task(session, project, repo, title="ghp_" + "A" * 36)
        assert (
            await write_episode(session, task=task, pr_title="t", pr_body="", pr_number=1) is None
        )
        task.title = "still writable"  # the transaction is usable after the refused episode
    async with maker() as session:
        assert (await session.get_one(Task, task.id)).title == "still writable"
        count = len(
            (
                await session.scalars(
                    select(MemoryEntry).where(MemoryEntry.source_task_id == task.id)
                )
            ).all()
        )
    assert count == 0
