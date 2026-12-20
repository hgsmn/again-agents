"""All `/api` routes."""

from fastapi import APIRouter

from app.api import agents, me, memory, projects, tasks, webhooks

api_router = APIRouter(prefix="/api")
api_router.include_router(me.router)
api_router.include_router(projects.router)
api_router.include_router(tasks.router)
api_router.include_router(agents.router)
api_router.include_router(memory.router)
api_router.include_router(webhooks.router)
