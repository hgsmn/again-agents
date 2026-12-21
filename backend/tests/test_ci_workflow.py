"""The CI workflow must stay valid and run the same commands as the Makefile."""

from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]


def _load_ci() -> dict[str, Any]:
    data = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text())
    assert isinstance(data, dict)
    return data


def _runs(job: dict[str, Any]) -> list[str]:
    return [step["run"].strip() for step in job["steps"] if "run" in step]


def test_ci_yaml_is_valid() -> None:
    ci = _load_ci()
    assert set(ci["jobs"]) == {"backend", "frontend"}
    services = ci["jobs"]["backend"]["services"]
    assert services["postgres"]["image"] == "postgres:16"
    assert "localhost:5432" in ci["jobs"]["backend"]["env"]["TEST_DATABASE_URL"]


def test_ci_commands_match_makefile() -> None:
    makefile = (ROOT / "Makefile").read_text()
    backend_runs = _runs(_load_ci()["jobs"]["backend"])
    lint = "uv run ruff check . && uv run ruff format --check . && uv run mypy"
    assert lint in backend_runs
    assert lint.replace("uv run", "$(UV) run") in makefile
    assert "make test" in backend_runs

    frontend_runs = _runs(_load_ci()["jobs"]["frontend"])
    for cmd in ("npm ci", "npm run lint", "npx vitest run"):
        assert cmd in frontend_runs
        assert cmd in makefile
    assert "npm run build" in frontend_runs


def _load_images() -> dict[str, Any]:
    data = yaml.safe_load((ROOT / ".github/workflows/images.yml").read_text())
    assert isinstance(data, dict)
    return data


def test_images_workflow_builds_the_three_images_on_main_and_tags() -> None:
    workflow = _load_images()
    triggers = workflow.get("on", workflow.get(True))  # PyYAML reads `on` as a boolean
    assert triggers == {"push": {"branches": ["main"], "tags": ["v*"]}}
    assert workflow["permissions"] == {"contents": "read", "packages": "write"}
    (job,) = workflow["jobs"].values()
    matrix = {entry["image"]: entry for entry in job["strategy"]["matrix"]["include"]}
    assert set(matrix) == {"backend", "frontend", "agent"}
    for entry in matrix.values():
        assert (ROOT / entry["context"]).is_dir()
        assert (ROOT / entry["file"]).is_file()
    assert matrix["backend"]["context"] == "."  # backend/Dockerfile also copies policies/


def test_images_workflow_pushes_with_build_push_action_under_the_chart_names() -> None:
    (job,) = _load_images()["jobs"].values()
    steps = {step.get("uses", "").split("@")[0]: step for step in job["steps"]}
    build = steps["docker/build-push-action"]["with"]
    assert build["push"] is True
    assert build["file"] == "${{ matrix.file }}"
    meta = steps["docker/metadata-action"]["with"]
    assert meta["images"] == (
        "ghcr.io/${{ github.repository_owner }}/agents-platform-${{ matrix.image }}"
    )
    assert steps["docker/login-action"]["with"]["registry"] == "ghcr.io"
