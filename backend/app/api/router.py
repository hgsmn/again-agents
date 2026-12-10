"""All `/api` routes."""

from fastapi import APIRouter

from app.api import me, projects, tasks

api_router = APIRouter(prefix="/api")
api_router.include_router(me.router)
api_router.include_router(projects.router)
api_router.include_router(tasks.router)
