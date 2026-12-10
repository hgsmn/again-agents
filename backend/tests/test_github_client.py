"""GitHub App client (SPEC §7.2) against respx, and the fake client."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta

import httpx
import jwt
import pytest
import respx
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from app.config import Settings
from app.github.app_client import GitHubAppClient, normalize_private_key
from app.github.factory import build_github_client
from app.github.fake import FakeGitHubClient
from app.github.ports import GitHubError, has_write_access

API = "https://ghe.example.org/api/v3"
REPO = "org/repo"


class Clock:
    def __init__(self) -> None:
        # Wall clock: GitHub (and PyJWT here) reject application JWTs issued in the future.
        self.now = datetime.now(UTC).replace(microsecond=0)

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture(scope="module")
def rsa_keys() -> tuple[str, rsa.RSAPublicKey]:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()
    return pem, key.public_key()


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
async def client(
    rsa_keys: tuple[str, rsa.RSAPublicKey], clock: Clock
) -> AsyncIterator[GitHubAppClient]:
    c = GitHubAppClient(app_id="4242", private_key=rsa_keys[0], api_url=API + "/", clock=clock)
    yield c
    await c.aclose()


def token_response(token: str, expires_at: datetime) -> httpx.Response:
    return httpx.Response(201, json={"token": token, "expires_at": expires_at.isoformat()})


def mock_installation(router: respx.Router, clock: Clock) -> tuple[respx.Route, respx.Route]:
    inst = router.get(f"{API}/repos/{REPO}/installation").respond(200, json={"id": 77})
    tokens = router.post(f"{API}/app/installations/77/access_tokens").mock(
        side_effect=[
            token_response("tok-1", clock.now + timedelta(hours=1)),
            token_response("tok-2", clock.now + timedelta(hours=2)),
        ]
    )
    return inst, tokens


# --- Authentication -----------------------------------------------------------------------------


def test_app_jwt_is_signed_rs256(
    client: GitHubAppClient, rsa_keys: tuple[str, rsa.RSAPublicKey], clock: Clock
) -> None:
    token = client.app_jwt()
    assert jwt.get_unverified_header(token)["alg"] == "RS256"
    claims = jwt.decode(token, rsa_keys[1], algorithms=["RS256"], options={"verify_exp": False})
    assert claims["iss"] == "4242"
    now = int(clock.now.timestamp())
    assert claims["iat"] < now and now < claims["exp"] <= now + 600


def test_private_key_with_escaped_newlines(rsa_keys: tuple[str, rsa.RSAPublicKey]) -> None:
    escaped = rsa_keys[0].replace("\n", "\\n")
    assert normalize_private_key(escaped) == rsa_keys[0].strip()


async def test_installation_token_cached_then_renewed(
    client: GitHubAppClient, clock: Clock, rsa_keys: tuple[str, rsa.RSAPublicKey]
) -> None:
    with respx.mock(assert_all_called=True) as router:
        inst, tokens = mock_installation(router, clock)
        comments = router.post(f"{API}/repos/{REPO}/issues/3/comments").respond(201, json={})

        await client.create_comment(REPO, 3, "one")
        await client.create_comment(REPO, 3, "two")
        assert tokens.call_count == 1 and inst.call_count == 1
        # Installation endpoints use the application JWT, repository calls the installation token.
        app_auth = tokens.calls[0].request.headers["Authorization"].removeprefix("Bearer ")
        assert (
            jwt.decode(app_auth, rsa_keys[1], algorithms=["RS256"], options={"verify_exp": False})[
                "iss"
            ]
            == "4242"
        )
        assert all(c.request.headers["Authorization"] == "Bearer tok-1" for c in comments.calls)
        assert comments.calls[0].request.headers["X-GitHub-Api-Version"] == "2022-11-28"

        # Still valid 54 minutes later (more than 5 minutes left).
        clock.now += timedelta(minutes=54)
        await client.create_comment(REPO, 3, "three")
        assert tokens.call_count == 1

        # Less than 5 minutes before expiry: renewed.
        clock.now += timedelta(minutes=2)
        await client.create_comment(REPO, 3, "four")
        assert tokens.call_count == 2 and inst.call_count == 1
        assert comments.calls[-1].request.headers["Authorization"] == "Bearer tok-2"


async def test_401_forgets_cached_token(client: GitHubAppClient, clock: Clock) -> None:
    with respx.mock() as router:
        _, tokens = mock_installation(router, clock)
        router.post(f"{API}/repos/{REPO}/issues/3/comments").mock(
            side_effect=[
                httpx.Response(401, json={"message": "Bad credentials"}),
                httpx.Response(201, json={}),
            ]
        )
        with pytest.raises(GitHubError) as err:
            await client.create_comment(REPO, 3, "x")
        assert err.value.status == 401 and err.value.retryable
        await client.create_comment(REPO, 3, "x")
        assert tokens.call_count == 2


# --- Endpoints ----------------------------------------------------------------------------------


async def test_endpoints(client: GitHubAppClient, clock: Clock) -> None:
    with respx.mock(assert_all_called=True) as router:
        mock_installation(router, clock)
        perm = router.get(f"{API}/repos/{REPO}/collaborators/alice/permission").respond(
            200, json={"permission": "write", "role_name": "write"}
        )
        unknown = router.get(f"{API}/repos/{REPO}/collaborators/bob/permission").respond(404)
        add = router.post(f"{API}/repos/{REPO}/issues/5/labels").respond(200, json=[])
        remove = router.delete(f"{API}/repos/{REPO}/issues/5/labels/agent%3Arunning").respond(
            200, json=[]
        )
        absent = router.delete(f"{API}/repos/{REPO}/issues/5/labels/agent%3Areview").respond(
            404, json={"message": "Label does not exist"}
        )
        router.get(f"{API}/repos/{REPO}").respond(
            200, json={"id": 123, "full_name": "Org/Repo", "default_branch": "trunk"}
        )

        assert await client.get_permission(REPO, "alice") == "write"
        assert await client.get_permission(REPO, "bob") == "none"
        assert perm.called and unknown.called
        await client.add_labels(REPO, 5, ["agent:review"])
        assert json.loads(add.calls[0].request.content) == {"labels": ["agent:review"]}
        await client.remove_label(REPO, 5, "agent:running")
        await client.remove_label(REPO, 5, "agent:review")  # absent label: not an error
        assert remove.called and absent.called
        repo = await client.get_repo(REPO)
        assert (repo.id, repo.full_name, repo.default_branch) == (123, "Org/Repo", "trunk")


@pytest.mark.parametrize(
    ("status", "headers", "retryable"),
    [
        (500, {}, True),
        (502, {}, True),
        (429, {}, True),
        (403, {"X-RateLimit-Remaining": "0"}, True),  # primary rate limit
        (403, {"Retry-After": "60"}, True),  # secondary rate limit
        (403, {}, False),  # missing permission
        (404, {}, False),
        (422, {}, False),
    ],
)
async def test_error_classification(
    client: GitHubAppClient, clock: Clock, status: int, headers: dict[str, str], retryable: bool
) -> None:
    with respx.mock() as router:
        mock_installation(router, clock)
        router.post(f"{API}/repos/{REPO}/issues/5/labels").respond(
            status, json={"message": "nope"}, headers=headers
        )
        with pytest.raises(GitHubError) as err:
            await client.add_labels(REPO, 5, ["x"])
    assert err.value.status == status and err.value.retryable is retryable
    assert "nope" in str(err.value)


async def test_network_error_is_retryable(client: GitHubAppClient, clock: Clock) -> None:
    with respx.mock() as router:
        mock_installation(router, clock)
        router.post(f"{API}/repos/{REPO}/issues/5/comments").mock(
            side_effect=httpx.ConnectError("boom")
        )
        with pytest.raises(GitHubError) as err:
            await client.create_comment(REPO, 5, "x")
    assert err.value.retryable and err.value.status is None


@pytest.mark.parametrize(
    "repo", ["org/repo/../x", "org", "org/re po", "../repo", "org/.", "./repo", "org/.."]
)
async def test_invalid_repo_rejected_without_call(client: GitHubAppClient, repo: str) -> None:
    with respx.mock() as router:
        with pytest.raises(GitHubError) as err:
            await client.create_comment(repo, 1, "x")
        assert not router.calls
    assert not err.value.retryable


async def test_invalid_login_rejected(client: GitHubAppClient) -> None:
    with respx.mock() as router, pytest.raises(GitHubError):
        await client.get_permission(REPO, "a/../b")
    assert not router.calls


# --- Fake and factory ---------------------------------------------------------------------------


async def test_fake_client() -> None:
    fake = FakeGitHubClient()
    fake.set_permission(REPO, "Alice", "admin")
    assert await fake.get_permission(REPO, "alice") == "admin"
    assert await fake.get_permission(REPO, "bob") == "none"
    assert has_write_access("admin") and has_write_access("write")
    assert not has_write_access("read") and not has_write_access("none")
    await fake.add_labels(REPO, 1, ["agent:running"])
    await fake.remove_label(REPO, 1, "agent:running")
    await fake.remove_label(REPO, 1, "agent:running")
    await fake.add_labels(REPO, 1, ["agent:review"])
    await fake.create_comment(REPO, 1, "hello")
    assert fake.labels_of(REPO, 1) == {"agent:review"}
    assert fake.comments_on(REPO, 1) == ["hello"]
    fake.add_repo("Org/Repo", 9)
    assert (await fake.get_repo(REPO)).id == 9
    with pytest.raises(GitHubError) as err:
        await fake.get_repo("org/other")
    assert err.value.status == 404
    fake.fail_next()
    with pytest.raises(GitHubError):
        await fake.create_comment(REPO, 1, "fails")
    await fake.create_comment(REPO, 1, "works")


async def test_factory(rsa_keys: tuple[str, rsa.RSAPublicKey]) -> None:
    assert isinstance(build_github_client(Settings(env="test")), FakeGitHubClient)
    with pytest.raises(ValueError, match="GITHUB_APP_ID"):
        build_github_client(Settings(env="test", github_mode="app"))
    real = build_github_client(
        Settings(
            env="test", github_mode="app", github_app_id="1", github_app_private_key=rsa_keys[0]
        )
    )
    assert isinstance(real, GitHubAppClient)
    await real.aclose()
