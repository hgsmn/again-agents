"""Project provisioning service (SPEC §6.4).

`ProvisioningService.provision()` is idempotent: it can run again after an error or when a
repository is added. Secrets (LiteLLM key, memory token, MCPoral token) go straight from the
service that issues them to the OpenShell provider that holds them. A secret is only (re)issued
when its provider does not exist yet: the platform keeps no copy it could reuse.

`BackgroundProvisioner` is the `ProjectProvisioner` used by the API with real dependencies: it marks
the project `pending` in the request and runs the service in a background task with its own session.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import secrets
import uuid

from pydantic import SecretStr
from sqlalchemy import or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import Settings
from app.db.base import utcnow
from app.db.models import (
    AgentProfile,
    MemoryToken,
    Project,
    ProvisioningStatus,
    Repository,
    Team,
)
from app.github.ports import GitHubClient, GitHubError
from app.provisioning.ports import (
    LiteLLMAdmin,
    MCPoralAdmin,
    OpenShellAdmin,
    ProviderSpec,
    ProvisioningError,
)

logger = logging.getLogger(__name__)

ERROR_MAX = 500
GITHUB_PERMISSIONS = {"contents": "write", "pull_requests": "write", "metadata": "read"}


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


async def issue_memory_token(session: AsyncSession, project: Project) -> SecretStr:
    """New random memory token for the project; only its SHA-256 is stored (SPEC §2.11)."""
    token = secrets.token_urlsafe(32)
    digest = hash_token(token)
    statement = insert(MemoryToken).values(
        id=uuid.uuid4(), project_id=project.id, token_sha256=digest
    )
    await session.execute(
        statement.on_conflict_do_update(
            index_elements=[MemoryToken.project_id],
            set_={"token_sha256": digest, "rotated_at": utcnow()},
        )
    )
    return SecretStr(token)


class ProvisioningService:
    def __init__(
        self,
        sessionmaker: async_sessionmaker[AsyncSession],
        settings: Settings,
        *,
        openshell: OpenShellAdmin,
        litellm: LiteLLMAdmin,
        github: GitHubClient,
        mcporal: MCPoralAdmin | None = None,
    ) -> None:
        self.sessionmaker = sessionmaker
        self.settings = settings
        self.openshell = openshell
        self.litellm = litellm
        self.github = github
        self.mcporal = mcporal if settings.mcporal_enabled else None

    async def provision(self, project_id: uuid.UUID) -> ProvisioningStatus:
        async with self.sessionmaker() as session, session.begin():
            project = await session.scalar(
                select(Project).where(Project.id == project_id).with_for_update()
            )
            if project is None:
                logger.warning(
                    "project to provision not found", extra={"project_id": str(project_id)}
                )
                return ProvisioningStatus.error
            log = {"project_id": str(project.id)}
            try:
                async with session.begin_nested():
                    await self._provision(session, project)
            except Exception as exc:
                message = (
                    str(exc)[:ERROR_MAX]
                    if isinstance(exc, ProvisioningError)
                    else f"unexpected error ({type(exc).__name__})"
                )
                logger.warning("project provisioning failed", exc_info=True, extra=log)
                project.provisioning_status = ProvisioningStatus.error
                project.provisioning_error = message
            else:
                logger.info("project provisioned", extra=log)
                project.provisioning_status = ProvisioningStatus.ready
                project.provisioning_error = None
            return project.provisioning_status

    async def _provision(self, session: AsyncSession, project: Project) -> None:
        team = await session.get_one(Team, project.team_id)
        workspace = team.openshell_workspace
        repositories = list(
            (
                await session.scalars(
                    select(Repository)
                    .where(Repository.project_id == project.id)
                    .order_by(Repository.full_name)
                )
            ).all()
        )

        # GitHub lookups first: they only read, and fail before any external side effect.
        await self._resolve_github(project, repositories)

        # 1. Workspace (and orchestrator membership).
        await self.openshell.ensure_workspace(workspace)

        # 2. LiteLLM key → provider.
        llm_name = f"proj-{project.slug}-llm"
        alias = f"proj-{project.id}"
        project.litellm_key_alias = alias
        if not await self.openshell.provider_exists(workspace, llm_name):
            key = await self.litellm.ensure_project_key(
                alias=alias,
                models=await self._models(session, project),
                max_budget=self.settings.project_llm_budget,
            )
            await self.openshell.ensure_provider(
                workspace,
                ProviderSpec(
                    llm_name, kind="llm", host=self.settings.litellm_public_host, credential=key
                ),
            )

        # 4. MCPoral (optional): never puts the project in error.
        if self.mcporal is not None:
            await self._provision_mcporal(project, workspace)

        # 5. GitHub App installation provider, refreshed every time (repositories may change).
        await self.openshell.ensure_provider(
            workspace,
            ProviderSpec(
                f"proj-{project.slug}-github",
                type="github_app_installation",
                kind="github",
                config={
                    "installation_id": project.github_installation_id,
                    "repository_ids": [r.github_repo_id for r in repositories],
                    "permissions": dict(GITHUB_PERMISSIONS),
                },
            ),
        )

        # 3. Memory token → provider, done last: once the provider holds a new token, no later
        # step may fail and roll back the hash written with it. Re-issued if the hash is missing.
        memory_name = f"proj-{project.slug}-memory"
        has_hash = await session.scalar(
            select(MemoryToken.id).where(MemoryToken.project_id == project.id)
        )
        if has_hash is None or not await self.openshell.provider_exists(workspace, memory_name):
            token = await issue_memory_token(session, project)
            await session.flush()
            await self.openshell.ensure_provider(
                workspace,
                ProviderSpec(
                    memory_name, kind="memory", host=self.settings.memory_host, credential=token
                ),
            )

    async def _provision_mcporal(self, project: Project, workspace: str) -> None:
        assert self.mcporal is not None
        name = f"proj-{project.slug}-mcp"
        try:
            if await self.openshell.provider_exists(workspace, name):
                return
            token = await self.mcporal.ensure_project_token(project)
            await self.openshell.ensure_provider(
                workspace,
                ProviderSpec(name, kind="mcp", host=self.settings.mcporal_host, credential=token),
            )
        except Exception:
            logger.warning(
                "MCPoral provisioning failed, project stays usable without it",
                exc_info=True,
                extra={"project_id": str(project.id)},
            )

    async def _models(self, session: AsyncSession, project: Project) -> list[str]:
        models = await session.scalars(
            select(AgentProfile.model)
            .where(or_(AgentProfile.project_id.is_(None), AgentProfile.project_id == project.id))
            .distinct()
        )
        return sorted(models.all())

    async def _resolve_github(self, project: Project, repositories: list[Repository]) -> None:
        """Fill in repository ids declared by name and the App installation id."""
        if not repositories:
            raise ProvisioningError("the project has no repository")
        for repository in repositories:
            if repository.github_repo_id:
                continue
            try:
                repository.github_repo_id = (await self.github.get_repo(repository.full_name)).id
            except GitHubError as exc:
                raise ProvisioningError(
                    f"repository {repository.full_name} is not reachable by the GitHub App"
                    f" ({exc.status or 'network error'})"
                ) from None
        if project.github_installation_id is None:
            try:
                project.github_installation_id = await self.github.get_installation_id(
                    repositories[0].full_name
                )
            except GitHubError as exc:
                raise ProvisioningError(
                    f"the GitHub App is not installed on {repositories[0].full_name}"
                    f" ({exc.status or 'network error'})"
                ) from None


class BackgroundProvisioner:
    """`ProjectProvisioner` running the service in the background (one task per project)."""

    def __init__(self, service: ProvisioningService) -> None:
        self.service = service
        self._tasks: dict[uuid.UUID, asyncio.Task[ProvisioningStatus]] = {}
        self._again: set[uuid.UUID] = set()

    async def start(self, session: AsyncSession, project: Project) -> None:
        project.provisioning_status = ProvisioningStatus.pending
        project.provisioning_error = None
        await session.flush()
        self.schedule(project.id)

    def schedule(self, project_id: uuid.UUID) -> None:
        running = self._tasks.get(project_id)
        if running is not None and not running.done():
            # A run is in progress (it may have read the repositories already): run once more.
            self._again.add(project_id)
            return
        task = asyncio.create_task(self._run(project_id))
        self._tasks[project_id] = task

    async def _run(self, project_id: uuid.UUID) -> ProvisioningStatus:
        status = ProvisioningStatus.error
        while True:
            try:
                status = await self.service.provision(project_id)
            except Exception:
                logger.exception("provisioning crashed", extra={"project_id": str(project_id)})
            if project_id not in self._again:
                return status
            self._again.discard(project_id)

    async def resume_pending(self) -> int:
        """Restart provisioning of projects left `pending` (e.g. process restarted)."""
        async with self.service.sessionmaker() as session:
            ids = (
                await session.scalars(
                    select(Project.id).where(
                        Project.provisioning_status == ProvisioningStatus.pending
                    )
                )
            ).all()
        for project_id in ids:
            self.schedule(project_id)
        return len(ids)

    async def wait_idle(self) -> None:
        while pending := [t for t in self._tasks.values() if not t.done()]:
            await asyncio.gather(*pending, return_exceptions=True)

    async def aclose(self) -> None:
        for task in self._tasks.values():
            task.cancel()
        await asyncio.gather(*self._tasks.values(), return_exceptions=True)
        self._tasks.clear()
        close = getattr(self.service.openshell, "close", None)
        if callable(close):
            close()  # gRPC channel of the real OpenShell admin
