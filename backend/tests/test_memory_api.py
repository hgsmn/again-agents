"""Memory endpoints for humans (SPEC §5.7)."""

from __future__ import annotations

import uuid

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    MemoryEntry,
    MemoryKind,
    MemoryScope,
    MemorySourceKind,
    MemoryStatus,
    Project,
    Team,
)
from tests import factories


@pytest.fixture
async def project(db_session: AsyncSession) -> Project:
    return await factories.make_project(db_session)


async def headers_for(session: AsyncSession, project: Project) -> dict[str, str]:
    team = await session.get_one(Team, project.team_id)
    return factories.make_user([team.oidc_group], sub="alice")


async def entry(
    session: AsyncSession,
    project: Project,
    title: str,
    *,
    status: MemoryStatus = MemoryStatus.approved,
    scope: MemoryScope = MemoryScope.project,
    source_kind: MemorySourceKind = MemorySourceKind.agent,
) -> MemoryEntry:
    row = MemoryEntry(
        team_id=project.team_id,
        project_id=project.id if scope is MemoryScope.project else None,
        scope=scope,
        kind=MemoryKind.pitfall,
        title=title,
        content="details",
        status=status,
        source_kind=source_kind,
        created_by="agent:x",
    )
    session.add(row)
    await session.flush()
    return row


async def test_list_proposed_first_with_team_entries(
    app_client: httpx.AsyncClient, db_session: AsyncSession, project: Project
) -> None:
    approved = await entry(db_session, project, "approved one")
    proposed = await entry(db_session, project, "proposed one", status=MemoryStatus.proposed)
    team_wide = await entry(db_session, project, "team one", scope=MemoryScope.team)
    await entry(db_session, project, "archived one", status=MemoryStatus.archived)
    other = await factories.make_project(db_session)
    await entry(db_session, other, "other team one")

    headers = await headers_for(db_session, project)
    response = await app_client.get(f"/api/projects/{project.id}/memory", headers=headers)
    assert response.status_code == 200, response.text
    ids = [e["id"] for e in response.json()]
    assert ids[0] == str(proposed.id)
    assert set(ids) == {str(approved.id), str(proposed.id), str(team_wide.id)}

    archived = await app_client.get(
        f"/api/projects/{project.id}/memory?status=archived", headers=headers
    )
    assert [e["title"] for e in archived.json()] == ["archived one"]
    searched = await app_client.get(f"/api/projects/{project.id}/memory?q=team", headers=headers)
    assert [e["title"] for e in searched.json()] == ["team one"]
    by_kind = await app_client.get(f"/api/projects/{project.id}/memory?kind=note", headers=headers)
    assert by_kind.json() == []


async def test_create_is_approved_and_guarded(
    app_client: httpx.AsyncClient, db_session: AsyncSession, project: Project
) -> None:
    headers = await headers_for(db_session, project)
    url = f"/api/projects/{project.id}/memory"
    response = await app_client.post(
        url,
        json={"kind": "decision", "title": "Use uv", "content": "We use uv", "tags": ["tooling"]},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["status"] == "approved"
    assert body["source_kind"] == "human"
    assert body["created_by"] == body["approved_by"] == "alice"

    secret = "AKIA" + "ABCDEFGHIJKLMNOP"
    refused = await app_client.post(
        url, json={"kind": "note", "title": "aws", "content": secret}, headers=headers
    )
    assert refused.status_code == 422
    assert refused.json()["error"]["code"] == "secret_detected"
    assert secret not in refused.text
    too_long = await app_client.post(
        url, json={"kind": "note", "title": "x" * 201, "content": ""}, headers=headers
    )
    assert too_long.status_code == 422


async def test_approve_edit_and_archive(
    app_client: httpx.AsyncClient, db_session: AsyncSession, project: Project
) -> None:
    proposed = await entry(db_session, project, "draft", status=MemoryStatus.proposed)
    headers = await headers_for(db_session, project)
    response = await app_client.patch(
        f"/api/memory/{proposed.id}",
        json={"title": "Edited", "status": "approved", "tags": ["ci"]},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["title"], body["status"], body["approved_by"]) == ("Edited", "approved", "alice")
    assert body["tags"] == ["ci"]
    assert body["source_kind"] == "agent"  # provenance unchanged
    assert body["created_by"] == "agent:x"

    archived = await app_client.patch(
        f"/api/memory/{proposed.id}", json={"status": "archived"}, headers=headers
    )
    assert archived.json()["status"] == "archived"
    back = await app_client.patch(
        f"/api/memory/{proposed.id}", json={"status": "proposed"}, headers=headers
    )
    assert back.status_code == 422
    secret = await app_client.patch(
        f"/api/memory/{proposed.id}",
        json={"content": "password=" + "Zm9v1" * 10},
        headers=headers,
    )
    assert secret.status_code == 422
    assert secret.json()["error"]["code"] == "secret_detected"


async def test_promotion(
    app_client: httpx.AsyncClient, db_session: AsyncSession, project: Project
) -> None:
    headers = await headers_for(db_session, project)
    proposed = await entry(db_session, project, "draft", status=MemoryStatus.proposed)
    refused = await app_client.patch(
        f"/api/memory/{proposed.id}", json={"scope": "team"}, headers=headers
    )
    assert refused.status_code == 409
    assert refused.json()["error"]["code"] == "invalid_memory_change"
    # Approving and promoting in the same request is refused too: promotion needs a reviewed entry.
    both = await app_client.patch(
        f"/api/memory/{proposed.id}", json={"status": "approved", "scope": "team"}, headers=headers
    )
    assert both.status_code == 409

    approved = await entry(db_session, project, "shared convention")
    promoted = await app_client.patch(
        f"/api/memory/{approved.id}", json={"scope": "team"}, headers=headers
    )
    assert promoted.status_code == 200, promoted.text
    assert promoted.json()["scope"] == "team"
    assert promoted.json()["project_id"] is None

    team = await db_session.get_one(Team, project.team_id)
    sibling = await factories.make_project(db_session, team)
    listed = await app_client.get(f"/api/projects/{sibling.id}/memory", headers=headers)
    assert [e["id"] for e in listed.json()] == [str(approved.id)]


async def test_other_team_gets_404(
    app_client: httpx.AsyncClient, db_session: AsyncSession, project: Project
) -> None:
    row = await entry(db_session, project, "private")
    stranger = factories.make_user([f"stranger-{uuid.uuid4().hex[:6]}"], sub="bob")
    assert (
        await app_client.get(f"/api/projects/{project.id}/memory", headers=stranger)
    ).status_code == 404
    assert (
        await app_client.post(
            f"/api/projects/{project.id}/memory",
            json={"kind": "note", "title": "t", "content": ""},
            headers=stranger,
        )
    ).status_code == 404
    response = await app_client.patch(
        f"/api/memory/{row.id}", json={"status": "archived"}, headers=stranger
    )
    assert response.status_code == 404
    assert (
        await app_client.patch(
            f"/api/memory/{uuid.uuid4()}", json={"status": "archived"}, headers=stranger
        )
    ).status_code == 404
