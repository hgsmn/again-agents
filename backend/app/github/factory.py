"""Selection of the GitHub client from the settings."""

from __future__ import annotations

from app.config import Settings
from app.github.app_client import GitHubAppClient
from app.github.fake import FakeGitHubClient
from app.github.ports import GitHubClient


def build_github_client(settings: Settings) -> GitHubClient:
    if settings.github_mode == "fake":
        return FakeGitHubClient()
    if not settings.github_app_id or settings.github_app_private_key is None:
        raise ValueError("GITHUB_MODE=app requires GITHUB_APP_ID and GITHUB_APP_PRIVATE_KEY")
    return GitHubAppClient(
        app_id=settings.github_app_id,
        private_key=settings.github_app_private_key.get_secret_value(),
        api_url=settings.github_api_url,
    )
