"""Tasks (SPEC §5.3)."""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Query, status

from app.api.deps import SessionDep, VisibleProject
from app.api.errors import ERROR_RESPONSES, conflict, unprocessable
from app.api.task_schemas import (
    TaskCreate,
    TaskDetail,
    TaskEventOut,
    TaskOut,
    TaskUpdate,
    TransitionRequest,
)
from app.auth.dependencies import CurrentUserDep
from app.db.models import CreatorKind, Repository, Task, TaskEvent, TaskStatus
from app.domain.task_creation import create_task
from app.domain.task_views import (
    TaskNotEditable,
    project_tasks_query,
    task_detail,
    task_events,
    task_views,
    update_task,
)
from app.domain.tasks import Actor, transition
from app.domain.visibility import get_visible_task

router = APIRouter(tags=["tasks"], responses=ERROR_RESPONSES)


@router.get("/projects/{project_id}/tasks", response_model=list[TaskOut], operation_id="listTasks")
async def list_tasks(
    project: VisibleProject,
    session: SessionDep,
    status_filter: Annotated[TaskStatus | None, Query(alias="status")] = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
) -> list[dict[str, Any]]:
    tasks = (await session.scalars(project_tasks_query(project.id, status_filter, q))).all()
    return await task_views(session, tasks)


@router.post(
    "/projects/{project_id}/tasks",
    response_model=TaskOut,
    status_code=status.HTTP_201_CREATED,
    operation_id="createTask",
)
async def post_task(
    body: TaskCreate, project: VisibleProject, user: CurrentUserDep, session: SessionDep
) -> dict[str, Any]:
    repository = await session.get(Repository, body.repository_id)
    if repository is None or repository.project_id != project.id:
        raise unprocessable("repository_id must be a repository of this project")
    task = await create_task(
        session,
        project=project,
        repository=repository,
        title=body.title,
        description=body.description,
        role=body.role,
        created_by_sub=user.sub,
        created_by_kind=CreatorKind.human,
        actor=user.sub,
    )
    await session.commit()
    return (await task_views(session, [task]))[0]


@router.get("/tasks/{task_id}", response_model=TaskDetail, operation_id="getTask")
async def get_task(task_id: uuid.UUID, user: CurrentUserDep, session: SessionDep) -> dict[str, Any]:
    task = await get_visible_task(session, user, task_id)
    return await task_detail(session, task)


@router.patch("/tasks/{task_id}", response_model=TaskOut, operation_id="updateTask")
async def patch_task(
    task_id: uuid.UUID, body: TaskUpdate, user: CurrentUserDep, session: SessionDep
) -> dict[str, Any]:
    task = await get_visible_task(session, user, task_id, for_update=True)
    try:
        update_task(task, title=body.title, description=body.description, position=body.position)
    except TaskNotEditable as exc:
        raise conflict(str(exc), code="task_not_editable") from exc
    await session.commit()
    return (await task_views(session, [task]))[0]


@router.post("/tasks/{task_id}/transition", response_model=TaskOut, operation_id="transitionTask")
async def post_transition(
    task_id: uuid.UUID, body: TransitionRequest, user: CurrentUserDep, session: SessionDep
) -> dict[str, Any]:
    task: Task = await get_visible_task(session, user, task_id, for_update=True)
    # Only human transitions of SPEC §4.2: InvalidTransition -> 409, FeedbackRequired -> 422.
    await transition(session, task, body.to, Actor.human(user.sub), feedback=body.feedback)
    await session.commit()
    return (await task_views(session, [task]))[0]


@router.get(
    "/tasks/{task_id}/events", response_model=list[TaskEventOut], operation_id="listTaskEvents"
)
async def get_task_events(
    task_id: uuid.UUID, user: CurrentUserDep, session: SessionDep
) -> list[TaskEvent]:
    task = await get_visible_task(session, user, task_id)
    return await task_events(session, task)
