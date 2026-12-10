"""Agents for the game view (SPEC §5.4)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Query
from pydantic import BaseModel

from app.api.deps import SessionDep
from app.api.errors import ERROR_RESPONSES
from app.auth.dependencies import CurrentUserDep
from app.db.models import RunStatus
from app.domain.agents import Activity, list_agents
from app.domain.visibility import get_visible_project

router = APIRouter(tags=["agents"], responses=ERROR_RESPONSES)


class AgentOut(BaseModel):
    run_id: uuid.UUID
    task_id: uuid.UUID
    task_number: int
    task_title: str
    project_id: uuid.UUID
    project_slug: str
    role: str
    status: RunStatus
    activity: Activity
    started_at: datetime | None


@router.get("/agents", response_model=list[AgentOut], operation_id="listAgents")
async def get_agents(
    user: CurrentUserDep,
    session: SessionDep,
    project_id: Annotated[uuid.UUID | None, Query()] = None,
) -> list[dict[str, Any]]:
    if project_id is not None:
        await get_visible_project(session, user, project_id)  # 404 if invisible
    return await list_agents(session, user, project_id)
