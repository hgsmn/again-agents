"""Helm chart (T32): image names match the CI, rendered resources follow SPEC §10.6 and the plan.

The rendering tests need `helm` (`make helm-check` is the acceptance command); they are skipped
where it is not installed, the static checks always run.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
CHART = ROOT / "deploy" / "helm" / "agents-platform"
SECRET_KEYS = (
    "OPENSHELL_CLIENT_SECRET",
    "LITELLM_MASTER_KEY",
    "GITHUB_APP_PRIVATE_KEY",
    "GITHUB_WEBHOOK_SECRET",
)


def helm_binary() -> str | None:
    found = shutil.which("helm")
    local = Path.home() / ".local" / "bin" / "helm"
    return found or (str(local) if os.access(local, os.X_OK) else None)


def render(*overrides: str) -> list[dict[str, Any]]:
    helm = helm_binary()
    if helm is None:
        pytest.skip("helm is not installed")
    args = [helm, "template", "agents-platform", str(CHART), "--namespace", "team-ns"]
    for override in overrides:
        args += ["--set", override]
    result = subprocess.run(args, capture_output=True, text=True, check=True)  # noqa: S603
    return [doc for doc in yaml.safe_load_all(result.stdout) if doc]


def by_kind(docs: list[dict[str, Any]], kind: str) -> dict[str, dict[str, Any]]:
    return {d["metadata"]["name"]: d for d in docs if d["kind"] == kind}


def containers(deployment: dict[str, Any]) -> list[dict[str, Any]]:
    spec = deployment["spec"]["template"]["spec"]
    return list(spec.get("initContainers", [])) + list(spec["containers"])


def test_image_names_match_the_ci() -> None:
    values = yaml.safe_load((CHART / "values.yaml").read_text())
    workflow = yaml.safe_load((ROOT / ".github/workflows/images.yml").read_text())
    (job,) = workflow["jobs"].values()
    built = {f"agents-platform-{e['image']}" for e in job["strategy"]["matrix"]["include"]}
    images = values["images"]
    assert {images["backend"], images["frontend"], images["agent"]} == built
    assert images["registry"].startswith("ghcr.io/")


def test_values_create_no_secret() -> None:
    values = yaml.safe_load((CHART / "values.yaml").read_text())
    assert not set(values["config"]) & set(SECRET_KEYS)
    assert not any((CHART / "templates").glob("secret*.yaml"))


def test_rendered_chart_components() -> None:
    docs = render("ingress.enabled=true", "secrets.existingSecret=agents-secrets")
    kinds = {d["kind"] for d in docs}
    assert "Secret" not in kinds
    assert not kinds & {"Role", "RoleBinding", "ClusterRole", "ClusterRoleBinding"}
    deployments = by_kind(docs, "Deployment")
    orchestrator = deployments["agents-platform-orchestrator"]
    assert orchestrator["spec"]["replicas"] == 1
    (migrations,) = orchestrator["spec"]["template"]["spec"]["initContainers"]
    assert migrations["command"] == ["alembic", "upgrade", "head"]
    memory = deployments["agents-platform-memory"]
    (memory_container,) = memory["spec"]["template"]["spec"]["containers"]
    assert memory_container["command"][:2] == ["uvicorn", "app.memory_main:app"]
    assert (
        memory_container["image"]
        == orchestrator["spec"]["template"]["spec"]["containers"][0]["image"]
    )
    assert "agents-memory" in by_kind(docs, "Service")
    for deployment in deployments.values():
        pod = deployment["spec"]["template"]["spec"]
        assert pod["securityContext"]["runAsNonRoot"] is True
        assert pod["automountServiceAccountToken"] is False
        for container in containers(deployment):
            assert container["securityContext"]["allowPrivilegeEscalation"] is False
            assert container["image"].startswith("ghcr.io/hgsmn/agents-platform-")
    for account in by_kind(docs, "ServiceAccount").values():
        assert account["automountServiceAccountToken"] is False


def test_database_and_secrets_come_from_existing_secrets() -> None:
    docs = render("secrets.existingSecret=agents-secrets")
    orchestrator = by_kind(docs, "Deployment")["agents-platform-orchestrator"]
    for container in containers(orchestrator):
        env = {e["name"]: e for e in container["env"]}
        assert env["DATABASE_URL"]["valueFrom"]["secretKeyRef"] == {
            "name": "agents-pg-cluster-app",
            "key": "uri",
        }
        refs = [source for source in container["envFrom"] if "secretRef" in source]
        assert refs == [{"secretRef": {"name": "agents-secrets"}}]
    config = by_kind(docs, "ConfigMap")["agents-platform-config"]["data"]
    assert not set(config) & set(SECRET_KEYS)
    assert config["MEMORY_HOST"] == "agents-memory.team-ns.svc"
    assert config["MEMORY_PUBLIC_URL"] == "http://agents-memory.team-ns.svc/mcp"
    assert config["AGENT_IMAGE"] == "ghcr.io/hgsmn/agents-platform-agent:latest"


def test_network_policies() -> None:
    policies = by_kind(render(), "NetworkPolicy")
    memory = policies["agents-platform-memory"]["spec"]
    assert memory["policyTypes"] == ["Ingress", "Egress"]
    sources = memory["ingress"][0]["from"]
    assert {"namespaceSelector": {"matchLabels": {"openshell.io/workspace": "true"}}} in sources
    assert {"podSelector": {}} in sources  # platform namespace
    database, dns = memory["egress"]
    assert database["to"] == [
        {"podSelector": {"matchLabels": {"cnpg.io/cluster": "agents-pg-cluster"}}}
    ]
    assert {p["port"] for p in dns["ports"]} == {53}
    orchestrator = policies["agents-platform-orchestrator"]["spec"]
    assert orchestrator["policyTypes"] == ["Ingress"]
    (rule,) = orchestrator["ingress"]
    (source,) = rule["from"]
    assert source["namespaceSelector"]["matchLabels"] == {
        "kubernetes.io/metadata.name": "ingress-nginx"
    }
    assert not by_kind(render("networkPolicy.enabled=false"), "NetworkPolicy")


def test_ingress_routes_the_api_to_the_orchestrator() -> None:
    assert not by_kind(render(), "Ingress")
    (ingress,) = by_kind(render("ingress.enabled=true"), "Ingress").values()
    paths = {
        p["path"]: p["backend"]["service"]["name"]
        for p in ingress["spec"]["rules"][0]["http"]["paths"]
    }
    assert paths == {"/api": "agents-platform", "/": "agents-platform-frontend"}


def test_dev_values_for_onyxia() -> None:
    helm = helm_binary()
    if helm is None:
        pytest.skip("helm is not installed")
    result = subprocess.run(  # noqa: S603
        [
            helm,
            "template",
            "agents-platform",
            str(CHART),
            "-f",
            str(ROOT / "deploy/dev/values.yaml"),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    docs = [doc for doc in yaml.safe_load_all(result.stdout) if doc]
    config = by_kind(docs, "ConfigMap")["agents-platform-config"]["data"]
    assert config["RUNTIME"] == "fake"
    assert config["AUTH_MODE"] == "dev" and config["ENV"] == "dev"  # dev auth is refused in prod
    assert config["PROVISIONING"] == "fake" and config["GITHUB_MODE"] == "fake"
    orchestrator = by_kind(docs, "Deployment")["agents-platform-orchestrator"]
    init = orchestrator["spec"]["template"]["spec"]["initContainers"]
    assert [c["name"] for c in init] == ["migrations", "demo-seed"]
    assert init[1]["command"] == ["python", "-m", "app.demo_seed"]
    for container in containers(orchestrator):
        assert container["image"] == "ghcr.io/hgsmn/agents-platform-backend:main"
        assert "envFrom" in container and len(container["envFrom"]) == 1  # no Secret needed
        env = {e["name"]: e for e in container["env"]}
        assert env["DATABASE_URL"]["valueFrom"]["secretKeyRef"]["name"] == "agents-pg-cluster-app"
    assert not by_kind(docs, "Ingress") and not by_kind(docs, "NetworkPolicy")
    # The front talks to the API through port-forwards: its origin is allowed.
    assert config["CORS_ORIGINS"] == "http://localhost:8080"
