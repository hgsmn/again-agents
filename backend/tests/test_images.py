"""Static checks of the container images (T30): no Docker here, the CI builds them (T31)."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BACKEND_DOCKERFILE = ROOT / "backend" / "Dockerfile"
FRONTEND_DOCKERFILE = ROOT / "frontend" / "Dockerfile"
CREDENTIAL_ASSIGNMENT = re.compile(r"\b\w*(KEY|TOKEN|PASSWORD|SECRET)\w*=", re.IGNORECASE)


def instructions(dockerfile: Path) -> list[tuple[str, str]]:
    """(INSTRUCTION, arguments) pairs, continuation lines joined, comments dropped."""
    text = re.sub(r"\\\n", " ", dockerfile.read_text())
    pairs = []
    for line in text.splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            keyword, _, rest = line.partition(" ")
            pairs.append((keyword.upper(), rest.strip()))
    return pairs


def test_backend_image_is_multi_stage_and_non_root() -> None:
    steps = instructions(BACKEND_DOCKERFILE)
    froms = [args for keyword, args in steps if keyword == "FROM"]
    assert len(froms) >= 3  # uv, build, runtime
    final_stage = steps[max(i for i, (k, _) in enumerate(steps) if k == "FROM") :]
    users = [args for keyword, args in final_stage if keyword == "USER"]
    assert users and users[-1] not in ("root", "0")
    # The runtime stage gets the virtualenv from the build stage, never runs uv itself.
    runs = " ".join(args for keyword, args in final_stage if keyword == "RUN")
    assert "uv" not in runs.split()
    assert any(k == "COPY" and "--from=build /opt/venv" in a for k, a in final_stage)


def test_backend_image_installs_locked_runtime_dependencies_with_openshell() -> None:
    content = BACKEND_DOCKERFILE.read_text()
    assert "uv sync --frozen --no-dev --extra openshell" in content


def test_backend_image_default_command_is_the_orchestrator() -> None:
    steps = instructions(BACKEND_DOCKERFILE)
    (cmd,) = [args for keyword, args in steps if keyword == "CMD"]
    assert '"uvicorn", "app.main:app"' in cmd
    # The memory service and the migrations are the same image with another command.
    content = BACKEND_DOCKERFILE.read_text()
    assert "app.memory_main:app" in content
    assert "alembic upgrade head" in content


def test_backend_image_copies_what_the_app_reads_at_run_time() -> None:
    copied = [args for keyword, args in instructions(BACKEND_DOCKERFILE) if keyword == "COPY"]
    sources = {args.split()[0] for args in copied if not args.startswith("--")}
    assert {"backend/app", "backend/alembic.ini", "policies"} <= sources
    for source in sources:
        assert (ROOT / source).exists(), source
    # policies/ must sit next to backend/ (DEFAULT_POLICIES_DIR = parents[3] of policy.py).
    assert any(args == "policies /app/policies" for args in copied)
    assert any(args == "backend/app /app/backend/app" for args in copied)


def test_dockerignore_keeps_the_context_small_but_sufficient() -> None:
    rules = [
        line
        for line in (ROOT / ".dockerignore").read_text().splitlines()
        if line and not line.startswith("#")
    ]
    assert rules[0] == "**"
    for needed in ("backend/pyproject.toml", "backend/uv.lock", "backend/app/", "policies/"):
        assert f"!{needed}" in rules


def test_no_secret_in_images() -> None:
    for dockerfile in (BACKEND_DOCKERFILE, FRONTEND_DOCKERFILE):
        assert not CREDENTIAL_ASSIGNMENT.search(dockerfile.read_text()), dockerfile


def test_frontend_image_is_the_starter_nginx_running_as_non_root() -> None:
    steps = instructions(FRONTEND_DOCKERFILE)
    froms = [args for keyword, args in steps if keyword == "FROM"]
    assert froms[-1].startswith("nginxinc/nginx-unprivileged")
    users = [args for keyword, args in steps if keyword == "USER"]
    assert users[-1] not in ("root", "0")


def test_frontend_types_are_generated_before_the_build() -> None:
    """`npm ci` runs before the sources are copied, so its postinstall generates no types."""
    steps = instructions(FRONTEND_DOCKERFILE)
    build = next(args for _, args in steps if "npm run build" in args)
    assert build.index("vite-envs update-types") < build.index("npm run build")
    assert steps.index(("COPY", ". .")) < steps.index(("RUN", build))
