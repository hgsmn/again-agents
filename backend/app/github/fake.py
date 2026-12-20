"""In-memory GitHub client, used by default in dev and tests (D12)."""

from __future__ import annotations

from dataclasses import dataclass, field

from app.github.ports import GitHubError, GitHubRepo, check_login, check_repo

FAKE_INSTALLATION_ID = 1


@dataclass
class FakeComment:
    repo: str
    issue_number: int
    body: str


@dataclass
class FakeGitHubClient:
    # (repo, login) -> permission; unknown pairs are `none`.
    permissions: dict[tuple[str, str], str] = field(default_factory=dict)
    repos: dict[str, GitHubRepo] = field(default_factory=dict)
    labels: dict[tuple[str, int], set[str]] = field(default_factory=dict)
    comments: list[FakeComment] = field(default_factory=list)
    # Calls in order, for assertions: (method, repo, issue_number, value).
    calls: list[tuple[str, str, int | None, str]] = field(default_factory=list)
    # repo (lowercase) -> installation id (add_repo sets FAKE_INSTALLATION_ID).
    installations: dict[str, int] = field(default_factory=dict)
    _failures: list[GitHubError] = field(default_factory=list)

    # --- test helpers -------------------------------------------------------------------------

    def set_permission(self, repo: str, login: str, permission: str) -> None:
        self.permissions[(repo.lower(), login.lower())] = permission

    def add_repo(self, full_name: str, repo_id: int, default_branch: str = "main") -> GitHubRepo:
        repo = GitHubRepo(id=repo_id, full_name=full_name, default_branch=default_branch)
        self.repos[full_name.lower()] = repo
        self.installations.setdefault(full_name.lower(), FAKE_INSTALLATION_ID)
        return repo

    def fail_next(self, count: int = 1, *, retryable: bool = True, status: int = 502) -> None:
        """The next `count` write calls raise `GitHubError`."""
        self._failures.extend(
            GitHubError("fake GitHub failure", status=status, retryable=retryable)
            for _ in range(count)
        )

    def labels_of(self, repo: str, issue_number: int) -> set[str]:
        return set(self.labels.get((repo.lower(), issue_number), set()))

    def comments_on(self, repo: str, issue_number: int) -> list[str]:
        return [
            c.body
            for c in self.comments
            if c.repo.lower() == repo.lower() and c.issue_number == issue_number
        ]

    def _maybe_fail(self) -> None:
        if self._failures:
            raise self._failures.pop(0)

    # --- port ---------------------------------------------------------------------------------

    async def get_permission(self, repo: str, login: str) -> str:
        check_repo(repo)
        check_login(login)
        self.calls.append(("get_permission", repo, None, login))
        return self.permissions.get((repo.lower(), login.lower()), "none")

    async def add_labels(self, repo: str, issue_number: int, labels: list[str]) -> None:
        check_repo(repo)
        self._maybe_fail()
        self.calls.append(("add_labels", repo, issue_number, ",".join(labels)))
        self.labels.setdefault((repo.lower(), issue_number), set()).update(labels)

    async def remove_label(self, repo: str, issue_number: int, label: str) -> None:
        check_repo(repo)
        self._maybe_fail()
        self.calls.append(("remove_label", repo, issue_number, label))
        self.labels.get((repo.lower(), issue_number), set()).discard(label)

    async def create_comment(self, repo: str, issue_number: int, body: str) -> None:
        check_repo(repo)
        self._maybe_fail()
        self.calls.append(("create_comment", repo, issue_number, body))
        self.comments.append(FakeComment(repo, issue_number, body))

    async def get_repo(self, full_name: str) -> GitHubRepo:
        check_repo(full_name)
        repo = self.repos.get(full_name.lower())
        if repo is None:
            raise GitHubError(f"repository {full_name} not found", status=404, retryable=False)
        return repo

    async def get_installation_id(self, full_name: str) -> int:
        check_repo(full_name)
        installation = self.installations.get(full_name.lower())
        if installation is None:
            raise GitHubError(f"no installation for {full_name}", status=404, retryable=False)
        return installation

    async def aclose(self) -> None:
        return None
