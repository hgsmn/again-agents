"""Connection to the OpenShell gateway (SPEC §6.1, §6.4), shared by the runtime and the admin port.

The OpenShell Python SDK (`openshell` on PyPI, extra `openshell`) is imported lazily: nothing here
is loaded when `RUNTIME=fake` and `PROVISIONING=fake`. Every call goes through the generated gRPC
stub `OpenShellStub`; the SDK's `SandboxClient` is only used to build the authenticated channel
(TLS + OAuth client credentials). The stub is synchronous: calls run in a worker thread.

Error messages built here never contain request payloads: provider requests carry credentials.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any

import yaml

if TYPE_CHECKING:
    import grpc
    from openshell._proto import sandbox_pb2

    from app.config import Settings

MAX_ERROR_DETAIL = 300


class OpenShellCallError(Exception):
    """A gateway call failed. `code` is the gRPC status name (`NOT_FOUND`, `UNAVAILABLE`...)."""

    def __init__(self, operation: str, code: str, detail: str = "") -> None:
        message = f"OpenShell {operation} failed: {code}"
        if detail:
            message += f" ({detail[:MAX_ERROR_DETAIL]})"
        super().__init__(message)
        self.operation = operation
        self.code = code


class OpenShellConfigError(ValueError):
    """Missing or invalid OPENSHELL_* settings."""


class OpenShellGateway:
    """Thin async wrapper around the generated `OpenShellStub`."""

    def __init__(
        self, stub: Any, *, timeout: float = 30.0, close: Callable[[], None] | None = None
    ) -> None:
        self.stub = stub
        self.timeout = timeout
        self._close = close

    @classmethod
    def connect(cls, settings: Settings) -> OpenShellGateway:
        """Authenticated channel to `OPENSHELL_GATEWAY` with OAuth client credentials."""
        missing = [
            name
            for name, value in (
                ("OPENSHELL_GATEWAY", settings.openshell_gateway),
                ("OPENSHELL_OIDC_ISSUER", settings.openshell_oidc_issuer),
                ("OPENSHELL_CLIENT_ID", settings.openshell_client_id),
                ("OPENSHELL_CLIENT_SECRET", settings.openshell_client_secret),
            )
            if not value
        ]
        if missing:
            raise OpenShellConfigError(f"OpenShell needs {', '.join(missing)}")
        assert settings.openshell_gateway is not None
        assert settings.openshell_client_secret is not None
        try:
            import openshell
            from openshell._proto import openshell_pb2_grpc
        except ImportError as exc:  # pragma: no cover - depends on the installed extras
            raise OpenShellConfigError(
                "the OpenShell SDK is not installed (uv sync --extra openshell)"
            ) from exc

        secret = settings.openshell_client_secret
        auth = openshell.ClientCredentialsAuth(
            issuer=settings.openshell_oidc_issuer,
            client_id=settings.openshell_client_id,
            client_secret=secret.get_secret_value,  # read per exchange, never copied
            audience=settings.openshell_oidc_audience,
        )
        ca_path = Path(settings.openshell_ca_file) if settings.openshell_ca_file else None
        client = openshell.SandboxClient(
            settings.openshell_gateway,
            tls=openshell.TlsConfig(ca_path=ca_path),
            client_credentials=auth,
            timeout=settings.openshell_timeout_seconds,
        )
        # The SDK's own helper clients (WorkspaceClient, ProviderClient) reuse this channel too.
        channel = client._channel
        return cls(
            openshell_pb2_grpc.OpenShellStub(channel),
            timeout=settings.openshell_timeout_seconds,
            close=client.close,
        )

    def close(self) -> None:
        if self._close is not None:
            self._close()

    async def call(
        self,
        operation: str,
        method: str,
        request: Any,
        *,
        detail: bool = False,
        deadline: float | None = None,
    ) -> Any:
        """Call `stub.<method>(request)` in a thread; gRPC errors become `OpenShellCallError`.

        `detail=True` keeps the gateway's message in the error (only for requests without
        secrets: it may quote the request).
        """
        rpc: Callable[..., Any] = getattr(self.stub, method)
        seconds = self.timeout if deadline is None else deadline
        return await _run(
            lambda: _translate(operation, detail, lambda: rpc(request, timeout=seconds))
        )


async def _run[T](fn: Callable[[], T]) -> T:
    return await asyncio.to_thread(fn)


def _translate[T](operation: str, keep_detail: bool, fn: Callable[[], T]) -> T:
    """Run `fn`; gRPC and SDK failures become `OpenShellCallError`.

    The error is raised outside the `except` block so that it keeps no `__context__`: the original
    exception may quote a request that carries a credential.
    """
    import grpc
    from openshell import SandboxError

    failure: tuple[str, str] | None = None
    try:
        return fn()
    except grpc.RpcError as error:
        failure = (_code_name(error), _details(error) if keep_detail else "")
    except SandboxError:
        # Raised by the SDK before the call, e.g. a failed OAuth client-credentials exchange.
        failure = ("CLIENT_AUTH", "")
    assert failure is not None
    raise OpenShellCallError(operation, *failure)


def _code_name(error: grpc.RpcError) -> str:
    code = getattr(error, "code", None)
    value = code() if callable(code) else None
    return getattr(value, "name", "UNKNOWN")


def _details(error: grpc.RpcError) -> str:
    details = getattr(error, "details", None)
    value = details() if callable(details) else None
    return value if isinstance(value, str) else ""


def workspace_scope(workspace: str) -> Any:
    from openshell._proto import datamodel_pb2

    return datamodel_pb2.WorkspaceSelector(workspace=workspace)


# --- Policy YAML -> SandboxPolicy -------------------------------------------------------------
#
# The gateway API takes the policy as a protobuf message; the YAML schema
# (docs/how-it-works/policies/schema) is converted client side by the OpenShell CLI
# (crate openshell-policy, `to_proto`). This converter covers the subset our templates use and
# rejects anything else rather than silently dropping it.

_TOP_LEVEL = {"version", "filesystem_policy", "landlock", "process", "network_policies"}
_FILESYSTEM = {"include_workdir", "read_only", "read_write"}
_LANDLOCK = {"compatibility"}
_PROCESS = {"run_as_user", "run_as_group"}
_RULE = {"name", "endpoints", "binaries"}
_ENDPOINT = {
    "host",
    "port",
    "ports",
    "path",
    "protocol",
    "tls",
    "enforcement",
    "access",
    "rules",
    "allowed_ips",
    "credential_binding",
}
_ALLOW = {"method", "path", "command"}
_LANDLOCK_COMPATIBILITY = {"", "best_effort", "hard_requirement"}
_TLS = {"": "NETWORK_TLS_MODE_UNSPECIFIED", "skip": "NETWORK_TLS_MODE_SKIP"}
_ENFORCEMENT = {
    "": "NETWORK_ENFORCEMENT_MODE_UNSPECIFIED",
    "enforce": "NETWORK_ENFORCEMENT_MODE_ENFORCE",
    "audit": "NETWORK_ENFORCEMENT_MODE_AUDIT",
}
_ACCESS = {
    "": "NETWORK_ACCESS_PRESET_UNSPECIFIED",
    "read-only": "NETWORK_ACCESS_PRESET_READ_ONLY",
    "read-write": "NETWORK_ACCESS_PRESET_READ_WRITE",
    "full": "NETWORK_ACCESS_PRESET_FULL",
}


class PolicyConversionError(ValueError):
    pass


def _mapping(value: Any, where: str, allowed: set[str]) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise PolicyConversionError(f"{where}: expected a mapping")
    unknown = set(value) - allowed
    if unknown:
        raise PolicyConversionError(f"{where}: unsupported field(s) {sorted(unknown)}")
    return value


def _enum(table: dict[str, str], value: Any, where: str) -> str:
    key = "" if value is None else value
    if key not in table:
        raise PolicyConversionError(f"{where}: unknown value {value!r}")
    return table[key]


def _endpoint(raw: Any, where: str) -> dict[str, Any]:
    e = _mapping(raw, where, _ENDPOINT)
    # Same normalization as the CLI: `ports` wins, else a single `port` becomes `ports`.
    ports = [int(p) for p in e.get("ports") or []] or ([int(e["port"])] if e.get("port") else [])
    out: dict[str, Any] = {
        "host": e.get("host", ""),
        "port": ports[0] if ports else 0,
        "ports": ports,
        "path": e.get("path", ""),
        "protocol": e.get("protocol", ""),
        "tls": _enum(_TLS, e.get("tls"), f"{where}.tls"),
        "enforcement": _enum(_ENFORCEMENT, e.get("enforcement"), f"{where}.enforcement"),
        "access": _enum(_ACCESS, e.get("access"), f"{where}.access"),
        "allowedIps": list(e.get("allowed_ips") or []),
        "rules": [],
    }
    if "credential_binding" in e:
        binding = _mapping(e["credential_binding"], f"{where}.credential_binding", {"provider"})
        out["credentialBinding"] = {"provider": binding.get("provider", "")}
    for i, rule in enumerate(e.get("rules") or []):
        r = _mapping(rule, f"{where}.rules[{i}]", {"allow"})
        allow = _mapping(r.get("allow"), f"{where}.rules[{i}].allow", _ALLOW)
        out["rules"].append({"allow": dict(allow)})
    return out


def policy_to_dict(policy_yaml: str) -> dict[str, Any]:
    """The YAML policy as the JSON form of `openshell.sandbox.v1.SandboxPolicy`."""
    try:
        raw = yaml.safe_load(policy_yaml)
    except yaml.YAMLError as exc:
        raise PolicyConversionError(f"invalid policy YAML: {exc}") from exc
    top = _mapping(raw, "policy", _TOP_LEVEL)
    out: dict[str, Any] = {"version": int(top.get("version", 1))}
    if "filesystem_policy" in top:
        fs = _mapping(top["filesystem_policy"], "filesystem_policy", _FILESYSTEM)
        out["filesystem"] = {
            "includeWorkdir": bool(fs.get("include_workdir", False)),
            "readOnly": list(fs.get("read_only") or []),
            "readWrite": list(fs.get("read_write") or []),
        }
    if "landlock" in top:
        landlock = _mapping(top["landlock"], "landlock", _LANDLOCK)
        compatibility = landlock.get("compatibility", "")
        if compatibility not in _LANDLOCK_COMPATIBILITY:
            raise PolicyConversionError(f"landlock.compatibility: unknown value {compatibility!r}")
        out["landlock"] = {"compatibility": compatibility}
    if "process" in top:
        p = _mapping(top["process"], "process", _PROCESS)
        out["process"] = {
            "runAsUser": p.get("run_as_user", ""),
            "runAsGroup": p.get("run_as_group", ""),
        }
    policies: dict[str, Any] = {}
    for key, rule in (top.get("network_policies") or {}).items():
        where = f"network_policies.{key}"
        r = _mapping(rule, where, _RULE)
        policies[key] = {
            "name": r.get("name") or key,
            "endpoints": [
                _endpoint(e, f"{where}.endpoints[{i}]")
                for i, e in enumerate(r.get("endpoints") or [])
            ],
            "binaries": [
                {"path": _mapping(b, f"{where}.binaries", {"path"})["path"]}
                for b in r.get("binaries") or []
            ],
        }
    out["networkPolicies"] = policies
    return out


def policy_to_proto(policy_yaml: str) -> sandbox_pb2.SandboxPolicy:
    from google.protobuf import json_format
    from openshell._proto import sandbox_pb2

    message = sandbox_pb2.SandboxPolicy()
    try:
        json_format.ParseDict(policy_to_dict(policy_yaml), message)
    except json_format.ParseError as exc:
        raise PolicyConversionError(str(exc)) from exc
    return message
