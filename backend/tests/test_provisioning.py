"""Project provisioning (SPEC §6.4) with fake admin ports.

Data is committed (the background provisioner uses its own sessions), so this module uses the
scheduler tests' dedicated schema fixtures.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import AsyncIterator

import httpx
import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.config import Settings
from app.db.models import MemoryToken, Project, ProvisioningStatus, Repository
from app.github.fake import FakeGitHubClient
from app.main import create_app
from app.provisioning.fakes import FakeLiteLLMAdmin, FakeMCPoralAdmin, FakeOpenShellAdmin
from app.provisioning.service import BackgroundProvisioner, ProvisioningService, hash_token
from tests import factories
from tests.test_scheduler import maker, sched_engine  # noqa: F401 - shared fixtures


@pytest.fixture
def openshell() -> FakeOpenShellAdmin:
    return FakeOpenShellAdmin()


@pytest.fixture
def litellm() -> FakeLiteLLMAdmin:
    return FakeLiteLLMAdmin()


@pytest.fixture
def mcporal() -> FakeMCPoralAdmin:
    return FakeMCPoralAdmin()


@pytest.fixture
def github() -> FakeGitHubClient:
    return FakeGitHubClient()


def make_settings(**kw: object) -> Settings:
    values: dict[str, object] = {
        "env": "test",
        "database_url": None,
        "scheduler_enabled": False,
        "litellm_public_host": "litellm.example.org",
        "memory_host": "memory.svc",
    }
    values.update(kw)
    return Settings(**values)  # type: ignore[arg-type]


def make_service(
    maker: async_sessionmaker[AsyncSession],  # noqa: F811
    openshell: FakeOpenShellAdmin,
    litellm: FakeLiteLLMAdmin,
    github: FakeGitHubClient,
    mcporal: FakeMCPoralAdmin | None = None,
    **settings_kw: object,
) -> ProvisioningService:
    return ProvisioningService(
        maker,
        make_settings(**settings_kw),
        openshell=openshell,
        litellm=litellm,
        github=github,
        mcporal=mcporal,
    )


@pytest.fixture
def service(
    maker: async_sessionmaker[AsyncSession],  # noqa: F811
    openshell: FakeOpenShellAdmin,
    litellm: FakeLiteLLMAdmin,
    github: FakeGitHubClient,
) -> ProvisioningService:
    return make_service(maker, openshell, litellm, github)


async def seed(
    maker: async_sessionmaker[AsyncSession],  # noqa: F811
    github: FakeGitHubClient,
    *,
    repo_id: int = 0,
    installation_id: int | None = None,
) -> Project:
    async with maker() as session, session.begin():
        team = await factories.make_team(session, openshell_workspace="ws-team")
        project = await factories.make_project(
            session,
            team,
            provisioning_status=ProvisioningStatus.pending,
            github_installation_id=installation_id,
        )
        full_name = f"org/p-{uuid.uuid4().hex[:6]}"
        await factories.make_repository(
            session, project, full_name=full_name, github_repo_id=repo_id
        )
    github.add_repo(full_name, 9001)
    github.installations[full_name.lower()] = 33
    return project


async def load(maker: async_sessionmaker[AsyncSession], project: Project) -> Project:  # noqa: F811
    async with maker() as session:
        return await session.get_one(Project, project.id)


async def test_provisions_workspace_providers_and_tokens(
    maker: async_sessionmaker[AsyncSession],  # noqa: F811
    service: ProvisioningService,
    openshell: FakeOpenShellAdmin,
    litellm: FakeLiteLLMAdmin,
    github: FakeGitHubClient,
) -> None:
    project = await seed(maker, github)
    assert await service.provision(project.id) is ProvisioningStatus.ready

    loaded = await load(maker, project)
    assert loaded.provisioning_status is ProvisioningStatus.ready
    assert loaded.provisioning_error is None
    assert loaded.litellm_key_alias == f"proj-{project.id}"
    assert loaded.github_installation_id == 33
    assert "ws-team" in openshell.workspaces

    llm = openshell.providers[("ws-team", f"proj-{project.slug}-llm")]
    assert llm.host == "litellm.example.org"
    assert llm.credential == litellm.keys[f"proj-{project.id}"]
    assert litellm.budgets[f"proj-{project.id}"] == 100
    assert "default" in litellm.models[f"proj-{project.id}"]

    memory = openshell.providers[("ws-team", f"proj-{project.slug}-memory")]
    assert memory.host == "memory.svc"
    assert memory.credential is not None
    async with maker() as session:
        row = (
            await session.scalars(select(MemoryToken).where(MemoryToken.project_id == project.id))
        ).one()
        repo = (
            await session.scalars(select(Repository).where(Repository.project_id == project.id))
        ).one()
    assert row.token_sha256 == hash_token(memory.credential.get_secret_value())
    assert repo.github_repo_id == 9001  # declared by name, resolved through the App

    gh = openshell.providers[("ws-team", f"proj-{project.slug}-github")]
    assert gh.type == "github_app_installation"
    assert gh.credential is None
    assert gh.config == {
        "installation_id": 33,
        "repository_ids": [9001],
        "permissions": {"contents": "write", "pull_requests": "write", "metadata": "read"},
    }
    assert ("ws-team", f"proj-{project.slug}-mcp") not in openshell.providers


async def test_secrets_never_reach_database_or_logs(
    maker: async_sessionmaker[AsyncSession],  # noqa: F811
    sched_engine: AsyncEngine,  # noqa: F811
    service: ProvisioningService,
    openshell: FakeOpenShellAdmin,
    github: FakeGitHubClient,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    project = await seed(maker, github)
    await service.provision(project.id)
    secrets = [
        spec.credential.get_secret_value()
        for spec in openshell.providers.values()
        if spec.credential is not None
    ]
    assert len(secrets) == 2
    rows: list[str] = []
    async with sched_engine.connect() as conn:
        for table in ("projects", "memory_tokens", "repositories", "teams", "task_events"):
            result = await conn.execute(text(f"SELECT * FROM {table}"))  # noqa: S608
            rows.extend(str(row) for row in result.all())
    dump = "\n".join(rows)
    logs = caplog.text + "\n".join(str(r.__dict__) for r in caplog.records)
    for secret in secrets:
        assert secret not in dump
        assert secret not in logs
    assert hash_token(secrets[1]) in dump or hash_token(secrets[0]) in dump


async def test_is_idempotent(
    maker: async_sessionmaker[AsyncSession],  # noqa: F811
    service: ProvisioningService,
    openshell: FakeOpenShellAdmin,
    litellm: FakeLiteLLMAdmin,
    github: FakeGitHubClient,
) -> None:
    project = await seed(maker, github)
    await service.provision(project.id)
    memory_before = openshell.providers[("ws-team", f"proj-{project.slug}-memory")]
    async with maker() as session:
        token_before = await session.scalar(
            select(MemoryToken.token_sha256).where(MemoryToken.project_id == project.id)
        )

    assert await service.provision(project.id) is ProvisioningStatus.ready
    assert litellm.generated == 1
    assert openshell.providers[("ws-team", f"proj-{project.slug}-memory")] is memory_before
    async with maker() as session:
        token_after = await session.scalar(
            select(MemoryToken.token_sha256).where(MemoryToken.project_id == project.id)
        )
        count = len((await session.scalars(select(MemoryToken))).all())
    assert token_after == token_before
    assert count == 1


async def test_added_repository_updates_github_provider(
    maker: async_sessionmaker[AsyncSession],  # noqa: F811
    service: ProvisioningService,
    openshell: FakeOpenShellAdmin,
    github: FakeGitHubClient,
) -> None:
    project = await seed(maker, github, repo_id=500, installation_id=7)
    await service.provision(project.id)
    async with maker() as session, session.begin():
        await factories.make_repository(
            session,
            await session.get_one(Project, project.id),
            full_name="org/zz",
            github_repo_id=501,
        )
    await service.provision(project.id)
    gh = openshell.providers[("ws-team", f"proj-{project.slug}-github")]
    assert gh.config["installation_id"] == 7
    assert sorted(gh.config["repository_ids"]) == [500, 501]


async def test_litellm_failure_sets_error_then_recovers(
    maker: async_sessionmaker[AsyncSession],  # noqa: F811
    service: ProvisioningService,
    litellm: FakeLiteLLMAdmin,
    github: FakeGitHubClient,
) -> None:
    project = await seed(maker, github)
    litellm.fail = True
    assert await service.provision(project.id) is ProvisioningStatus.error
    loaded = await load(maker, project)
    assert loaded.provisioning_error == "LiteLLM key generation failed (fake)"

    litellm.fail = False
    assert await service.provision(project.id) is ProvisioningStatus.ready
    assert (await load(maker, project)).provisioning_error is None


async def test_openshell_failure_rolls_back_partial_work(
    maker: async_sessionmaker[AsyncSession],  # noqa: F811
    service: ProvisioningService,
    openshell: FakeOpenShellAdmin,
    github: FakeGitHubClient,
) -> None:
    project = await seed(maker, github)
    openshell.fail_on.add("ensure_provider")
    assert await service.provision(project.id) is ProvisioningStatus.error
    async with maker() as session:
        tokens = (await session.scalars(select(MemoryToken))).all()
    assert tokens == []
    assert "OpenShell" in ((await load(maker, project)).provisioning_error or "")


async def test_repository_unknown_to_the_app_is_an_error(
    maker: async_sessionmaker[AsyncSession],  # noqa: F811
    service: ProvisioningService,
    github: FakeGitHubClient,
) -> None:
    project = await seed(maker, github)
    github.repos.clear()
    assert await service.provision(project.id) is ProvisioningStatus.error
    assert "not reachable by the GitHub App" in (
        (await load(maker, project)).provisioning_error or ""
    )


async def test_unexpected_exception_message_is_not_exposed(
    maker: async_sessionmaker[AsyncSession],  # noqa: F811
    service: ProvisioningService,
    openshell: FakeOpenShellAdmin,
    github: FakeGitHubClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def boom(workspace: str) -> None:
        raise RuntimeError("internal detail sk-should-not-leak")

    monkeypatch.setattr(openshell, "ensure_workspace", boom)
    project = await seed(maker, github)
    await service.provision(project.id)
    assert (await load(maker, project)).provisioning_error == "unexpected error (RuntimeError)"


async def test_mcporal_is_optional(
    maker: async_sessionmaker[AsyncSession],  # noqa: F811
    openshell: FakeOpenShellAdmin,
    litellm: FakeLiteLLMAdmin,
    mcporal: FakeMCPoralAdmin,
    github: FakeGitHubClient,
) -> None:
    # Not configured: the admin port is ignored even if given.
    project = await seed(maker, github)
    service = make_service(maker, openshell, litellm, github, mcporal)
    assert await service.provision(project.id) is ProvisioningStatus.ready
    assert mcporal.tokens == {}

    # Configured: a provider bound to the MCPoral host.
    enabled = make_service(
        maker, openshell, litellm, github, mcporal, mcporal_url="https://mcp", mcporal_host="mcp.h"
    )
    other = await seed(maker, github)
    assert await enabled.provision(other.id) is ProvisioningStatus.ready
    mcp = openshell.providers[("ws-team", f"proj-{other.slug}-mcp")]
    assert mcp.host == "mcp.h"
    assert mcp.credential == mcporal.tokens[str(other.id)]

    # Configured but failing: the project is still ready.
    mcporal.fail = True
    third = await seed(maker, github)
    assert await enabled.provision(third.id) is ProvisioningStatus.ready
    assert ("ws-team", f"proj-{third.slug}-mcp") not in openshell.providers


# --- Wiring on the API ----------------------------------------------------------------------------


@pytest.fixture
async def provisioner(service: ProvisioningService) -> AsyncIterator[BackgroundProvisioner]:
    background = BackgroundProvisioner(service)
    yield background
    await background.aclose()


async def test_project_creation_runs_provisioning_in_background(
    maker: async_sessionmaker[AsyncSession],  # noqa: F811
    sched_engine: AsyncEngine,  # noqa: F811
    provisioner: BackgroundProvisioner,
    github: FakeGitHubClient,
    openshell: FakeOpenShellAdmin,
) -> None:
    async with maker() as session, session.begin():
        team = await factories.make_team(session, openshell_workspace="ws-api")
    github.add_repo("org/api-repo", 4242)
    app = create_app(
        make_settings(auth_mode="dev"), engine=sched_engine, github=github, provisioner=provisioner
    )
    headers = factories.make_user([team.oidc_group], admin=True)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.post(
            "/api/projects",
            json={
                "team_id": str(team.id),
                "slug": "api-proj",
                "name": "API project",
                "repositories": ["org/api-repo"],
            },
            headers=headers,
        )
        assert response.status_code == 201, response.text
        assert response.json()["provisioning_status"] == "pending"
        project_id = response.json()["id"]
        await provisioner.wait_idle()

        detail = await client.get(f"/api/projects/{project_id}", headers=headers)
    assert detail.json()["provisioning_status"] == "ready"
    assert ("ws-api", "proj-api-proj-github") in openshell.providers


async def test_resume_pending_projects(
    maker: async_sessionmaker[AsyncSession],  # noqa: F811
    provisioner: BackgroundProvisioner,
    github: FakeGitHubClient,
) -> None:
    project = await seed(maker, github)
    assert await provisioner.resume_pending() == 1
    await provisioner.wait_idle()
    assert (await load(maker, project)).provisioning_status is ProvisioningStatus.ready


async def test_memory_hash_matches_provider_after_a_failed_run(
    maker: async_sessionmaker[AsyncSession],  # noqa: F811
    service: ProvisioningService,
    openshell: FakeOpenShellAdmin,
    github: FakeGitHubClient,
) -> None:
    project = await seed(maker, github)
    installations = dict(github.installations)
    github.installations.clear()
    assert await service.provision(project.id) is ProvisioningStatus.error
    assert ("ws-team", f"proj-{project.slug}-memory") not in openshell.providers

    github.installations.update(installations)
    assert await service.provision(project.id) is ProvisioningStatus.ready
    memory = openshell.providers[("ws-team", f"proj-{project.slug}-memory")]
    assert memory.credential is not None
    async with maker() as session:
        stored = await session.scalar(
            select(MemoryToken.token_sha256).where(MemoryToken.project_id == project.id)
        )
    assert stored == hash_token(memory.credential.get_secret_value())


async def test_missing_hash_reissues_memory_token(
    maker: async_sessionmaker[AsyncSession],  # noqa: F811
    service: ProvisioningService,
    openshell: FakeOpenShellAdmin,
    github: FakeGitHubClient,
) -> None:
    project = await seed(maker, github)
    await service.provision(project.id)
    async with maker() as session, session.begin():
        await session.execute(text("DELETE FROM memory_tokens"))
    await service.provision(project.id)
    memory = openshell.providers[("ws-team", f"proj-{project.slug}-memory")]
    assert memory.credential is not None
    async with maker() as session:
        stored = await session.scalar(
            select(MemoryToken.token_sha256).where(MemoryToken.project_id == project.id)
        )
    assert stored == hash_token(memory.credential.get_secret_value())


def test_real_provisioning_requires_its_settings() -> None:
    from app.provisioning.factory import build_provisioner

    with pytest.raises(ValueError, match="LITELLM_ADMIN_URL"):
        build_provisioner(make_settings(provisioning="real"), maker_stub(), FakeGitHubClient())
    with pytest.raises(ValueError, match="LITELLM_PUBLIC_HOST"):
        build_provisioner(
            make_settings(
                provisioning="real",
                litellm_admin_url="https://admin",
                litellm_master_key="sk-x",
                litellm_public_host=None,
            ),
            maker_stub(),
            FakeGitHubClient(),
        )


def maker_stub() -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker()
