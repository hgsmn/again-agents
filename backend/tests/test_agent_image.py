"""Agent runner script (agent-image/run.sh) run against stub `git`, `gh` and `claude` commands."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
RUN_SH = ROOT / "agent-image" / "run.sh"
DOCKERFILE = ROOT / "agent-image" / "Dockerfile"

STUB = """#!/usr/bin/env bash
printf '%s\\n' "$(basename "$0") $*" >> "$STUB_LOG"
case "$(basename "$0") $1" in
  "git ls-remote") exit "${REMOTE_BRANCH_EXIT:-2}" ;;
  "git clone") mkdir -p repo ;;
  "git check-ref-format") exec /usr/bin/git "$@" ;;
  "claude -p") printf 'stdin: %s\n' "$(cat)" >> "$STUB_LOG"; exit "${AGENT_EXIT:-0}" ;;
esac
exit 0
"""

SECRETS = {
    "LLM_API_KEY": "llm-secret-value",
    "MEMORY_TOKEN": "memory-secret-value",
    "GH_TOKEN": "gh-secret-value",
}


@pytest.fixture
def stubs(tmp_path: Path) -> Path:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name in ("git", "gh", "claude"):
        stub = bin_dir / name
        stub.write_text(STUB)
        stub.chmod(0o755)
    return bin_dir


def run(
    tmp_path: Path, stubs: Path, **env: str
) -> tuple[subprocess.CompletedProcess[str], list[str]]:
    log = tmp_path / "calls.log"
    base = {
        "PATH": f"{stubs}:/usr/bin:/bin",
        "HOME": str(tmp_path),
        "STUB_LOG": str(log),
        "AGENT_WORKDIR": str(tmp_path / "work"),
        "TASK_PROMPT": "Fix the bug",
        "TASK_ID": "0b7c2a7e-0000-0000-0000-000000000001",
        "REPO_FULL_NAME": "org/repo",
        "BRANCH_NAME": "agent/task-0b7c2a7e",
        "DEFAULT_BRANCH": "main",
        "LLM_BASE_URL": "https://litellm.example.org",
        "LLM_MODEL": "default",
        "MEMORY_MCP_URL": "http://memory.svc/mcp",
        **SECRETS,
    }
    base.update(env)
    result = subprocess.run(  # noqa: S603 - fixed script, test environment
        ["/bin/bash", str(RUN_SH)],
        env=base,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    calls = log.read_text().splitlines() if log.exists() else []
    return result, calls


def test_script_syntax() -> None:
    subprocess.run(["/bin/bash", "-n", str(RUN_SH)], check=True)  # noqa: S603
    if shutil.which("shellcheck"):
        subprocess.run(["shellcheck", str(RUN_SH)], check=True)  # noqa: S603, S607


def test_happy_path(tmp_path: Path, stubs: Path) -> None:
    result, calls = run(tmp_path, stubs)
    assert result.returncode == 0, result.stderr
    assert "gh auth setup-git --hostname github.com" in calls
    assert "git clone --quiet --branch main https://github.com/org/repo.git repo" in calls
    assert "git checkout --quiet -b agent/task-0b7c2a7e" in calls
    assert (
        "claude mcp add --scope user --transport http project-memory http://memory.svc/mcp"
        " --header Authorization: Bearer memory-secret-value" in calls
    )
    assert not any(" tools " in c for c in calls)  # no MCPoral without MCP_URL
    assert (
        calls[-2]
        == "claude -p --dangerously-skip-permissions --output-format stream-json --verbose"
    )
    assert calls[-1] == "stdin: Fix the bug"
    for secret in SECRETS.values():
        assert secret not in result.stdout
        assert secret not in result.stderr


def test_prompt_starting_with_dash_is_not_an_option(tmp_path: Path, stubs: Path) -> None:
    result, calls = run(tmp_path, stubs, TASK_PROMPT="--help me")
    assert result.returncode == 0, result.stderr
    assert calls[-1] == "stdin: --help me"


def test_remote_query_failure_stops_the_run(tmp_path: Path, stubs: Path) -> None:
    result, calls = run(tmp_path, stubs, REMOTE_BRANCH_EXIT="128")
    assert result.returncode == 2
    assert not any(c.startswith("git checkout") for c in calls)


def test_github_token_fallback_and_enterprise_host(tmp_path: Path, stubs: Path) -> None:
    result, calls = run(tmp_path, stubs, GH_TOKEN="", GITHUB_TOKEN="x", GIT_HOST="ghe.example.org")
    assert result.returncode == 0, result.stderr
    assert "gh auth setup-git --hostname ghe.example.org" in calls
    assert "git clone --quiet --branch main https://ghe.example.org/org/repo.git repo" in calls


def test_no_github_token_skips_gh_setup(tmp_path: Path, stubs: Path) -> None:
    result, calls = run(tmp_path, stubs, GH_TOKEN="")
    assert result.returncode == 0, result.stderr
    assert not any(c.startswith("gh ") for c in calls)


def test_agent_exit_code_is_propagated(tmp_path: Path, stubs: Path) -> None:
    result, _ = run(tmp_path, stubs, AGENT_EXIT="3")
    assert result.returncode == 3


def test_mcporal_only_when_configured(tmp_path: Path, stubs: Path) -> None:
    result, calls = run(tmp_path, stubs, MCP_URL="https://mcp.example.org/p", MCP_TOKEN="t")
    assert result.returncode == 0, result.stderr
    assert (
        "claude mcp add --scope user --transport http tools https://mcp.example.org/p"
        " --header Authorization: Bearer t" in calls
    )
    _, calls = run(tmp_path, stubs, MCP_URL="https://mcp.example.org/p")
    assert "claude mcp add --scope user --transport http tools https://mcp.example.org/p" in calls


def test_relaunch_resumes_existing_branch(tmp_path: Path, stubs: Path) -> None:
    result, calls = run(tmp_path, stubs, REMOTE_BRANCH_EXIT="0")
    assert result.returncode == 0, result.stderr
    assert "git fetch --quiet origin agent/task-0b7c2a7e" in calls
    assert "git checkout --quiet -B agent/task-0b7c2a7e FETCH_HEAD" in calls


@pytest.mark.parametrize(
    "env",
    [
        {"TASK_PROMPT": ""},
        {"MEMORY_TOKEN": ""},
        {"LLM_API_KEY": ""},
        {"GIT_HOST": "evil.com/x?"},
        {"REPO_FULL_NAME": "org/../etc"},
        {"REPO_FULL_NAME": "org/repo;rm"},
        {"BRANCH_NAME": "main"},
        {"BRANCH_NAME": "bad..branch"},
    ],
)
def test_invalid_input_fails_before_cloning(
    tmp_path: Path, stubs: Path, env: dict[str, str]
) -> None:
    result, calls = run(tmp_path, stubs, **env)
    assert result.returncode == 2
    assert not any(c.startswith("git clone") for c in calls)


def test_dockerfile_has_no_secret_and_runs_as_non_root() -> None:
    content = DOCKERFILE.read_text()
    assert "/opt/agent/run.sh" in content
    # No variable named like a credential is assigned in the image (ARG/ENV/RUN).
    assert not re.search(r"\b\w*(KEY|TOKEN|PASSWORD|SECRET)\w*=", content, re.IGNORECASE)
    assert os.access(RUN_SH, os.X_OK)


def test_image_identity_and_workspace_match_openshell() -> None:
    """On Kubernetes, OpenShell runs the workload as UID 1000 and only /sandbox is writable."""
    content = DOCKERFILE.read_text()
    policy = (ROOT / "policies" / "worker.yaml.j2").read_text()
    assert "run_as_user: sandbox\n" in policy
    assert "run_as_group: sandbox\n" in policy
    assert "include_workdir: true\n" in policy
    # The `node` account of the base image (1000:1000) becomes `sandbox`.
    assert "groupmod --new-name sandbox node" in content
    assert "usermod --login sandbox --home /sandbox" in content
    assert "\nUSER sandbox\n" in content
    assert "\nWORKDIR /sandbox\n" in content
    assert "HOME=/sandbox" in content
    assert 'WORKDIR="${AGENT_WORKDIR:-/sandbox}"' in RUN_SH.read_text()
    for stale in ("/workspace", "/home/agent"):
        assert stale not in content + RUN_SH.read_text()
