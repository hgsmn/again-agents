"""Project provisioning ports (SPEC §6.4).

`ProjectProvisioner` is what the API calls; the admin ports below are the external dependencies of
the real service (`app.provisioning.service`). Secrets cross these ports as `SecretStr` and are
never stored or logged by the platform.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Project, ProvisioningStatus


class ProjectProvisioner(Protocol):
    async def start(self, session: AsyncSession, project: Project) -> None:
        """Start (or restart) provisioning of a project; idempotent.

        Called in the request transaction, right after the project or a repository is created.
        Implementations may finish synchronously or in the background.
        """
        ...


class ProvisioningError(Exception):
    """A provisioning step failed. The message is shown to users: it never contains a secret."""


ProviderType = Literal["generic", "github_app_installation"]
# What the provider holds; the real admin picks the OpenShell provider profile from it (T29).
ProviderKind = Literal["llm", "memory", "mcp", "github"]


@dataclass(frozen=True)
class ProviderSpec:
    """An OpenShell credential provider (`proj-<slug>-<kind>`)."""

    name: str
    type: ProviderType = "generic"
    kind: ProviderKind | None = None
    host: str | None = None  # the provider's credential is only injected towards this host
    credential: SecretStr | None = field(default=None, repr=False)
    config: dict[str, Any] = field(default_factory=dict)


class OpenShellAdmin(Protocol):
    async def ensure_workspace(self, workspace: str) -> None:
        """Create the workspace if needed and make the orchestrator a member."""
        ...

    async def provider_exists(self, workspace: str, name: str) -> bool: ...

    async def ensure_provider(self, workspace: str, spec: ProviderSpec) -> None:
        """Create or update a provider (idempotent)."""
        ...


class LiteLLMAdmin(Protocol):
    async def ensure_project_key(
        self, *, alias: str, models: list[str], max_budget: float
    ) -> SecretStr:
        """A usable key for `alias` (created, or re-issued if the alias already exists)."""
        ...


class MCPoralAdmin(Protocol):
    async def ensure_project_token(self, project: Project) -> SecretStr: ...


class FakeProvisioner:
    """Marks the project `ready` immediately and records the calls."""

    def __init__(self) -> None:
        self.calls: list[str] = []

    async def start(self, session: AsyncSession, project: Project) -> None:
        self.calls.append(project.slug)
        project.provisioning_status = ProvisioningStatus.ready
        project.provisioning_error = None
        await session.flush()
