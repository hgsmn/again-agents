"""Sandbox runtime port (SPEC §6.1)."""

from __future__ import annotations

from enum import StrEnum
from typing import Protocol

from pydantic import BaseModel, Field


class SandboxSpec(BaseModel):
    name: str  # sandbox_name
    workspace: str  # OpenShell workspace of the team
    image: str
    command: list[str]
    env: dict[str, str] = Field(default_factory=dict)  # NON-secret values only
    providers: list[str] = Field(default_factory=list)  # OpenShell providers to attach
    policy_yaml: str
    labels: dict[str, str] = Field(default_factory=dict)  # task-id, project-id, run-id
    timeout_seconds: int


class SandboxState(StrEnum):
    CREATING = "creating"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    LOST = "lost"


TERMINAL_STATES = frozenset({SandboxState.SUCCEEDED, SandboxState.FAILED, SandboxState.LOST})


class SandboxRuntimeError(Exception):
    """A runtime call failed (network, gateway, invalid spec...). Callers log and retry later."""


class SandboxRuntime(Protocol):
    async def create(self, spec: SandboxSpec) -> None:
        """Create and start a sandbox. Raises `SandboxRuntimeError` on failure."""
        ...

    async def get_state(self, workspace: str, name: str) -> SandboxState:
        """Current state; an unknown sandbox is `LOST`."""
        ...

    async def delete(self, workspace: str, name: str) -> None:
        """Delete a sandbox; idempotent (deleting an unknown sandbox is not an error)."""
        ...

    async def list(self, workspace: str, labels: dict[str, str]) -> list[str]:
        """Names of the sandboxes of the workspace carrying all the given labels."""
        ...
