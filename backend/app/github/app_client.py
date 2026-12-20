"""GitHub App client over httpx (SPEC §7.2).

Authentication: an application JWT (RS256, `GITHUB_APP_ID` / `GITHUB_APP_PRIVATE_KEY`) is used to
find the installation of a repository and to mint installation tokens; installation tokens are
cached until 5 minutes before they expire.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import quote

import httpx
import jwt

from app.db.base import utcnow
from app.github.ports import GitHubError, GitHubRepo, check_login, check_repo

logger = logging.getLogger(__name__)

TOKEN_REFRESH_MARGIN = timedelta(minutes=5)
APP_JWT_LIFETIME = timedelta(minutes=9)  # GitHub caps it at 10 minutes
APP_JWT_BACKDATE = timedelta(seconds=60)  # tolerate clock drift
API_VERSION = "2022-11-28"
DEFAULT_TIMEOUT = 10.0


@dataclass(frozen=True)
class _InstallationToken:
    token: str
    expires_at: datetime


def normalize_private_key(raw: str) -> str:
    """PEM keys passed through env vars often have literal `\\n` instead of newlines."""
    key = raw.strip()
    if "\\n" in key and "\n" not in key:
        key = key.replace("\\n", "\n")
    return key.strip()


class GitHubAppClient:
    def __init__(
        self,
        *,
        app_id: str,
        private_key: str,
        api_url: str = "https://api.github.com",
        http: httpx.AsyncClient | None = None,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._app_id = app_id
        self._private_key = normalize_private_key(private_key)
        self._api_url = api_url.rstrip("/")
        self._owns_http = http is None
        self._http = http or httpx.AsyncClient(timeout=DEFAULT_TIMEOUT)
        self._clock = clock
        self._installations: dict[str, int] = {}  # repo (lowercase) -> installation id
        self._tokens: dict[int, _InstallationToken] = {}
        self._lock = asyncio.Lock()

    # --- authentication -----------------------------------------------------------------------

    def app_jwt(self) -> str:
        now = self._clock()
        payload = {
            "iat": int((now - APP_JWT_BACKDATE).timestamp()),
            "exp": int((now + APP_JWT_LIFETIME).timestamp()),
            "iss": self._app_id,
        }
        return jwt.encode(payload, self._private_key, algorithm="RS256")

    async def _installation_id(self, repo: str) -> int:
        key = repo.lower()
        if key not in self._installations:
            data = await self._request("GET", f"/repos/{repo}/installation", auth=self.app_jwt())
            self._installations[key] = int(data["id"])
        return self._installations[key]

    async def installation_token(self, repo: str) -> str:
        check_repo(repo)
        async with self._lock:
            installation_id = await self._installation_id(repo)
            cached = self._tokens.get(installation_id)
            if cached is not None and self._clock() < cached.expires_at - TOKEN_REFRESH_MARGIN:
                return cached.token
            data = await self._request(
                "POST",
                f"/app/installations/{installation_id}/access_tokens",
                auth=self.app_jwt(),
            )
            try:
                token = _InstallationToken(
                    token=str(data["token"]),
                    expires_at=datetime.fromisoformat(str(data["expires_at"])),
                )
            except (KeyError, ValueError) as exc:
                raise GitHubError("malformed installation token response") from exc
            self._tokens[installation_id] = token
            logger.info(
                "github installation token refreshed",
                extra={"installation_id": installation_id},
            )
            return token.token

    def _forget_token(self, repo: str) -> None:
        installation_id = self._installations.get(repo.lower())
        if installation_id is not None:
            self._tokens.pop(installation_id, None)

    # --- HTTP ---------------------------------------------------------------------------------

    async def _request(
        self,
        method: str,
        path: str,
        *,
        auth: str,
        json: Any = None,
        allow_404: bool = False,
    ) -> Any:
        headers = {
            "Authorization": f"Bearer {auth}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": API_VERSION,
            "User-Agent": "agents-platform",
        }
        try:
            response = await self._http.request(
                method, self._api_url + path, headers=headers, json=json
            )
        except httpx.HTTPError as exc:
            raise GitHubError(f"{method} {path}: {type(exc).__name__}") from exc
        if allow_404 and response.status_code == 404:
            return None
        if response.status_code >= 400:
            raise _error_for(method, path, response)
        if response.status_code == 204 or not response.content:
            return None
        return response.json()

    async def _repo_request(
        self, method: str, repo: str, path: str, *, json: Any = None, allow_404: bool = False
    ) -> Any:
        check_repo(repo)
        token = await self.installation_token(repo)
        try:
            return await self._request(
                method, f"/repos/{repo}{path}", auth=token, json=json, allow_404=allow_404
            )
        except GitHubError as exc:
            if exc.status == 401:  # revoked token: mint a new one on the next attempt
                self._forget_token(repo)
            raise

    # --- port ---------------------------------------------------------------------------------

    async def get_permission(self, repo: str, login: str) -> str:
        check_login(login)
        data = await self._repo_request(
            "GET", repo, f"/collaborators/{login}/permission", allow_404=True
        )
        if not data:
            return "none"
        return str(data.get("permission") or "none")

    async def add_labels(self, repo: str, issue_number: int, labels: list[str]) -> None:
        await self._repo_request(
            "POST", repo, f"/issues/{int(issue_number)}/labels", json={"labels": labels}
        )

    async def remove_label(self, repo: str, issue_number: int, label: str) -> None:
        await self._repo_request(
            "DELETE",
            repo,
            f"/issues/{int(issue_number)}/labels/{quote(label, safe='')}",
            allow_404=True,
        )

    async def create_comment(self, repo: str, issue_number: int, body: str) -> None:
        await self._repo_request(
            "POST", repo, f"/issues/{int(issue_number)}/comments", json={"body": body}
        )

    async def get_repo(self, full_name: str) -> GitHubRepo:
        data = await self._repo_request("GET", full_name, "")
        return GitHubRepo(
            id=int(data["id"]),
            full_name=str(data["full_name"]),
            default_branch=str(data.get("default_branch") or "main"),
        )

    async def get_installation_id(self, full_name: str) -> int:
        check_repo(full_name)
        async with self._lock:
            return await self._installation_id(full_name)

    async def aclose(self) -> None:
        if self._owns_http:
            await self._http.aclose()


def _error_for(method: str, path: str, response: httpx.Response) -> GitHubError:
    status = response.status_code
    # 401: token expired/revoked; 429 and rate-limited 403: retry later; 408/5xx: transient.
    # Any other 403 is a missing permission: retrying cannot help.
    rate_limited = status == 403 and (
        response.headers.get("x-ratelimit-remaining") == "0" or "retry-after" in response.headers
    )
    retryable = status in (401, 408, 429) or rate_limited or status >= 500
    # Never log the response body wholesale: keep the GitHub message only, truncated.
    message = ""
    try:
        body = response.json()
        if isinstance(body, dict):
            message = str(body.get("message", ""))[:200]
    except ValueError:
        pass
    return GitHubError(
        f"{method} {path}: HTTP {status} {message}".rstrip(), status=status, retryable=retryable
    )
