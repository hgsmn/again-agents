"""Rendering of OpenShell sandbox policies from `policies/*.yaml.j2` (SPEC §6.5)."""

from __future__ import annotations

import re
from pathlib import Path

import jinja2
import yaml
from pydantic import BaseModel, Field, field_validator

# backend/app/runtime/policy.py -> repository root
DEFAULT_POLICIES_DIR = Path(__file__).resolve().parents[3] / "policies"

# Binaries allowed to reach the network from the sandbox; refined with the agent image (T19).
DEFAULT_AGENT_BINARIES: tuple[str, ...] = (
    "/usr/bin/git",
    "/usr/lib/git-core/git-remote-http",
    "/usr/lib/git-core/git-remote-https",
    "/usr/bin/curl",
    "/usr/bin/gh",
    "/usr/bin/node",
    "/usr/local/bin/node",
    # Claude Code CLI (npm package shipping a native binary since 2.1.x), see agent-image/.
    "/usr/local/lib/node_modules/@anthropic-ai/claude-code/bin/claude.exe",
    "/usr/bin/python3*",
)

# Always used with fullmatch (`$` would accept a trailing newline).
_REPO = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
_LABEL = r"[A-Za-z0-9]([A-Za-z0-9-]*[A-Za-z0-9])?"
_HOST = re.compile(rf"{_LABEL}(\.{_LABEL})*")
_SEGMENT = re.compile(r"\*\*|[A-Za-z0-9_.-]*\*?[A-Za-z0-9_.-]*")  # `**` only as a whole segment
# Optional `*` suffix only (e.g. python3*); `@` for npm scopes (no glob meaning).
_BINARY = re.compile(r"(/[A-Za-z0-9_.@-]+)+\*?")


def _valid_path_glob(value: str) -> bool:
    if not value.startswith("/"):
        return False
    return all(_SEGMENT.fullmatch(s) for s in value[1:].split("/"))


class PolicyError(ValueError):
    """Invalid policy input or template output."""


class PolicyContext(BaseModel):
    repo_full_name: str
    llm_host: str
    llm_port: int = Field(default=443, gt=0, lt=65536)
    memory_host: str
    memory_port: int = Field(default=80, gt=0, lt=65536)
    mcp_host: str = ""  # empty = MCPoral not wired, block omitted
    mcp_port: int = Field(default=443, gt=0, lt=65536)
    mcp_path: str = "/**"
    git_host: str = "github.com"
    github_api_host: str = "api.github.com"  # empty = block omitted
    package_mirror_host: str = ""  # empty = block omitted
    # Provider bound to the git and GitHub API endpoints (endpointless profile); empty = none.
    github_provider: str = ""
    agent_binaries: list[str] = Field(default_factory=lambda: list(DEFAULT_AGENT_BINARIES))

    @field_validator("repo_full_name")
    @classmethod
    def _repo(cls, value: str) -> str:
        # No glob characters: a repository name must never widen the git rules.
        if not _REPO.fullmatch(value) or ".." in value:
            raise ValueError(f"invalid repository full name: {value!r}")
        return value

    @field_validator("llm_host", "memory_host", "git_host")
    @classmethod
    def _required_host(cls, value: str) -> str:
        if not _HOST.fullmatch(value):
            raise ValueError(f"invalid host: {value!r}")
        return value

    @field_validator("mcp_host", "github_api_host", "package_mirror_host")
    @classmethod
    def _optional_host(cls, value: str) -> str:
        if value and not _HOST.fullmatch(value):
            raise ValueError(f"invalid host: {value!r}")
        return value

    @field_validator("mcp_path")
    @classmethod
    def _path(cls, value: str) -> str:
        if not _valid_path_glob(value):
            raise ValueError(f"invalid path glob: {value!r}")
        return value

    @field_validator("github_provider")
    @classmethod
    def _provider(cls, value: str) -> str:
        if value and not _HOST.fullmatch(value):
            raise ValueError(f"invalid provider name: {value!r}")
        return value

    @field_validator("agent_binaries")
    @classmethod
    def _binaries(cls, value: list[str]) -> list[str]:
        if not value or any(not _BINARY.fullmatch(b) or ".." in b for b in value):
            raise ValueError("agent_binaries must be a non-empty list of absolute paths")
        return value


def render_policy(template: str, context: PolicyContext, policies_dir: Path | None = None) -> str:
    """Render `policies/<template>` and check that the result is a YAML mapping."""
    directory = policies_dir or DEFAULT_POLICIES_DIR
    env = jinja2.Environment(
        loader=jinja2.FileSystemLoader(directory),
        undefined=jinja2.StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
        keep_trailing_newline=True,
        autoescape=False,  # noqa: S701 - YAML output, values are emitted with tojson
    )
    try:
        rendered = env.get_template(template).render(**context.model_dump())
    except jinja2.TemplateNotFound:
        raise PolicyError(f"unknown policy template {template!r} in {directory}") from None
    try:
        document = yaml.safe_load(rendered)
    except yaml.YAMLError as exc:
        raise PolicyError(f"policy template {template!r} produced invalid YAML: {exc}") from exc
    if not isinstance(document, dict) or document.get("version") != 1:
        raise PolicyError(f"policy template {template!r} must produce a mapping with version: 1")
    return rendered
