"""Memory MCP service (SPEC §10.2, §10.6) over HTTP JSON-RPC, against committed data."""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.config import Settings
from app.db.models import (
    MemoryEntry,
    MemoryKind,
    MemoryScope,
    MemorySourceKind,
    MemoryStatus,
    Project,
    RunStatus,
    Task,
    Team,
)
from app.memory_main import create_memory_app
from app.provisioning.service import issue_memory_token
from tests import factories
from tests.test_scheduler import maker, sched_engine  # noqa: F401 - shared fixtures


class Seeded:
    def __init__(self, project: Project, task: Task, token: str) -> None:
        self.project = project
        self.task = task
        self.token = token


async def seed_project(
    maker: async_sessionmaker[AsyncSession],  # noqa: F811
    *,
    team: Team | None = None,
    run_status: RunStatus | None = RunStatus.running,
) -> Seeded:
    async with maker() as session, session.begin():
        project = await factories.make_project(session, team)
        repo = await factories.make_repository(session, project)
        task = await factories.make_task(session, project, repo)
        if run_status is not None:
            await factories.make_run(session, task, status=run_status)
        token = (await issue_memory_token(session, project)).get_secret_value()
    return Seeded(project, task, token)


@pytest.fixture
async def client(
    sched_engine: AsyncEngine,  # noqa: F811
) -> AsyncIterator[httpx.AsyncClient]:
    settings = Settings(env="test", database_url=None, memory_rate_limit_per_run=3)
    app = create_memory_app(settings, engine=sched_engine)
    inner = app.app  # type: ignore[attr-defined]  # FastAPI app behind the auth middleware
    started, stop = asyncio.Event(), asyncio.Event()

    async def run_lifespan() -> None:
        # anyio cancel scopes must be entered and exited in the same task.
        async with inner.router.lifespan_context(inner):
            started.set()
            await stop.wait()

    lifespan = asyncio.create_task(run_lifespan())
    await started.wait()
    try:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://memory.svc") as c:
            yield c
    finally:
        stop.set()
        await lifespan


async def rpc(
    client: httpx.AsyncClient, token: str | None, method: str, params: dict[str, Any]
) -> httpx.Response:
    headers = {
        "Accept": "application/json, text/event-stream",
        "Content-Type": "application/json",
    }
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    body = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
    return await client.post("/mcp", content=json.dumps(body), headers=headers)


async def call_tool(
    client: httpx.AsyncClient, token: str, name: str, **arguments: Any
) -> tuple[bool, Any]:
    """(is_error, payload): payload is the structured result, or the error text."""
    response = await rpc(client, token, "tools/call", {"name": name, "arguments": arguments})
    assert response.status_code == 200, response.text
    result = response.json()["result"]
    if result.get("isError"):
        return True, result["content"][0]["text"]
    structured = result.get("structuredContent")
    if isinstance(structured, dict) and set(structured) == {"result"}:
        structured = structured["result"]
    return False, structured


async def test_unknown_or_missing_token_is_401(
    client: httpx.AsyncClient,
    maker: async_sessionmaker[AsyncSession],  # noqa: F811
) -> None:
    await seed_project(maker)
    for token in (None, "", "not-a-token"):
        response = await rpc(client, token, "tools/list", {})
        assert response.status_code == 401
        assert response.headers["www-authenticate"] == "Bearer"


async def test_tools_are_listed(
    client: httpx.AsyncClient,
    maker: async_sessionmaker[AsyncSession],  # noqa: F811
) -> None:
    seeded = await seed_project(maker)
    response = await rpc(client, seeded.token, "tools/list", {})
    assert response.status_code == 200, response.text
    names = {tool["name"] for tool in response.json()["result"]["tools"]}
    assert names == {"memory_search", "memory_read", "memory_write", "memory_overview"}


async def test_no_api_routes(client: httpx.AsyncClient) -> None:
    assert (await client.get("/healthz")).json() == {"status": "ok"}
    for path in ("/api/projects", "/api/openapi.json", "/docs", "/openapi.json"):
        assert (await client.get(path)).status_code in (401, 404, 405)


async def test_write_creates_proposed_entry_with_provenance(
    client: httpx.AsyncClient,
    maker: async_sessionmaker[AsyncSession],  # noqa: F811
) -> None:
    seeded = await seed_project(maker)
    is_error, result = await call_tool(
        client,
        seeded.token,
        "memory_write",
        title="Run the integration tests with make it",
        content="The CI target is `make it`.",
        kind="convention",
        task_id=str(seeded.task.id),
        tags=["tests"],
    )
    assert not is_error, result
    assert result["status"] == "proposed"
    async with maker() as session:
        entry = await session.get_one(MemoryEntry, uuid.UUID(result["id"]))
    assert entry.status is MemoryStatus.proposed
    assert entry.scope is MemoryScope.project
    assert entry.project_id == seeded.project.id
    assert entry.source_kind is MemorySourceKind.agent
    assert entry.source_task_id == seeded.task.id
    assert entry.source_run_id is not None
    assert entry.created_by == f"agent:{seeded.task.id}"

    is_error, hits = await call_tool(client, seeded.token, "memory_search", query="integration")
    assert not is_error, hits
    assert [h["id"] for h in hits] == [result["id"]]
    assert hits[0]["unverified"] is True


@pytest.mark.parametrize("case", ["other_project", "no_active_run", "unknown", "not_uuid"])
async def test_write_with_invalid_task_is_refused(
    case: str,
    client: httpx.AsyncClient,
    maker: async_sessionmaker[AsyncSession],  # noqa: F811
) -> None:
    seeded = await seed_project(maker)
    other = await seed_project(maker)
    idle = await seed_project(maker, run_status=RunStatus.succeeded)
    task_id = {
        "other_project": str(other.task.id),
        "no_active_run": str(idle.task.id),
        "unknown": str(uuid.uuid4()),
        "not_uuid": "nope",
    }[case]
    token = idle.token if case == "no_active_run" else seeded.token
    is_error, message = await call_tool(
        client, token, "memory_write", title="t", content="c", kind="note", task_id=task_id
    )
    assert is_error
    assert ("validation_error" if case == "not_uuid" else "invalid_task") in message


async def test_write_guards(
    client: httpx.AsyncClient,
    maker: async_sessionmaker[AsyncSession],  # noqa: F811
) -> None:
    seeded = await seed_project(maker)
    args = {"content": "c", "task_id": str(seeded.task.id)}
    is_error, message = await call_tool(
        client, seeded.token, "memory_write", title="t", kind="decision", **args
    )
    assert is_error and "validation_error" in message  # agents cannot write decisions
    is_error, message = await call_tool(
        client,
        seeded.token,
        "memory_write",
        title="creds",
        kind="note",
        task_id=args["task_id"],
        content="use ghp_" + "A" * 36,
    )
    assert is_error and "secret_detected" in message
    assert "ghp_" not in message
    for i in range(3):
        is_error, _ = await call_tool(
            client, seeded.token, "memory_write", title=f"n{i}", kind="note", **args
        )
        assert not is_error
    is_error, message = await call_tool(
        client, seeded.token, "memory_write", title="n4", kind="note", **args
    )
    assert is_error and "rate_limited" in message


async def test_read_visibility(
    client: httpx.AsyncClient,
    maker: async_sessionmaker[AsyncSession],  # noqa: F811
) -> None:
    seeded = await seed_project(maker)
    async with maker() as session:
        team = await session.get_one(Team, seeded.project.team_id)
    sibling = await seed_project(maker, team=team)
    other = await seed_project(maker)
    async with maker() as session, session.begin():
        team_entry = MemoryEntry(
            team_id=team.id,
            project_id=None,
            scope=MemoryScope.team,
            kind=MemoryKind.convention,
            title="Team convention",
            content="Use conventional commits",
            status=MemoryStatus.approved,
            source_kind=MemorySourceKind.human,
            created_by="u",
        )
        foreign = MemoryEntry(
            team_id=other.project.team_id,
            project_id=other.project.id,
            scope=MemoryScope.project,
            kind=MemoryKind.note,
            title="Other team note",
            content="secret sauce",
            status=MemoryStatus.approved,
            source_kind=MemorySourceKind.human,
            created_by="u",
        )
        session.add_all([team_entry, foreign])

    is_error, entry = await call_tool(client, sibling.token, "memory_read", id=str(team_entry.id))
    assert not is_error and entry["content"] == "Use conventional commits"
    is_error, message = await call_tool(client, seeded.token, "memory_read", id=str(foreign.id))
    assert is_error and "not_found" in message
    is_error, hits = await call_tool(client, seeded.token, "memory_search", query="note")
    assert not is_error and hits == []


async def test_overview_lists_recent_approved(
    client: httpx.AsyncClient,
    maker: async_sessionmaker[AsyncSession],  # noqa: F811
) -> None:
    seeded = await seed_project(maker)
    async with maker() as session, session.begin():
        for i, status in enumerate([MemoryStatus.approved, MemoryStatus.proposed]):
            session.add(
                MemoryEntry(
                    team_id=seeded.project.team_id,
                    project_id=seeded.project.id,
                    scope=MemoryScope.project,
                    kind=MemoryKind.pitfall,
                    title=f"entry {i}",
                    content="",
                    status=status,
                    source_kind=MemorySourceKind.human,
                    created_by="u",
                )
            )
    is_error, items = await call_tool(client, seeded.token, "memory_overview")
    assert not is_error, items
    assert [(i["title"], i["kind"]) for i in items] == [("entry 0", "pitfall")]
    async with maker() as session:
        count = len((await session.scalars(select(MemoryEntry))).all())
    assert count == 2


async def test_refused_values_never_reach_the_logs(
    client: httpx.AsyncClient,
    maker: async_sessionmaker[AsyncSession],  # noqa: F811
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    seeded = await seed_project(maker)
    secret = "ghp_" + "Q" * 36
    for arguments in (
        {"title": "t", "content": "c", "kind": "note", "tags": [secret]},
        {"title": "t", "content": "c", "kind": secret},
        {"title": "t", "content": secret, "kind": "note"},
    ):
        is_error, message = await call_tool(
            client, seeded.token, "memory_write", task_id=str(seeded.task.id), **arguments
        )
        assert is_error
        assert secret not in message
    assert secret not in caplog.text
    assert seeded.token not in caplog.text


@pytest.mark.parametrize("path", ["/mcp/", "/mcpX", "//mcp", "/MCP"])
async def test_path_variants_never_reach_mcp_without_token(
    client: httpx.AsyncClient, path: str
) -> None:
    response = await client.post(path, content=b"{}")
    assert response.status_code in (401, 404, 405, 307)
    assert "jsonrpc" not in response.text
