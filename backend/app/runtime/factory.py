"""Selection of the sandbox runtime from the settings."""

from __future__ import annotations

from app.config import Settings
from app.runtime.fake import FakeRuntime, PrHook
from app.runtime.ports import SandboxRuntime


def build_runtime(settings: Settings, *, pr_hook: PrHook | None = None) -> SandboxRuntime:
    if settings.runtime == "fake":
        return FakeRuntime.from_settings(settings, pr_hook=pr_hook)
    # Imported here: the OpenShell SDK is an optional dependency (extra `openshell`).
    from app.runtime.openshell import OpenShellRuntime

    return OpenShellRuntime.from_settings(settings)
