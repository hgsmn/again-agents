"""Project provisioning port (SPEC §6.4). The real service comes with T18."""

from __future__ import annotations

from typing import Protocol

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Project, ProvisioningStatus


class ProjectProvisioner(Protocol):
    async def start(self, session: AsyncSession, project: Project) -> None:
        """Start (or restart) provisioning of a project; idempotent.

        Called in the request transaction, right after the project or a repository is created.
        Implementations may finish synchronously or in the background.
        """
        ...


class FakeProvisioner:
    """Marks the project `ready` immediately and records the calls."""

    def __init__(self) -> None:
        self.calls: list[str] = []

    async def start(self, session: AsyncSession, project: Project) -> None:
        self.calls.append(project.slug)
        project.provisioning_status = ProvisioningStatus.ready
        project.provisioning_error = None
        await session.flush()
