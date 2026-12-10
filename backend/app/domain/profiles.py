"""Agent profile resolution (SPEC §2.4): project profile for the role, else global, else error."""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AgentProfile


class ProfileNotFound(LookupError):
    def __init__(self, project_id: uuid.UUID, role: str) -> None:
        super().__init__(f"no agent profile for role {role!r} (project {project_id})")
        self.project_id = project_id
        self.role = role


async def resolve_profile(session: AsyncSession, project_id: uuid.UUID, role: str) -> AgentProfile:
    project_profile = await session.scalar(
        select(AgentProfile).where(AgentProfile.project_id == project_id, AgentProfile.role == role)
    )
    if project_profile is not None:
        return project_profile
    global_profile = await session.scalar(
        select(AgentProfile).where(AgentProfile.project_id.is_(None), AgentProfile.role == role)
    )
    if global_profile is not None:
        return global_profile
    raise ProfileNotFound(project_id, role)
