"""LiteLLM admin adapter (respx, no network)."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator

import httpx
import pytest
import respx
from pydantic import SecretStr

from app.provisioning.litellm import HttpLiteLLMAdmin
from app.provisioning.ports import ProvisioningError

BASE = "https://litellm-admin.test"
MASTER = SecretStr("sk-master-test")


@pytest.fixture
async def admin() -> AsyncIterator[HttpLiteLLMAdmin]:
    client = HttpLiteLLMAdmin(BASE + "/", MASTER)
    yield client
    await client.aclose()


async def ensure(admin: HttpLiteLLMAdmin) -> SecretStr:
    return await admin.ensure_project_key(alias="proj-1", models=["default"], max_budget=100)


@respx.mock
async def test_generates_key_with_alias_budget_and_master_key(admin: HttpLiteLLMAdmin) -> None:
    generate = respx.post(f"{BASE}/key/generate").respond(200, json={"key": "sk-project"})
    info = respx.post(f"{BASE}/key/info").respond(200, json={"info": {"key_alias": "proj-1"}})
    key = await ensure(admin)
    assert key.get_secret_value() == "sk-project"
    request = generate.calls.last.request
    assert request.headers["Authorization"] == "Bearer sk-master-test"
    body = json.loads(request.content)
    assert body["key_alias"] == "proj-1"
    assert body["models"] == ["default"]
    assert body["max_budget"] == 100
    assert json.loads(info.calls.last.request.content) == {"key": "sk-project"}


@respx.mock
async def test_existing_alias_is_reissued(admin: HttpLiteLLMAdmin) -> None:
    generate = respx.post(f"{BASE}/key/generate").mock(
        side_effect=[
            httpx.Response(
                400, json={"error": {"message": "Key with alias proj-1 already exists"}}
            ),
            httpx.Response(200, json={"key": "sk-new"}),
        ]
    )
    delete = respx.post(f"{BASE}/key/delete").respond(200, json={"deleted_keys": ["x"]})
    respx.post(f"{BASE}/key/info").respond(200, json={"info": {"key_alias": "proj-1"}})
    assert (await ensure(admin)).get_secret_value() == "sk-new"
    assert generate.call_count == 2
    assert json.loads(delete.calls.last.request.content) == {"key_aliases": ["proj-1"]}


@pytest.mark.parametrize(
    ("response", "message"),
    [
        (httpx.Response(500, text="boom"), "/key/generate returned 500"),
        (httpx.Response(401, json={}), "/key/generate returned 401"),
        (httpx.Response(200, json={"nope": 1}), "returned no key"),
        (httpx.Response(200, text="not json"), "returned no key"),
    ],
)
@respx.mock
async def test_errors_are_provisioning_errors(
    admin: HttpLiteLLMAdmin, response: httpx.Response, message: str
) -> None:
    respx.post(f"{BASE}/key/generate").mock(return_value=response)
    with pytest.raises(ProvisioningError, match=message) as exc:
        await ensure(admin)
    assert "sk-master-test" not in str(exc.value)


@respx.mock
async def test_unreachable_admin_api(admin: HttpLiteLLMAdmin) -> None:
    respx.post(f"{BASE}/key/generate").mock(side_effect=httpx.ConnectError("refused"))
    with pytest.raises(ProvisioningError, match="unreachable"):
        await ensure(admin)


@respx.mock
async def test_key_for_another_alias_is_rejected(admin: HttpLiteLLMAdmin) -> None:
    respx.post(f"{BASE}/key/generate").respond(200, json={"key": "sk-project"})
    respx.post(f"{BASE}/key/info").respond(200, json={"info": {"key_alias": "other"}})
    with pytest.raises(ProvisioningError, match="another alias") as exc:
        await ensure(admin)
    assert "sk-project" not in str(exc.value)
