"""GitHub client port (SPEC §7.2)."""

from __future__ import annotations

import re
from typing import Literal, Protocol

from pydantic import BaseModel

Permission = Literal["admin", "maintain", "write", "triage", "read", "none"]

# Permissions allowed to trigger an agent through a label (D11).
WRITE_PERMISSIONS: frozenset[str] = frozenset({"admin", "maintain", "write"})

_REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
_LOGIN_RE = re.compile(r"^[A-Za-z0-9-]+(\[bot\])?$")


class GitHubRepo(BaseModel):
    id: int
    full_name: str
    default_branch: str = "main"


class GitHubError(Exception):
    """A GitHub call failed.

    `retryable` is False when retrying cannot help (validation error, unknown resource...).
    """

    def __init__(self, message: str, *, status: int | None = None, retryable: bool = True) -> None:
        super().__init__(message)
        self.status = status
        self.retryable = retryable


def check_repo(full_name: str) -> str:
    """Reject anything that is not `owner/name` (the value ends up in URL paths)."""
    if not _REPO_RE.fullmatch(full_name) or any(
        part.strip(".") == "" for part in full_name.split("/")
    ):
        raise GitHubError(f"invalid repository name: {full_name!r}", retryable=False)
    return full_name


def check_login(login: str) -> str:
    if not _LOGIN_RE.fullmatch(login):
        raise GitHubError(f"invalid GitHub login: {login!r}", retryable=False)
    return login


def has_write_access(permission: str) -> bool:
    return permission in WRITE_PERMISSIONS


class GitHubClient(Protocol):
    async def get_permission(self, repo: str, login: str) -> str:
        """Permission of `login` on `repo` (`admin`, `write`, `read`, `none`...)."""
        ...

    async def add_labels(self, repo: str, issue_number: int, labels: list[str]) -> None: ...

    async def remove_label(self, repo: str, issue_number: int, label: str) -> None:
        """Idempotent: removing a label the issue does not carry is not an error."""
        ...

    async def create_comment(self, repo: str, issue_number: int, body: str) -> None: ...

    async def get_repo(self, full_name: str) -> GitHubRepo:
        """Repository metadata (`github_repo_id`). Raises `GitHubError` (status 404) if unknown."""
        ...

    async def get_installation_id(self, full_name: str) -> int:
        """Id of the GitHub App installation covering `full_name` (GitHubError 404 if none)."""
        ...

    async def aclose(self) -> None: ...
