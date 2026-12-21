"""`SandboxRuntime` backed by an OpenShell gateway (SPEC §6.1, T29).

Correspondence with the gateway API (openshell.v1.OpenShell, SDK `openshell` 0.1.13), see
docs/DECISIONS.md and docs/OPENSHELL_INTEGRATION.md:

- `create` → `CreateSandbox` in the team workspace: `spec.template.image`, `spec.command`,
  `spec.environment`, `spec.providers`, `spec.policy` (our YAML converted to `SandboxPolicy`),
  `spec.restart_policy = NEVER`, request `labels`. The run timeout is enforced by the reconciler,
  OpenShell has no deadline for a main process.
- `get_state` → `GetSandbox` and `status.phase` (+ `exit_code`), `NOT_FOUND` → `LOST`.
- `delete` → `DeleteSandbox(allow_missing=True)`.
- `list` → `ListSandboxes` with a `key=value,...` label selector, every page.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from app.runtime.openshell_client import (
    OpenShellCallError,
    OpenShellGateway,
    PolicyConversionError,
    policy_to_proto,
    workspace_scope,
)
from app.runtime.ports import SandboxRuntimeError, SandboxSpec, SandboxState

if TYPE_CHECKING:
    from app.config import Settings

logger = logging.getLogger(__name__)

LIST_PAGE_SIZE = 100
MAX_LIST_PAGES = 50

# SandboxPhase names → port states. Non-terminal phases the platform never asks for
# (stopping, unknown while a supervisor reconnects) count as running: the reconciler's timeout
# still applies. Suspension and deletion are never requested by the platform: the sandbox is lost.
_PHASES: dict[str, SandboxState] = {
    "SANDBOX_PHASE_UNSPECIFIED": SandboxState.CREATING,
    "SANDBOX_PHASE_PROVISIONING": SandboxState.CREATING,
    "SANDBOX_PHASE_STARTING": SandboxState.CREATING,
    "SANDBOX_PHASE_READY": SandboxState.RUNNING,
    "SANDBOX_PHASE_UNKNOWN": SandboxState.RUNNING,
    "SANDBOX_PHASE_STOPPING": SandboxState.RUNNING,
    "SANDBOX_PHASE_COMPLETED": SandboxState.SUCCEEDED,
    "SANDBOX_PHASE_ERROR": SandboxState.FAILED,
    "SANDBOX_PHASE_DELETING": SandboxState.LOST,
    "SANDBOX_PHASE_SUSPENDING": SandboxState.LOST,
    "SANDBOX_PHASE_SUSPENDED": SandboxState.LOST,
}


def phase_to_state(phase_name: str, exit_code: int | None) -> SandboxState:
    if phase_name == "SANDBOX_PHASE_STOPPED":
        return SandboxState.SUCCEEDED if exit_code == 0 else SandboxState.FAILED
    return _PHASES.get(phase_name, SandboxState.LOST)


def label_selector(labels: dict[str, str]) -> str:
    return ",".join(f"{key}={value}" for key, value in sorted(labels.items()))


class OpenShellRuntime:
    def __init__(self, gateway: OpenShellGateway, *, delete_timeout: float = 120.0) -> None:
        self.gateway = gateway
        self.delete_timeout = delete_timeout

    @classmethod
    def from_settings(cls, settings: Settings) -> OpenShellRuntime:
        return cls(
            OpenShellGateway.connect(settings),
            delete_timeout=settings.openshell_delete_timeout_seconds,
        )

    def close(self) -> None:
        self.gateway.close()

    def build_request(self, spec: SandboxSpec) -> Any:
        from openshell._proto import openshell_pb2

        try:
            policy = policy_to_proto(spec.policy_yaml)
        except PolicyConversionError as exc:
            raise SandboxRuntimeError(f"invalid sandbox policy: {exc}") from exc
        sandbox_spec = openshell_pb2.SandboxSpec(
            environment=spec.env,
            template=openshell_pb2.SandboxTemplate(image=spec.image),
            policy=policy,
            providers=spec.providers,
            command=spec.command,
            restart_policy=openshell_pb2.SANDBOX_RESTART_POLICY_NEVER,
        )
        return openshell_pb2.CreateSandboxRequest(
            workspace_scope=workspace_scope(spec.workspace),
            spec=sandbox_spec,
            name=spec.name,
            labels=spec.labels,
        )

    async def create(self, spec: SandboxSpec) -> None:
        request = self.build_request(spec)
        try:
            # The spec holds no secret (provider credentials stay in the gateway): keep details.
            await self.gateway.call("create sandbox", "CreateSandbox", request, detail=True)
        except OpenShellCallError as exc:
            raise SandboxRuntimeError(str(exc)) from None

    async def get_state(self, workspace: str, name: str) -> SandboxState:
        from openshell._proto import openshell_pb2

        request = openshell_pb2.GetSandboxRequest(
            workspace_scope=workspace_scope(workspace), name=name
        )
        try:
            response = await self.gateway.call("get sandbox", "GetSandbox", request, detail=True)
        except OpenShellCallError as exc:
            if exc.code == "NOT_FOUND":
                return SandboxState.LOST
            raise SandboxRuntimeError(str(exc)) from None
        status = response.sandbox.status
        exit_code = status.exit_code if status.HasField("exit_code") else None
        return phase_to_state(openshell_pb2.SandboxPhase.Name(status.phase), exit_code)

    async def delete(self, workspace: str, name: str) -> None:
        from openshell._proto import openshell_pb2

        request = openshell_pb2.DeleteSandboxRequest(
            workspace_scope=workspace_scope(workspace), name=name, allow_missing=True
        )
        try:
            await self.gateway.call(
                "delete sandbox",
                "DeleteSandbox",
                request,
                detail=True,
                deadline=self.delete_timeout,
            )
        except OpenShellCallError as exc:
            if exc.code == "NOT_FOUND":
                return
            raise SandboxRuntimeError(str(exc)) from None

    async def list(self, workspace: str, labels: dict[str, str]) -> list[str]:
        from openshell._proto import openshell_pb2

        names: list[str] = []
        token = ""
        for _ in range(MAX_LIST_PAGES):
            request = openshell_pb2.ListSandboxesRequest(
                workspace_scope=workspace_scope(workspace),
                page_size=LIST_PAGE_SIZE,
                page_token=token,
                label_selector=label_selector(labels),
            )
            try:
                response = await self.gateway.call(
                    "list sandboxes", "ListSandboxes", request, detail=True
                )
            except OpenShellCallError as exc:
                raise SandboxRuntimeError(str(exc)) from None
            names.extend(sandbox.metadata.name for sandbox in response.sandboxes)
            token = response.next_page_token
            if not token:
                break
        else:
            logger.warning(
                "sandbox list truncated",
                extra={"workspace": workspace, "pages": MAX_LIST_PAGES},
            )
        return names
