import httpx
import pytest
from fastapi import FastAPI
from pydantic import BaseModel

from app.api.errors import conflict, install_error_handlers
from app.db.models import TaskStatus
from app.domain.tasks import Actor, FeedbackRequired, InvalidTransition


class Body(BaseModel):
    count: int


@pytest.fixture
async def client() -> httpx.AsyncClient:
    app = FastAPI()
    install_error_handlers(app)

    @app.get("/transition")
    async def transition() -> None:
        raise InvalidTransition(TaskStatus.done, TaskStatus.todo, Actor.human("u"))

    @app.get("/feedback")
    async def feedback() -> None:
        raise FeedbackRequired("feedback is required")

    @app.get("/conflict")
    async def dup() -> None:
        raise conflict("slug already used")

    @app.post("/validate")
    async def validate(body: Body) -> None:
        return None

    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


@pytest.mark.parametrize(
    ("method", "path", "status", "code"),
    [
        ("GET", "/transition", 409, "invalid_transition"),
        ("GET", "/feedback", 422, "feedback_required"),
        ("GET", "/conflict", 409, "conflict"),
        ("POST", "/validate", 422, "validation_error"),
        ("GET", "/missing", 404, "not_found"),
    ],
)
async def test_error_format(
    client: httpx.AsyncClient, method: str, path: str, status: int, code: str
) -> None:
    response = await client.request(method, path, json={"count": "x"})
    assert response.status_code == status
    body = response.json()
    assert set(body) == {"error"}
    assert body["error"]["code"] == code
    assert isinstance(body["error"]["message"], str) and body["error"]["message"]
