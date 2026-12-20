"""In-memory admin ports for dev and tests (D12)."""

from __future__ import annotations

import secrets
from dataclasses import dataclass, field

from pydantic import SecretStr

from app.db.models import Project
from app.provisioning.ports import ProviderSpec, ProvisioningError


@dataclass
class FakeOpenShellAdmin:
    workspaces: set[str] = field(default_factory=set)
    providers: dict[tuple[str, str], ProviderSpec] = field(default_factory=dict)
    calls: list[tuple[str, str]] = field(default_factory=list)
    fail_on: set[str] = field(default_factory=set)  # method names that raise

    def _maybe_fail(self, method: str) -> None:
        if method in self.fail_on:
            raise ProvisioningError(f"OpenShell {method} failed (fake)")

    async def ensure_workspace(self, workspace: str) -> None:
        self._maybe_fail("ensure_workspace")
        self.calls.append(("ensure_workspace", workspace))
        self.workspaces.add(workspace)

    async def provider_exists(self, workspace: str, name: str) -> bool:
        return (workspace, name) in self.providers

    async def ensure_provider(self, workspace: str, spec: ProviderSpec) -> None:
        self._maybe_fail("ensure_provider")
        self.calls.append(("ensure_provider", spec.name))
        self.providers[(workspace, spec.name)] = spec


@dataclass
class FakeLiteLLMAdmin:
    keys: dict[str, SecretStr] = field(default_factory=dict)  # alias -> current key
    budgets: dict[str, float] = field(default_factory=dict)
    models: dict[str, list[str]] = field(default_factory=dict)
    generated: int = 0
    fail: bool = False

    async def ensure_project_key(
        self, *, alias: str, models: list[str], max_budget: float
    ) -> SecretStr:
        if self.fail:
            raise ProvisioningError("LiteLLM key generation failed (fake)")
        self.generated += 1
        key = SecretStr("sk-fake-" + secrets.token_urlsafe(16))
        self.keys[alias] = key
        self.budgets[alias] = max_budget
        self.models[alias] = list(models)
        return key


@dataclass
class FakeMCPoralAdmin:
    tokens: dict[str, SecretStr] = field(default_factory=dict)
    fail: bool = False

    async def ensure_project_token(self, project: Project) -> SecretStr:
        if self.fail:
            raise ProvisioningError("MCPoral token failed (fake)")
        token = SecretStr("mcp-fake-" + secrets.token_urlsafe(16))
        self.tokens[str(project.id)] = token
        return token
