import time
from collections.abc import AsyncIterator

import httpx
import pytest
import respx
from fastapi import FastAPI

from app.auth.dependencies import CurrentUserDep
from app.auth.jwks import JwksCache
from app.auth.tokens import InvalidToken, get_claim, user_from_claims, validate_token
from app.config import Settings
from tests.jwt_helpers import AUDIENCE, ISSUER, FakeIdp, SigningKey


@pytest.fixture
def settings() -> Settings:
    return Settings(auth_mode="oidc", oidc_issuer=ISSUER, oidc_audience=AUDIENCE, database_url=None)


@pytest.fixture
def key1() -> SigningKey:
    return SigningKey(kid="kid-1")


@pytest.fixture
def router() -> AsyncIterator[respx.MockRouter]:
    with respx.mock(assert_all_mocked=True, assert_all_called=False) as r:
        yield r


@pytest.fixture
def idp(router: respx.MockRouter, key1: SigningKey) -> FakeIdp:
    return FakeIdp(router, [key1])


@pytest.fixture
async def jwks() -> AsyncIterator[JwksCache]:
    cache = JwksCache(ISSUER)
    yield cache
    await cache.aclose()


async def test_valid_token(
    settings: Settings, idp: FakeIdp, key1: SigningKey, jwks: JwksCache
) -> None:
    token = key1.sign(
        sub="u-42",
        name="Alice Martin",
        groups=["/equipe-a", "equipe-b"],
        realm_access={"roles": ["offline_access", "agents-platform-admin"]},
    )
    user = await validate_token(token, settings, jwks)
    assert user.sub == "u-42"
    assert user.name == "Alice Martin"
    assert user.groups == frozenset({"equipe-a", "equipe-b"})
    assert user.is_platform_admin


async def test_jwks_is_cached(
    settings: Settings, idp: FakeIdp, key1: SigningKey, jwks: JwksCache
) -> None:
    for _ in range(3):
        await validate_token(key1.sign(), settings, jwks)
    assert idp.jwks.call_count == 1
    assert idp.discovery.call_count == 1


async def test_jwks_cache_expires(settings: Settings, idp: FakeIdp, key1: SigningKey) -> None:
    now = [1000.0]
    cache = JwksCache(ISSUER, clock=lambda: now[0])
    await validate_token(key1.sign(), settings, cache)
    now[0] += 601
    await validate_token(key1.sign(), settings, cache)
    assert idp.jwks.call_count == 2
    await cache.aclose()


async def test_expired_token(
    settings: Settings, idp: FakeIdp, key1: SigningKey, jwks: JwksCache
) -> None:
    token = key1.sign(exp=int(time.time()) - 120)
    with pytest.raises(InvalidToken, match="ExpiredSignature"):
        await validate_token(token, settings, jwks)


async def test_expiry_leeway_30s(
    settings: Settings, idp: FakeIdp, key1: SigningKey, jwks: JwksCache
) -> None:
    token = key1.sign(exp=int(time.time()) - 10)
    assert (await validate_token(token, settings, jwks)).sub == "user-1"


async def test_wrong_audience(
    settings: Settings, idp: FakeIdp, key1: SigningKey, jwks: JwksCache
) -> None:
    with pytest.raises(InvalidToken, match="InvalidAudience"):
        await validate_token(key1.sign(aud="another-app"), settings, jwks)


async def test_audience_list_containing_ours(
    settings: Settings, idp: FakeIdp, key1: SigningKey, jwks: JwksCache
) -> None:
    token = key1.sign(aud=["account", AUDIENCE])
    assert (await validate_token(token, settings, jwks)).sub == "user-1"


async def test_wrong_issuer(
    settings: Settings, idp: FakeIdp, key1: SigningKey, jwks: JwksCache
) -> None:
    with pytest.raises(InvalidToken, match="InvalidIssuer"):
        await validate_token(key1.sign(iss="https://evil.test"), settings, jwks)


async def test_bad_signature(settings: Settings, idp: FakeIdp, jwks: JwksCache) -> None:
    forged = SigningKey(kid="kid-1")  # same kid, different key
    with pytest.raises(InvalidToken, match="InvalidSignature"):
        await validate_token(forged.sign(), settings, jwks)


async def test_alg_none_rejected(settings: Settings, idp: FakeIdp, jwks: JwksCache) -> None:
    import jwt as pyjwt

    token = pyjwt.encode(
        {"iss": ISSUER, "aud": AUDIENCE, "sub": "x", "exp": int(time.time()) + 60},
        key=None,
        algorithm="none",
        headers={"kid": "kid-1"},
    )
    with pytest.raises(InvalidToken, match="unsupported algorithm"):
        await validate_token(token, settings, jwks)


async def test_unknown_kid(
    settings: Settings, idp: FakeIdp, key1: SigningKey, jwks: JwksCache
) -> None:
    await validate_token(key1.sign(), settings, jwks)
    stranger = SigningKey(kid="kid-unknown")
    with pytest.raises(InvalidToken, match="unknown kid"):
        await validate_token(stranger.sign(), settings, jwks)
    assert idp.jwks.call_count == 2  # one forced reload
    # A second unknown kid right after does not trigger another reload (throttled).
    with pytest.raises(InvalidToken, match="unknown kid"):
        await validate_token(SigningKey(kid="kid-other").sign(), settings, jwks)
    assert idp.jwks.call_count == 2


async def test_key_rotation(
    settings: Settings, idp: FakeIdp, key1: SigningKey, jwks: JwksCache
) -> None:
    await validate_token(key1.sign(), settings, jwks)
    key2 = SigningKey(kid="kid-2")
    idp.keys = [key1, key2]  # the IdP publishes a new key
    user = await validate_token(key2.sign(sub="rotated"), settings, jwks)
    assert user.sub == "rotated"
    assert idp.jwks.call_count == 2


async def test_jwks_unreachable(settings: Settings, router: respx.MockRouter) -> None:
    router.get(f"{ISSUER}/.well-known/openid-configuration").mock(return_value=httpx.Response(503))
    cache = JwksCache(ISSUER)
    with pytest.raises(InvalidToken, match="cannot fetch JWKS"):
        await validate_token(SigningKey(kid="k").sign(), settings, cache)
    await cache.aclose()


@pytest.mark.parametrize(
    ("groups", "expected"),
    [
        (["/equipe-a"], {"equipe-a"}),
        (["equipe-a"], {"equipe-a"}),
        (["/equipe-a", "equipe-a", "/parent/child"], {"equipe-a", "parent/child"}),
        ([], set()),
        (None, set()),
        ("equipe-solo", {"equipe-solo"}),
    ],
)
def test_groups_with_and_without_slash(
    settings: Settings, groups: object, expected: set[str]
) -> None:
    claims = {"sub": "u", "groups": groups}
    assert user_from_claims(claims, settings).groups == expected


def test_nested_claims_and_custom_claim_names() -> None:
    custom = Settings(
        auth_mode="oidc",
        oidc_groups_claim="org.teams",
        oidc_roles_claim="resource_access.agents.roles",
        platform_admin_role="boss",
    )
    claims = {
        "sub": "u",
        "org": {"teams": ["/t1"]},
        "resource_access": {"agents": {"roles": ["boss"]}},
        "realm_access": {"roles": ["agents-platform-admin"]},
    }
    user = user_from_claims(claims, custom)
    assert user.groups == {"t1"}
    assert user.is_platform_admin
    assert get_claim(claims, "realm_access.roles") == ["agents-platform-admin"]
    assert get_claim(claims, "realm_access.missing") is None
    assert get_claim(claims, "sub.deeper") is None


def test_not_admin_without_role(settings: Settings) -> None:
    user = user_from_claims({"sub": "u", "realm_access": {"roles": ["user"]}}, settings)
    assert not user.is_platform_admin


def test_name_falls_back_to_preferred_username(settings: Settings) -> None:
    assert user_from_claims({"sub": "u", "preferred_username": "bob"}, settings).name == "bob"
    assert user_from_claims({"sub": "u"}, settings).name == "u"


# --- dependency: 401 with WWW-Authenticate -------------------------------------------------


def _app(settings: Settings, jwks: JwksCache) -> FastAPI:
    app = FastAPI()
    app.state.settings = settings
    app.state.jwks = jwks

    @app.get("/api/whoami")
    async def whoami(user: CurrentUserDep) -> dict[str, str]:
        return {"sub": user.sub}

    return app


async def _get(app: FastAPI, headers: dict[str, str]) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        return await client.get("/api/whoami", headers=headers)


async def test_dependency_accepts_valid_token(
    settings: Settings, idp: FakeIdp, key1: SigningKey, jwks: JwksCache
) -> None:
    response = await _get(_app(settings, jwks), {"Authorization": f"Bearer {key1.sign()}"})
    assert response.status_code == 200
    assert response.json() == {"sub": "user-1"}


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Authorization": "Basic abc"},
        {"Authorization": "Bearer "},
        {"Authorization": "Bearer x.y.z"},
    ],
)
async def test_dependency_rejects_with_401(
    settings: Settings, idp: FakeIdp, jwks: JwksCache, headers: dict[str, str]
) -> None:
    response = await _get(_app(settings, jwks), headers)
    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"


async def test_dependency_rejects_expired_with_401(
    settings: Settings, idp: FakeIdp, key1: SigningKey, jwks: JwksCache
) -> None:
    token = key1.sign(exp=int(time.time()) - 120)
    response = await _get(_app(settings, jwks), {"Authorization": f"Bearer {token}"})
    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"


async def test_idp_outage_keeps_previous_keys(
    settings: Settings, idp: FakeIdp, key1: SigningKey
) -> None:
    now = [1000.0]
    cache = JwksCache(ISSUER, clock=lambda: now[0])
    await validate_token(key1.sign(), settings, cache)
    idp.jwks.mock(return_value=httpx.Response(503))
    now[0] += 601  # cache expired, IdP down
    assert (await validate_token(key1.sign(), settings, cache)).sub == "user-1"
    calls = idp.jwks.call_count
    await validate_token(key1.sign(), settings, cache)  # within retry delay: no new call
    assert idp.jwks.call_count == calls
    await cache.aclose()


async def test_rotation_after_unknown_kid_window(
    settings: Settings, idp: FakeIdp, key1: SigningKey
) -> None:
    now = [1000.0]
    cache = JwksCache(ISSUER, clock=lambda: now[0])
    key2 = SigningKey(kid="kid-2")
    with pytest.raises(InvalidToken, match="unknown kid"):
        await validate_token(key2.sign(), settings, cache)
    idp.keys = [key1, key2]
    with pytest.raises(InvalidToken, match="unknown kid"):
        await validate_token(key2.sign(), settings, cache)  # throttled
    now[0] += 31
    assert (await validate_token(key2.sign(), settings, cache)).sub == "user-1"
    await cache.aclose()


async def test_symmetric_keys_are_ignored(settings: Settings, router: respx.MockRouter) -> None:
    import jwt as pyjwt

    router.get(f"{ISSUER}/.well-known/openid-configuration").mock(
        return_value=httpx.Response(200, json={"jwks_uri": f"{ISSUER}/certs"})
    )
    router.get(f"{ISSUER}/certs").mock(
        return_value=httpx.Response(
            200, json={"keys": [{"kty": "oct", "kid": "hs", "k": "c2VjcmV0", "alg": "HS256"}]}
        )
    )
    token = pyjwt.encode(
        {"iss": ISSUER, "aud": AUDIENCE, "sub": "x", "exp": int(time.time()) + 60},
        "s" * 32,
        algorithm="HS256",
        headers={"kid": "hs"},
    )
    cache = JwksCache(ISSUER)
    with pytest.raises(InvalidToken):
        await validate_token(token, settings, cache)
    await cache.aclose()
