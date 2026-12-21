"""`OpenShellAdmin` backed by the OpenShell gateway API (SPEC §6.4, T29).

Correspondence (openshell.v1.OpenShell, SDK `openshell` 0.1.13), see docs/DECISIONS.md:

- `ensure_workspace` → `GetWorkspace`, `CreateWorkspace` if `NOT_FOUND`, then
  `AddWorkspaceMember(role=ADMIN)` for the orchestrator's own subject (`GetCurrentUser`);
  `ALREADY_EXISTS` is success.
- `provider_exists` → `GetProvider`.
- `ensure_provider`:
  - LLM, memory and MCPoral credentials → `CreateProvider` (or `UpdateProvider` when it exists)
    of a static profile (`OPENSHELL_PROFILE_*`) with one credential, keyed by the environment
    variable the agent reads. The profile binds the credential to its host: the platform does not
    send `ProviderSpec.host`, the operator writes it in the profile (deploy/openshell/profiles).
  - GitHub → provider of the GitHub App profile (endpointless: the sandbox policy binds it to the
    task's repository with `credential_binding`) created without credentials (runtime
    credentials), then `ConfigureProviderRefresh(strategy=GITHUB_APP_INSTALLATION)` with the
    installation, repositories and permissions, then `RotateProviderCredential` to mint the first
    token, whose status is checked. The app private key is sent as secret material and kept by the
    gateway. Reconfiguring the refresh (every provisioning, e.g. after a repository is added)
    starts a new credential epoch: running sandboxes of the project lose their GitHub token.

Requests that carry a secret are never logged and their errors never quote the gateway's message.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

from app.provisioning.ports import ProviderKind, ProviderSpec, ProvisioningError
from app.runtime.openshell_client import OpenShellCallError, OpenShellGateway, workspace_scope

if TYPE_CHECKING:
    from app.config import Settings

MANAGED_BY = {"app.kubernetes.io/managed-by": "agents-platform"}

# Environment variables the agent image reads (agent-image/run.sh, DECISIONS T19).
CREDENTIAL_ENV: dict[ProviderKind, str] = {
    "llm": "LLM_API_KEY",
    "memory": "MEMORY_TOKEN",
    "mcp": "MCP_TOKEN",
    "github": "GH_TOKEN",
}


class GrpcOpenShellAdmin:
    def __init__(
        self,
        gateway: OpenShellGateway,
        *,
        profiles: dict[ProviderKind, str],
        github_client_id: str | None = None,
        github_private_key: Any = None,  # SecretStr | None
    ) -> None:
        self.gateway = gateway
        self.profiles = profiles
        self.github_client_id = github_client_id
        self.github_private_key = github_private_key
        self._subject: str | None = None

    @classmethod
    def from_settings(cls, settings: Settings) -> GrpcOpenShellAdmin:
        return cls(
            OpenShellGateway.connect(settings),
            profiles={
                "llm": settings.openshell_profile_llm,
                "memory": settings.openshell_profile_memory,
                "mcp": settings.openshell_profile_mcp,
                "github": settings.openshell_profile_github,
            },
            github_client_id=settings.github_app_client_id or settings.github_app_id,
            github_private_key=settings.github_app_private_key,
        )

    def close(self) -> None:
        self.gateway.close()

    async def _call(self, operation: str, method: str, request: Any) -> Any:
        try:
            return await self.gateway.call(operation, method, request)
        except OpenShellCallError as exc:
            raise ProvisioningError(str(exc)) from None

    async def _exists(self, operation: str, method: str, request: Any) -> bool:
        try:
            await self.gateway.call(operation, method, request)
        except OpenShellCallError as exc:
            if exc.code == "NOT_FOUND":
                return False
            raise ProvisioningError(str(exc)) from None
        return True

    async def _create(self, operation: str, method: str, request: Any) -> bool:
        """`False` if the object already exists."""
        try:
            await self.gateway.call(operation, method, request)
        except OpenShellCallError as exc:
            if exc.code == "ALREADY_EXISTS":
                return False
            raise ProvisioningError(str(exc)) from None
        return True

    async def orchestrator_subject(self) -> str:
        from openshell._proto import openshell_pb2

        if self._subject is None:
            response = await self._call(
                "get current user", "GetCurrentUser", openshell_pb2.GetCurrentUserRequest()
            )
            if not response.subject:
                raise ProvisioningError("OpenShell get current user returned no subject")
            self._subject = str(response.subject)
        return self._subject

    async def ensure_workspace(self, workspace: str) -> None:
        from openshell._proto import openshell_pb2

        if not await self._exists(
            "get workspace", "GetWorkspace", openshell_pb2.GetWorkspaceRequest(name=workspace)
        ):
            await self._create(
                "create workspace",
                "CreateWorkspace",
                openshell_pb2.CreateWorkspaceRequest(name=workspace, labels=MANAGED_BY),
            )
        await self._create(
            "add workspace member",
            "AddWorkspaceMember",
            openshell_pb2.AddWorkspaceMemberRequest(
                workspace_scope=workspace_scope(workspace),
                principal_subject=await self.orchestrator_subject(),
                role=openshell_pb2.WORKSPACE_ROLE_ADMIN,
            ),
        )

    async def provider_exists(self, workspace: str, name: str) -> bool:
        from openshell._proto import openshell_pb2

        return await self._exists(
            "get provider",
            "GetProvider",
            openshell_pb2.GetProviderRequest(workspace_scope=workspace_scope(workspace), name=name),
        )

    def _kind(self, spec: ProviderSpec) -> ProviderKind:
        if spec.kind is None:
            raise ProvisioningError(f"provider {spec.name} has no kind")
        return spec.kind

    def _provider(self, spec: ProviderSpec, credentials: dict[str, str]) -> Any:
        from openshell._proto import datamodel_pb2

        return datamodel_pb2.Provider(
            metadata=datamodel_pb2.ObjectMeta(name=spec.name, labels=MANAGED_BY),
            type=self.profiles[self._kind(spec)],
            credentials=credentials,
        )

    async def ensure_provider(self, workspace: str, spec: ProviderSpec) -> None:
        if self._kind(spec) == "github":
            await self._ensure_github_provider(workspace, spec)
            return
        if spec.credential is None:
            raise ProvisioningError(f"provider {spec.name} has no credential")
        await self._upsert(
            workspace,
            self._provider(
                spec, {CREDENTIAL_ENV[self._kind(spec)]: spec.credential.get_secret_value()}
            ),
        )

    async def _upsert(self, workspace: str, provider: Any) -> None:
        from openshell._proto import openshell_pb2

        scope = workspace_scope(workspace)
        created = await self._create(
            "create provider",
            "CreateProvider",
            openshell_pb2.CreateProviderRequest(workspace_scope=scope, provider=provider),
        )
        if not created:
            await self._call(
                "update provider",
                "UpdateProvider",
                openshell_pb2.UpdateProviderRequest(workspace_scope=scope, provider=provider),
            )

    async def _ensure_github_provider(self, workspace: str, spec: ProviderSpec) -> None:
        from openshell._proto import openshell_pb2

        if not self.github_client_id or self.github_private_key is None:
            raise ProvisioningError(
                "the GitHub provider needs GITHUB_APP_CLIENT_ID (or GITHUB_APP_ID) "
                "and GITHUB_APP_PRIVATE_KEY"
            )
        installation_id = spec.config.get("installation_id")
        repository_ids = spec.config.get("repository_ids") or []
        if not installation_id or not repository_ids:
            raise ProvisioningError("the GitHub provider needs an installation and repositories")
        scope = workspace_scope(workspace)
        # Runtime credentials: the provider is created empty, the gateway mints the token.
        await self._create(
            "create provider",
            "CreateProvider",
            openshell_pb2.CreateProviderRequest(
                workspace_scope=scope, provider=self._provider(spec, {})
            ),
        )
        key = CREDENTIAL_ENV["github"]
        await self._call(
            "configure provider refresh",
            "ConfigureProviderRefresh",
            openshell_pb2.ConfigureProviderRefreshRequest(
                workspace_scope=scope,
                provider=spec.name,
                credential_key=key,
                strategy=openshell_pb2.PROVIDER_CREDENTIAL_REFRESH_STRATEGY_GITHUB_APP_INSTALLATION,
                material={
                    "client_id": self.github_client_id,
                    "installation_id": str(installation_id),
                    "repository_ids": json.dumps([int(i) for i in repository_ids]),
                    "permissions": json.dumps(spec.config.get("permissions") or {}),
                    "private_key": self.github_private_key.get_secret_value(),
                },
                secret_material_keys=["private_key"],
            ),
        )
        response = await self._call(
            "rotate provider credential",
            "RotateProviderCredential",
            openshell_pb2.RotateProviderCredentialRequest(
                workspace_scope=scope, provider=spec.name, credential_key=key
            ),
        )
        # The first token is minted now: a refused app key, installation or permission shows here,
        # not when an agent pushes. `last_error` may quote GitHub's answer: only the code is kept.
        status = response.status
        if status.status == "error" or status.failure_code:
            raise ProvisioningError(
                "GitHub App token could not be minted by OpenShell "
                f"({status.failure_code or 'unknown failure'})"
            )
