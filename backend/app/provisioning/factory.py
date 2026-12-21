"""Builds the project provisioner from the settings."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import Settings
from app.github.ports import GitHubClient
from app.provisioning.litellm import HttpLiteLLMAdmin
from app.provisioning.ports import FakeProvisioner, OpenShellAdmin, ProjectProvisioner
from app.provisioning.service import BackgroundProvisioner, ProvisioningService


def build_openshell_admin(settings: Settings) -> OpenShellAdmin:
    # Imported here: the OpenShell SDK is an optional dependency (extra `openshell`).
    from app.provisioning.openshell import GrpcOpenShellAdmin

    return GrpcOpenShellAdmin.from_settings(settings)


def build_provisioner(
    settings: Settings,
    sessionmaker: async_sessionmaker[AsyncSession] | None,
    github: GitHubClient,
) -> ProjectProvisioner:
    if settings.provisioning == "fake":
        return FakeProvisioner()
    if sessionmaker is None:
        raise ValueError("PROVISIONING=real needs DATABASE_URL")
    if not settings.litellm_admin_url or settings.litellm_master_key is None:
        raise ValueError("PROVISIONING=real needs LITELLM_ADMIN_URL and LITELLM_MASTER_KEY")
    if not settings.litellm_public_host or not settings.memory_host:
        # Each credential provider must be bound to its host (SPEC §6.4, step 5).
        raise ValueError("PROVISIONING=real needs LITELLM_PUBLIC_HOST and MEMORY_HOST")
    service = ProvisioningService(
        sessionmaker,
        settings,
        openshell=build_openshell_admin(settings),
        litellm=HttpLiteLLMAdmin(settings.litellm_admin_url, settings.litellm_master_key),
        github=github,
        # MCPoral admin: port and fake only in V1 (D18); no real client to wire yet.
        mcporal=None,
    )
    return BackgroundProvisioner(service)
