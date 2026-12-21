"""OpenShell runtime and admin (T29): real protobuf messages of the SDK, mocked gRPC stub.

No test talks to a gateway: `FakeStub` records the requests and returns canned responses.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import grpc
import pytest
from openshell._proto import datamodel_pb2, openshell_pb2, sandbox_pb2
from pydantic import SecretStr

from app.config import Settings
from app.provisioning.factory import build_openshell_admin
from app.provisioning.openshell import CREDENTIAL_ENV, MANAGED_BY, GrpcOpenShellAdmin
from app.provisioning.ports import ProviderSpec, ProvisioningError
from app.runtime.factory import build_runtime
from app.runtime.openshell import OpenShellRuntime, label_selector, phase_to_state
from app.runtime.openshell_client import (
    OpenShellConfigError,
    OpenShellGateway,
    PolicyConversionError,
    policy_to_dict,
    policy_to_proto,
)
from app.runtime.policy import PolicyContext, render_policy
from app.runtime.ports import SandboxRuntimeError, SandboxSpec, SandboxState

BACKEND = Path(__file__).resolve().parents[1]
SECRET = "sk-very-secret-value"


class FakeRpcError(grpc.RpcError):
    def __init__(self, code: grpc.StatusCode, details: str = "") -> None:
        super().__init__(details)
        self._code = code
        self._details = details

    def code(self) -> grpc.StatusCode:
        return self._code

    def details(self) -> str:
        return self._details


class FakeStub:
    """Generated `OpenShellStub` stand-in: every RPC is `stub.Method(request, timeout=...)`."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, Any, float]] = []
        self.responses: dict[str, list[Any]] = {}

    def respond(self, method: str, *results: Any) -> None:
        self.responses.setdefault(method, []).extend(results)

    def requests(self, method: str) -> list[Any]:
        return [request for name, request, _ in self.calls if name == method]

    def __getattr__(self, method: str) -> Any:
        def rpc(request: Any, *, timeout: float) -> Any:
            self.calls.append((method, request, timeout))
            queue = self.responses.get(method)
            result = queue.pop(0) if queue else None
            if isinstance(result, Exception):
                raise result
            return result

        return rpc


def gateway(stub: FakeStub) -> OpenShellGateway:
    return OpenShellGateway(stub, timeout=7)


def worker_policy() -> str:
    context = PolicyContext(
        repo_full_name="acme/api-stats",
        llm_host="litellm.example.org",
        memory_host="agents-memory.agents-platform.svc",
        package_mirror_host="nexus.example.org",
    )
    return render_policy("worker.yaml.j2", context)


def sandbox_spec(**overrides: Any) -> SandboxSpec:
    values: dict[str, Any] = {
        "name": "task-1234-a1",
        "workspace": "equipe-demo",
        "image": "ghcr.io/acme/agents-platform-agent:1.0",
        "command": ["/opt/agent/run.sh"],
        "env": {"TASK_ID": "1234", "TASK_PROMPT": "do it"},
        "providers": ["proj-api-llm", "proj-api-github"],
        "policy_yaml": worker_policy(),
        "labels": {"task-id": "1234", "project-id": "p1", "run-id": "r1"},
        "timeout_seconds": 3600,
    }
    values.update(overrides)
    return SandboxSpec(**values)


# --- policy conversion ------------------------------------------------------------------------


def test_worker_policy_converts_to_sandbox_policy() -> None:
    policy = policy_to_proto(worker_policy())
    assert isinstance(policy, sandbox_pb2.SandboxPolicy)
    assert policy.version == 1
    assert policy.filesystem.include_workdir
    assert "/tmp" in policy.filesystem.read_write
    assert policy.landlock.compatibility == "best_effort"
    assert policy.process.run_as_user == "sandbox"
    assert set(policy.network_policies) == {
        "litellm",
        "memory",
        "git",
        "github_api",
        "package_mirror",
    }
    git = policy.network_policies["git"]
    assert git.name == "git"
    (endpoint,) = git.endpoints
    assert endpoint.host == "github.com"
    assert endpoint.port == 443 and list(endpoint.ports) == [443]
    assert endpoint.protocol == "rest"
    assert endpoint.enforcement == sandbox_pb2.NETWORK_ENFORCEMENT_MODE_ENFORCE
    assert [(r.allow.method, r.allow.path) for r in endpoint.rules] == [
        ("GET", "/acme/api-stats.git/info/refs"),
        ("POST", "/acme/api-stats.git/git-upload-pack"),
        ("POST", "/acme/api-stats.git/git-receive-pack"),
    ]
    assert [b.path for b in git.binaries]
    assert policy.network_policies["memory"].endpoints[0].port == 80


@pytest.mark.parametrize(
    ("snippet", "message"),
    [
        ("version: 1\nunknown_section: {}\n", "unsupported field"),
        (
            "version: 1\nnetwork_policies:\n  x:\n    endpoints:\n"
            "      - host: a.example.org\n        enforcement: enforc\n",
            "unknown value",
        ),
        (
            "version: 1\nnetwork_policies:\n  x:\n    endpoints:\n"
            "      - host: a.example.org\n        websocket_credential_rewrite: true\n",
            "unsupported field",
        ),
        ("- not a mapping\n", "expected a mapping"),
        ("version: [unclosed\n", "invalid policy YAML"),
    ],
)
def test_policy_conversion_rejects_what_it_does_not_know(snippet: str, message: str) -> None:
    with pytest.raises(PolicyConversionError, match=message):
        policy_to_proto(snippet)


def test_github_credential_is_bound_to_the_task_repository() -> None:
    context = PolicyContext(
        repo_full_name="acme/api-stats",
        llm_host="litellm.example.org",
        memory_host="agents-memory.agents-platform.svc",
        github_provider="proj-api-stats-github",
    )
    policy = policy_to_proto(render_policy("worker.yaml.j2", context))
    for name in ("git", "github_api"):
        (endpoint,) = policy.network_policies[name].endpoints
        assert endpoint.credential_binding.provider == "proj-api-stats-github"
    for name in ("litellm", "memory"):
        assert not policy.network_policies[name].endpoints[0].HasField("credential_binding")


def test_landlock_compatibility_is_checked() -> None:
    with pytest.raises(PolicyConversionError, match=r"landlock\.compatibility"):
        policy_to_proto("version: 1\nlandlock:\n  compatibility: maybe\n")


def test_ports_list_wins_over_port() -> None:
    converted = policy_to_dict(
        "network_policies:\n  x:\n    endpoints:\n"
        "      - host: a.example.org\n        port: 80\n        ports: [8080, 8443]\n"
    )
    endpoint = converted["networkPolicies"]["x"]["endpoints"][0]
    assert endpoint["port"] == 8080
    assert endpoint["ports"] == [8080, 8443]


# --- runtime ----------------------------------------------------------------------------------


async def test_create_sends_the_full_sandbox_spec() -> None:
    stub = FakeStub()
    runtime = OpenShellRuntime(gateway(stub))
    await runtime.create(sandbox_spec())
    ((method, request, timeout),) = stub.calls
    assert method == "CreateSandbox"
    assert timeout == 7
    assert isinstance(request, openshell_pb2.CreateSandboxRequest)
    assert request.workspace_scope.workspace == "equipe-demo"
    assert request.name == "task-1234-a1"
    assert dict(request.labels) == {"task-id": "1234", "project-id": "p1", "run-id": "r1"}
    spec = request.spec
    assert spec.template.image == "ghcr.io/acme/agents-platform-agent:1.0"
    assert list(spec.command) == ["/opt/agent/run.sh"]
    assert dict(spec.environment) == {"TASK_ID": "1234", "TASK_PROMPT": "do it"}
    assert list(spec.providers) == ["proj-api-llm", "proj-api-github"]
    assert spec.restart_policy == openshell_pb2.SANDBOX_RESTART_POLICY_NEVER
    assert "litellm" in spec.policy.network_policies


async def test_create_errors_become_runtime_errors() -> None:
    stub = FakeStub()
    stub.respond(
        "CreateSandbox", FakeRpcError(grpc.StatusCode.INVALID_ARGUMENT, "policy: bad host")
    )
    with pytest.raises(SandboxRuntimeError, match=r"INVALID_ARGUMENT \(policy: bad host\)"):
        await OpenShellRuntime(gateway(stub)).create(sandbox_spec())


async def test_create_with_an_invalid_policy_calls_nothing() -> None:
    stub = FakeStub()
    with pytest.raises(SandboxRuntimeError, match="invalid sandbox policy"):
        await OpenShellRuntime(gateway(stub)).create(sandbox_spec(policy_yaml="bogus: 1\n"))
    assert stub.calls == []


def sandbox_response(phase: int, exit_code: int | None = None) -> openshell_pb2.SandboxResponse:
    status = openshell_pb2.SandboxStatus(phase=phase)  # type: ignore[arg-type]
    if exit_code is not None:
        status.exit_code = exit_code
    return openshell_pb2.SandboxResponse(sandbox=openshell_pb2.Sandbox(status=status))


@pytest.mark.parametrize(
    ("phase", "exit_code", "state"),
    [
        (openshell_pb2.SANDBOX_PHASE_PROVISIONING, None, SandboxState.CREATING),
        (openshell_pb2.SANDBOX_PHASE_STARTING, None, SandboxState.CREATING),
        (openshell_pb2.SANDBOX_PHASE_READY, None, SandboxState.RUNNING),
        (openshell_pb2.SANDBOX_PHASE_UNKNOWN, None, SandboxState.RUNNING),
        (openshell_pb2.SANDBOX_PHASE_COMPLETED, 0, SandboxState.SUCCEEDED),
        (openshell_pb2.SANDBOX_PHASE_ERROR, 1, SandboxState.FAILED),
        (openshell_pb2.SANDBOX_PHASE_STOPPED, 0, SandboxState.SUCCEEDED),
        (openshell_pb2.SANDBOX_PHASE_STOPPED, 137, SandboxState.FAILED),
        (openshell_pb2.SANDBOX_PHASE_STOPPED, None, SandboxState.FAILED),
        (openshell_pb2.SANDBOX_PHASE_DELETING, None, SandboxState.LOST),
        (openshell_pb2.SANDBOX_PHASE_SUSPENDED, None, SandboxState.LOST),
    ],
)
async def test_get_state_maps_phases(
    phase: int, exit_code: int | None, state: SandboxState
) -> None:
    stub = FakeStub()
    stub.respond("GetSandbox", sandbox_response(phase, exit_code))
    assert await OpenShellRuntime(gateway(stub)).get_state("equipe-demo", "task-1") is state
    (request,) = stub.requests("GetSandbox")
    assert request.workspace_scope.workspace == "equipe-demo"
    assert request.name == "task-1"


def test_every_phase_is_mapped() -> None:
    for name in openshell_pb2.SandboxPhase.keys():
        phase_to_state(name, 0)  # never raises; unknown future phases are LOST
    assert phase_to_state("SANDBOX_PHASE_FROM_THE_FUTURE", None) is SandboxState.LOST


async def test_get_state_of_an_unknown_sandbox_is_lost() -> None:
    stub = FakeStub()
    stub.respond("GetSandbox", FakeRpcError(grpc.StatusCode.NOT_FOUND))
    assert await OpenShellRuntime(gateway(stub)).get_state("w", "gone") is SandboxState.LOST


async def test_get_state_transport_errors_are_raised() -> None:
    stub = FakeStub()
    stub.respond("GetSandbox", FakeRpcError(grpc.StatusCode.UNAVAILABLE, "connect failed"))
    with pytest.raises(SandboxRuntimeError, match="UNAVAILABLE"):
        await OpenShellRuntime(gateway(stub)).get_state("w", "x")


async def test_delete_is_idempotent_with_a_longer_deadline() -> None:
    stub = FakeStub()
    stub.respond("DeleteSandbox", None, FakeRpcError(grpc.StatusCode.NOT_FOUND))
    runtime = OpenShellRuntime(gateway(stub), delete_timeout=120)
    await runtime.delete("w", "task-1")
    await runtime.delete("w", "task-1")
    (method, request, timeout), _ = stub.calls
    assert method == "DeleteSandbox"
    assert request.allow_missing
    assert request.name == "task-1"
    assert timeout == 120


async def test_delete_errors_are_raised() -> None:
    stub = FakeStub()
    stub.respond("DeleteSandbox", FakeRpcError(grpc.StatusCode.PERMISSION_DENIED))
    with pytest.raises(SandboxRuntimeError, match="PERMISSION_DENIED"):
        await OpenShellRuntime(gateway(stub)).delete("w", "task-1")


def listed(*names: str, token: str = "") -> openshell_pb2.ListSandboxesResponse:
    return openshell_pb2.ListSandboxesResponse(
        sandboxes=[
            openshell_pb2.Sandbox(metadata=datamodel_pb2.ObjectMeta(name=name)) for name in names
        ],
        next_page_token=token,
    )


async def test_list_follows_pages_with_a_label_selector() -> None:
    stub = FakeStub()
    stub.respond("ListSandboxes", listed("a", "b", token="next"), listed("c"))
    names = await OpenShellRuntime(gateway(stub)).list("w", {"task-id": "1", "project-id": "p"})
    assert names == ["a", "b", "c"]
    first, second = stub.requests("ListSandboxes")
    assert first.label_selector == "project-id=p,task-id=1"
    assert first.page_token == "" and second.page_token == "next"


def test_label_selector_is_sorted() -> None:
    assert label_selector({"b": "2", "a": "1"}) == "a=1,b=2"
    assert label_selector({}) == ""


# --- admin ------------------------------------------------------------------------------------

PROFILES: Any = {
    "llm": "agents-llm",
    "memory": "agents-memory",
    "mcp": "agents-mcp",
    "github": "agents-github-app",
}


def admin(stub: FakeStub, **kw: Any) -> GrpcOpenShellAdmin:
    values: dict[str, Any] = {
        "profiles": PROFILES,
        "github_client_id": "Iv1.client",
        "github_private_key": SecretStr("-----BEGIN RSA PRIVATE KEY-----fake"),
    }
    values.update(kw)
    return GrpcOpenShellAdmin(gateway(stub), **values)


def current_user(subject: str = "service-account-agents") -> openshell_pb2.GetCurrentUserResponse:
    return openshell_pb2.GetCurrentUserResponse(subject=subject)


async def test_ensure_workspace_creates_it_and_adds_the_orchestrator() -> None:
    stub = FakeStub()
    stub.respond("GetWorkspace", FakeRpcError(grpc.StatusCode.NOT_FOUND))
    stub.respond("GetCurrentUser", current_user())
    await admin(stub).ensure_workspace("equipe-demo")
    assert [name for name, _, _ in stub.calls] == [
        "GetWorkspace",
        "CreateWorkspace",
        "GetCurrentUser",
        "AddWorkspaceMember",
    ]
    (create,) = stub.requests("CreateWorkspace")
    assert create.name == "equipe-demo"
    assert dict(create.labels) == MANAGED_BY
    (member,) = stub.requests("AddWorkspaceMember")
    assert member.workspace_scope.workspace == "equipe-demo"
    assert member.principal_subject == "service-account-agents"
    assert member.role == openshell_pb2.WORKSPACE_ROLE_ADMIN


async def test_ensure_workspace_is_idempotent() -> None:
    stub = FakeStub()
    stub.respond("GetCurrentUser", current_user())
    stub.respond(
        "AddWorkspaceMember",
        FakeRpcError(grpc.StatusCode.ALREADY_EXISTS),
        FakeRpcError(grpc.StatusCode.ALREADY_EXISTS),
    )
    openshell_admin = admin(stub)
    await openshell_admin.ensure_workspace("equipe-demo")
    await openshell_admin.ensure_workspace("equipe-demo")
    assert stub.requests("CreateWorkspace") == []
    assert len(stub.requests("GetCurrentUser")) == 1  # subject cached


async def test_ensure_workspace_failure_is_a_provisioning_error() -> None:
    stub = FakeStub()
    stub.respond("GetWorkspace", FakeRpcError(grpc.StatusCode.PERMISSION_DENIED, "no"))
    with pytest.raises(ProvisioningError, match="get workspace failed: PERMISSION_DENIED"):
        await admin(stub).ensure_workspace("equipe-demo")


async def test_current_user_without_subject_is_an_error() -> None:
    stub = FakeStub()
    stub.respond("GetCurrentUser", current_user(""))
    with pytest.raises(ProvisioningError, match="no subject"):
        await admin(stub).ensure_workspace("w")


async def test_sdk_auth_failures_are_call_errors() -> None:
    from openshell import SandboxError

    stub = FakeStub()
    stub.respond("GetSandbox", SandboxError(f"OAuth token exchange failed {SECRET}"))
    with pytest.raises(SandboxRuntimeError, match="get sandbox failed: CLIENT_AUTH") as info:
        await OpenShellRuntime(gateway(stub)).get_state("w", "x")
    assert SECRET not in str(info.value)


async def test_provider_exists() -> None:
    stub = FakeStub()
    stub.respond("GetProvider", openshell_pb2.ProviderResponse())
    stub.respond("GetProvider", FakeRpcError(grpc.StatusCode.NOT_FOUND))
    assert await admin(stub).provider_exists("w", "proj-api-llm")
    assert not await admin(stub).provider_exists("w", "proj-api-llm")
    request = stub.requests("GetProvider")[0]
    assert request.workspace_scope.workspace == "w" and request.name == "proj-api-llm"


@pytest.mark.parametrize("kind", ["llm", "memory", "mcp"])
async def test_static_credential_provider(kind: Any) -> None:
    stub = FakeStub()
    spec = ProviderSpec(f"proj-api-{kind}", kind=kind, host="h", credential=SecretStr(SECRET))
    await admin(stub).ensure_provider("equipe-demo", spec)
    (request,) = stub.requests("CreateProvider")
    assert request.workspace_scope.workspace == "equipe-demo"
    provider = request.provider
    assert provider.metadata.name == f"proj-api-{kind}"
    assert provider.type == PROFILES[kind]
    assert dict(provider.credentials) == {CREDENTIAL_ENV[kind]: SECRET}
    assert stub.requests("UpdateProvider") == []


async def test_existing_static_provider_is_updated() -> None:
    stub = FakeStub()
    stub.respond("CreateProvider", FakeRpcError(grpc.StatusCode.ALREADY_EXISTS))
    spec = ProviderSpec("proj-api-llm", kind="llm", credential=SecretStr(SECRET))
    await admin(stub).ensure_provider("w", spec)
    (update,) = stub.requests("UpdateProvider")
    assert dict(update.provider.credentials) == {"LLM_API_KEY": SECRET}


async def test_provider_errors_never_quote_the_gateway() -> None:
    stub = FakeStub()
    stub.respond(
        "CreateProvider", FakeRpcError(grpc.StatusCode.INVALID_ARGUMENT, f"bad value {SECRET}")
    )
    spec = ProviderSpec("proj-api-llm", kind="llm", credential=SecretStr(SECRET))
    with pytest.raises(ProvisioningError) as info:
        await admin(stub).ensure_provider("w", spec)
    assert SECRET not in str(info.value)
    assert "INVALID_ARGUMENT" in str(info.value)
    # No exception of the chain quotes the gateway (tracebacks print every level).
    chain: list[BaseException] = []
    error: BaseException | None = info.value
    while error is not None:
        chain.append(error)
        error = error.__cause__ or error.__context__
    assert len(chain) <= 2
    assert all(SECRET not in str(e) and SECRET not in repr(e) for e in chain)


async def test_provider_without_kind_or_credential_is_refused() -> None:
    stub = FakeStub()
    with pytest.raises(ProvisioningError, match="no kind"):
        await admin(stub).ensure_provider("w", ProviderSpec("x", credential=SecretStr("v")))
    with pytest.raises(ProvisioningError, match="no credential"):
        await admin(stub).ensure_provider("w", ProviderSpec("x", kind="llm"))
    assert stub.calls == []


def github_spec() -> ProviderSpec:
    return ProviderSpec(
        "proj-api-github",
        type="github_app_installation",
        kind="github",
        config={
            "installation_id": 4242,
            "repository_ids": [11, 12],
            "permissions": {"contents": "write", "pull_requests": "write", "metadata": "read"},
        },
    )


def rotated(status: str = "ready", failure_code: str = "") -> Any:
    return openshell_pb2.RotateProviderCredentialResponse(
        status=openshell_pb2.ProviderCredentialRefreshStatus(
            status=status, failure_code=failure_code, last_error=f"github said {SECRET}"
        )
    )


async def test_github_provider_is_refreshed_by_the_gateway() -> None:
    stub = FakeStub()
    stub.respond("RotateProviderCredential", rotated())
    await admin(stub).ensure_provider("equipe-demo", github_spec())
    assert [name for name, _, _ in stub.calls] == [
        "CreateProvider",
        "ConfigureProviderRefresh",
        "RotateProviderCredential",
    ]
    (create,) = stub.requests("CreateProvider")
    assert create.provider.type == "agents-github-app"
    assert dict(create.provider.credentials) == {}
    (refresh,) = stub.requests("ConfigureProviderRefresh")
    assert refresh.provider == "proj-api-github"
    assert refresh.credential_key == "GH_TOKEN"
    assert (
        refresh.strategy
        == openshell_pb2.PROVIDER_CREDENTIAL_REFRESH_STRATEGY_GITHUB_APP_INSTALLATION
    )
    material = dict(refresh.material)
    assert material["client_id"] == "Iv1.client"
    assert material["installation_id"] == "4242"
    assert json.loads(material["repository_ids"]) == [11, 12]
    assert json.loads(material["permissions"])["contents"] == "write"
    assert material["private_key"].startswith("-----BEGIN")
    assert list(refresh.secret_material_keys) == ["private_key"]
    (rotate,) = stub.requests("RotateProviderCredential")
    assert rotate.provider == "proj-api-github" and rotate.credential_key == "GH_TOKEN"


async def test_existing_github_provider_gets_its_new_repositories() -> None:
    stub = FakeStub()
    stub.respond("CreateProvider", FakeRpcError(grpc.StatusCode.ALREADY_EXISTS))
    stub.respond("RotateProviderCredential", rotated())
    await admin(stub).ensure_provider("w", github_spec())
    assert len(stub.requests("ConfigureProviderRefresh")) == 1
    assert stub.requests("UpdateProvider") == []


@pytest.mark.parametrize(
    ("status", "failure_code"), [("error", ""), ("error", "invalid_grant"), ("ready", "denied")]
)
async def test_a_github_token_that_cannot_be_minted_fails_provisioning(
    status: str, failure_code: str
) -> None:
    stub = FakeStub()
    stub.respond("RotateProviderCredential", rotated(status, failure_code))
    with pytest.raises(ProvisioningError, match="could not be minted") as info:
        await admin(stub).ensure_provider("w", github_spec())
    assert SECRET not in str(info.value)  # last_error is never quoted
    if failure_code:
        assert failure_code in str(info.value)


async def test_github_provider_needs_the_app_credentials() -> None:
    stub = FakeStub()
    with pytest.raises(ProvisioningError, match="GITHUB_APP_PRIVATE_KEY"):
        await admin(stub, github_private_key=None).ensure_provider("w", github_spec())
    no_repos = ProviderSpec("g", kind="github", config={"installation_id": 1, "repository_ids": []})
    with pytest.raises(ProvisioningError, match="installation and repositories"):
        await admin(stub).ensure_provider("w", no_repos)
    assert stub.calls == []


# --- wiring -----------------------------------------------------------------------------------


def openshell_settings(**kw: Any) -> Settings:
    values: dict[str, Any] = {
        "env": "test",
        "database_url": None,
        "runtime": "openshell",
        "openshell_gateway": "openshell.example.org:443",
        "openshell_oidc_issuer": "https://idp.example.org/realms/r",
        "openshell_client_id": "agents-platform",
        "openshell_client_secret": "not-a-real-secret",
        "github_app_id": "123",
    }
    values.update(kw)
    return Settings(**values)


def test_factories_build_gateway_clients_without_calling_them() -> None:
    # gRPC channels connect lazily and the OAuth exchange happens on the first RPC: no network.
    settings = openshell_settings()
    runtime = build_runtime(settings)
    assert isinstance(runtime, OpenShellRuntime)
    assert runtime.gateway.timeout == 30
    runtime.close()
    openshell_admin = build_openshell_admin(settings)
    assert isinstance(openshell_admin, GrpcOpenShellAdmin)
    assert openshell_admin.github_client_id == "123"
    assert openshell_admin.profiles["github"] == "agents-github-app"
    openshell_admin.gateway.close()


def test_missing_gateway_settings_are_reported() -> None:
    with pytest.raises(OpenShellConfigError, match="OPENSHELL_GATEWAY, OPENSHELL_CLIENT_SECRET"):
        build_runtime(openshell_settings(openshell_gateway=None, openshell_client_secret=None))


def test_fake_mode_never_imports_the_sdk() -> None:
    code = (
        "import sys\n"
        "from app.config import Settings\n"
        "from app.main import create_app\n"
        "from app.runtime.factory import build_runtime\n"
        "create_app(Settings(env='test', auth_mode='dev', database_url=None))\n"
        "build_runtime(Settings(env='test', database_url=None))\n"
        "loaded = [m for m in sys.modules if m.split('.')[0] in ('openshell', 'grpc')]\n"
        "assert not loaded, loaded\n"
    )
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-c", code], cwd=BACKEND, capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stderr
