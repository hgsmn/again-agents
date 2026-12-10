"""RSA keys, JWKS and signed JWTs for authentication tests (no network: JWKS served by respx)."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Any

import jwt
import respx
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPrivateKey
from httpx import Response

ISSUER = "https://idp.test/realms/test"
AUDIENCE = "agents-platform"
JWKS_URI = f"{ISSUER}/protocol/openid-connect/certs"


@dataclass
class SigningKey:
    kid: str
    private: RSAPrivateKey = field(
        default_factory=lambda: rsa.generate_private_key(public_exponent=65537, key_size=2048)
    )

    def jwk(self) -> dict[str, Any]:
        data: dict[str, Any] = json.loads(
            jwt.algorithms.RSAAlgorithm.to_jwk(self.private.public_key())
        )
        data.update({"kid": self.kid, "use": "sig", "alg": "RS256"})
        return data

    def sign(self, **claims: Any) -> str:
        now = int(time.time())
        payload: dict[str, Any] = {
            "iss": ISSUER,
            "aud": AUDIENCE,
            "sub": "user-1",
            "iat": now,
            "exp": now + 300,
            "preferred_username": "alice",
            "groups": ["/equipe-a"],
        }
        payload.update(claims)
        payload = {k: v for k, v in payload.items() if v is not None}
        return jwt.encode(payload, self.private, algorithm="RS256", headers={"kid": self.kid})


class FakeIdp:
    """Mocks discovery and JWKS endpoints; `keys` can be changed to simulate a rotation."""

    def __init__(self, router: respx.MockRouter, keys: list[SigningKey]) -> None:
        self.keys = keys
        self.discovery = router.get(f"{ISSUER}/.well-known/openid-configuration").mock(
            return_value=Response(200, json={"issuer": ISSUER, "jwks_uri": JWKS_URI})
        )
        self.jwks = router.get(JWKS_URI).mock(side_effect=self._jwks)

    def _jwks(self, request: Any) -> Response:
        return Response(200, json={"keys": [k.jwk() for k in self.keys]})
