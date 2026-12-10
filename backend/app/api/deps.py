"""Shared API dependencies: DB session and visibility-checked loaders (404 when invisible)."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.auth.dependencies import CurrentUserDep
from app.db.models import Project, Task
from app.domain.visibility import get_visible_project, get_visible_task


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    factory: async_sessionmaker[AsyncSession] | None = request.app.state.sessionmaker
    if factory is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "database not configured")
    async with factory() as session:
        yield session


SessionDep = Annotated[AsyncSession, Depends(get_session)]


async def visible_project(
    project_id: uuid.UUID, user: CurrentUserDep, session: SessionDep
) -> Project:
    return await get_visible_project(session, user, project_id)


async def visible_task(
    project_id: uuid.UUID, task_id: uuid.UUID, user: CurrentUserDep, session: SessionDep
) -> Task:
    return await get_visible_task(session, user, task_id, project_id=project_id)


VisibleProject = Annotated[Project, Depends(visible_project)]
VisibleTask = Annotated[Task, Depends(visible_task)]
