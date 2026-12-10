"""In-memory sandbox runtime used by default in dev and tests (SPEC §6.1).

Lifecycle of a sandbox created with `create()`:

    creating --(startup delay)--> running --(run_seconds)--> succeeded | failed

The outcome comes from `outcome` (`succeeded`, `failed` or `random`). When `simulate_pr` is on and a
`pr_hook` is set, a successful run calls the hook with an `opened` event *before* the sandbox turns
`succeeded` (a real agent opens its PR before exiting), then with a `merged` event `merge_seconds`
later. The merge is independent of the sandbox: deleting the sandbox (which the reconciler does once
the task is in review) does not cancel it.

Test helpers: `set_state()` forces a state, `finish()` ends a run immediately, `register()` declares
a sandbox that exists without having been created here (demo seed), `fail_next_create()` makes the
next `create()` raise.
"""

from __future__ import annotations

import asyncio
import logging
import random
from collections.abc import Awaitable, Callable, Coroutine
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Literal

from app.runtime.ports import TERMINAL_STATES, SandboxRuntimeError, SandboxSpec, SandboxState

if TYPE_CHECKING:
    from app.config import Settings

logger = logging.getLogger(__name__)

Outcome = Literal["succeeded", "failed", "random"]


@dataclass(frozen=True)
class FakePrEvent:
    """Simulated GitHub pull request event for `spec` (branch and repo in `spec.env`)."""

    action: Literal["opened", "merged"]
    pr_number: int
    spec: SandboxSpec


PrHook = Callable[[FakePrEvent], Awaitable[None]]


@dataclass
class _Sandbox:
    spec: SandboxSpec
    state: SandboxState
    lifecycle: asyncio.Task[None] | None = field(default=None, repr=False)
    completing: bool = False  # the end-of-run PR hook is being awaited


class FakeRuntime:
    def __init__(
        self,
        *,
        run_seconds: float = 20,
        outcome: Outcome = "succeeded",
        simulate_pr: bool = False,
        merge_seconds: float = 30,
        pr_hook: PrHook | None = None,
        rng: random.Random | None = None,
    ) -> None:
        self.run_seconds = run_seconds
        self.outcome: Outcome = outcome
        self.simulate_pr = simulate_pr
        self.merge_seconds = merge_seconds
        self.pr_hook = pr_hook
        self._rng = rng or random.Random()  # noqa: S311 - simulation, not security
        self._sandboxes: dict[tuple[str, str], _Sandbox] = {}
        self._background: set[asyncio.Task[None]] = set()
        self._next_create_error: str | None = None
        self._pr_counter = 1000  # far from the small numbers of demo data
        # Observation for tests.
        self.created: list[SandboxSpec] = []
        self.deleted: list[tuple[str, str]] = []

    @classmethod
    def from_settings(cls, settings: Settings, pr_hook: PrHook | None = None) -> FakeRuntime:
        return cls(
            run_seconds=settings.fake_run_seconds,
            outcome=settings.fake_outcome,
            simulate_pr=settings.fake_simulate_pr,
            merge_seconds=settings.fake_merge_seconds,
            pr_hook=pr_hook,
        )

    # --- SandboxRuntime -------------------------------------------------------------------------

    async def create(self, spec: SandboxSpec) -> None:
        if self._next_create_error is not None:
            message, self._next_create_error = self._next_create_error, None
            raise SandboxRuntimeError(message)
        key = (spec.workspace, spec.name)
        if key in self._sandboxes:
            raise SandboxRuntimeError(f"sandbox {spec.name!r} already exists in {spec.workspace!r}")
        sandbox = _Sandbox(spec=spec, state=SandboxState.CREATING)
        self._sandboxes[key] = sandbox
        self.created.append(spec)
        sandbox.lifecycle = self._spawn(self._run(sandbox))

    async def get_state(self, workspace: str, name: str) -> SandboxState:
        sandbox = self._sandboxes.get((workspace, name))
        return sandbox.state if sandbox else SandboxState.LOST

    async def delete(self, workspace: str, name: str) -> None:
        sandbox = self._sandboxes.pop((workspace, name), None)
        if sandbox is None:
            return
        self._cancel_lifecycle(sandbox)
        self.deleted.append((workspace, name))

    async def list(self, workspace: str, labels: dict[str, str]) -> list[str]:
        return sorted(
            name
            for (ws, name), sandbox in self._sandboxes.items()
            if ws == workspace and labels.items() <= sandbox.spec.labels.items()
        )

    # --- Test helpers ---------------------------------------------------------------------------

    def set_state(self, workspace: str, name: str, state: SandboxState) -> None:
        """Force the state of an existing sandbox; its simulated lifecycle stops."""
        sandbox = self._get(workspace, name)
        self._check_not_completing(sandbox)
        self._cancel_lifecycle(sandbox)
        sandbox.state = state

    async def finish(
        self, workspace: str, name: str, outcome: Literal["succeeded", "failed"] | None = None
    ) -> None:
        """End the run now, as if `run_seconds` had elapsed (PR hook included)."""
        sandbox = self._get(workspace, name)
        if sandbox.state in TERMINAL_STATES:
            raise SandboxRuntimeError(f"sandbox {name!r} has already ended")
        self._check_not_completing(sandbox)
        self._cancel_lifecycle(sandbox)
        await self._complete(sandbox, outcome)

    def register(
        self,
        workspace: str,
        name: str,
        *,
        state: SandboxState = SandboxState.RUNNING,
        labels: dict[str, str] | None = None,
    ) -> None:
        """Declare a sandbox that exists without simulated lifecycle (e.g. a demo run)."""
        spec = SandboxSpec(
            name=name,
            workspace=workspace,
            image="fake",
            command=[],
            policy_yaml="",
            labels=labels or {},
            timeout_seconds=0,
        )
        self._sandboxes[(workspace, name)] = _Sandbox(spec=spec, state=state)

    def adopt(self, spec: SandboxSpec) -> None:
        """Resume a run the database believes active (process restart, demo seed): the sandbox
        is `running` and ends after `run_seconds`, like a freshly created one."""
        if (spec.workspace, spec.name) in self._sandboxes:
            return
        sandbox = _Sandbox(spec=spec, state=SandboxState.RUNNING)
        self._sandboxes[(spec.workspace, spec.name)] = sandbox
        sandbox.lifecycle = self._spawn(self._run(sandbox, startup=False))

    def fail_next_create(self, message: str = "simulated create failure") -> None:
        self._next_create_error = message

    async def aclose(self) -> None:
        """Cancel every simulated lifecycle and pending merge (application shutdown)."""
        tasks = list(self._background)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    # --- Internals ------------------------------------------------------------------------------

    def _get(self, workspace: str, name: str) -> _Sandbox:
        try:
            return self._sandboxes[(workspace, name)]
        except KeyError:
            raise SandboxRuntimeError(f"unknown sandbox {name!r} in {workspace!r}") from None

    @staticmethod
    def _check_not_completing(sandbox: _Sandbox) -> None:
        if sandbox.completing:
            raise SandboxRuntimeError(f"sandbox {sandbox.spec.name!r} is ending")

    def _spawn(self, coro: Coroutine[Any, Any, None]) -> asyncio.Task[None]:
        task = asyncio.create_task(coro)
        self._background.add(task)
        task.add_done_callback(self._background.discard)
        return task

    def _cancel_lifecycle(self, sandbox: _Sandbox) -> None:
        task, sandbox.lifecycle = sandbox.lifecycle, None
        if task is not None and task is not asyncio.current_task():
            task.cancel()

    async def _run(self, sandbox: _Sandbox, *, startup: bool = True) -> None:
        if startup:
            await asyncio.sleep(min(1.0, self.run_seconds / 10))
            sandbox.state = SandboxState.RUNNING
        await asyncio.sleep(self.run_seconds)
        sandbox.lifecycle = None
        await self._complete(sandbox, None)

    async def _complete(
        self, sandbox: _Sandbox, outcome: Literal["succeeded", "failed"] | None
    ) -> None:
        if outcome is None:
            outcome = self._draw_outcome()
        if outcome == "succeeded" and self.simulate_pr and self.pr_hook is not None:
            self._pr_counter += 1
            number = self._pr_counter
            sandbox.completing = True
            try:
                await self._call_hook(FakePrEvent("opened", number, sandbox.spec))
            finally:
                sandbox.completing = False
            self._spawn(self._merge_later(FakePrEvent("merged", number, sandbox.spec)))
        sandbox.state = SandboxState(outcome)

    def _draw_outcome(self) -> Literal["succeeded", "failed"]:
        if self.outcome == "random":
            return "succeeded" if self._rng.random() < 0.5 else "failed"
        return self.outcome

    async def _merge_later(self, event: FakePrEvent) -> None:
        await asyncio.sleep(self.merge_seconds)
        await self._call_hook(event)

    async def _call_hook(self, event: FakePrEvent) -> None:
        assert self.pr_hook is not None
        try:
            await self.pr_hook(event)
        except Exception:
            logger.exception(
                "fake PR hook failed",
                extra={"action": event.action, "task_id": event.spec.labels.get("task-id")},
            )
