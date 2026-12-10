import asyncio
import random

import pytest

from app.config import Settings
from app.runtime.fake import FakePrEvent, FakeRuntime
from app.runtime.ports import SandboxRuntime, SandboxRuntimeError, SandboxSpec, SandboxState

WS = "team-a"


def make_spec(name: str = "task-1", **labels: str) -> SandboxSpec:
    return SandboxSpec(
        name=name,
        workspace=WS,
        image="agent:latest",
        command=["/opt/agent/run.sh"],
        env={"BRANCH_NAME": f"agent/{name}", "REPO_FULL_NAME": "org/repo"},
        providers=["proj-x-llm"],
        policy_yaml="version: 1\n",
        labels={"task-id": name, "project-id": "p1", **labels},
        timeout_seconds=3600,
    )


async def wait_for_state(runtime: FakeRuntime, name: str, state: SandboxState) -> None:
    for _ in range(400):
        if await runtime.get_state(WS, name) == state:
            return
        await asyncio.sleep(0.005)
    raise AssertionError(f"{name} never reached {state}")


class Recorder:
    def __init__(self) -> None:
        self.events: list[FakePrEvent] = []
        self.states_at_call: list[SandboxState] = []
        self.runtime: FakeRuntime | None = None

    async def __call__(self, event: FakePrEvent) -> None:
        if self.runtime is not None:
            self.states_at_call.append(await self.runtime.get_state(WS, event.spec.name))
        self.events.append(event)


def test_fake_satisfies_port() -> None:
    runtime: SandboxRuntime = FakeRuntime()
    assert runtime is not None


async def test_lifecycle_succeeded() -> None:
    runtime = FakeRuntime(run_seconds=0.05)
    await runtime.create(make_spec())
    assert await runtime.get_state(WS, "task-1") == SandboxState.CREATING
    await wait_for_state(runtime, "task-1", SandboxState.RUNNING)
    await wait_for_state(runtime, "task-1", SandboxState.SUCCEEDED)
    assert [s.name for s in runtime.created] == ["task-1"]
    await runtime.aclose()


async def test_lifecycle_failed_outcome() -> None:
    runtime = FakeRuntime(run_seconds=0.02, outcome="failed")
    await runtime.create(make_spec())
    await wait_for_state(runtime, "task-1", SandboxState.FAILED)
    await runtime.aclose()


async def test_random_outcome_draws_both() -> None:
    runtime = FakeRuntime(run_seconds=60, outcome="random", rng=random.Random(1))  # noqa: S311
    outcomes = set()
    for i in range(20):
        await runtime.create(make_spec(f"t{i}"))
        await runtime.finish(WS, f"t{i}")
        outcomes.add(await runtime.get_state(WS, f"t{i}"))
    assert outcomes == {SandboxState.SUCCEEDED, SandboxState.FAILED}
    await runtime.aclose()


async def test_unknown_sandbox_is_lost() -> None:
    assert await FakeRuntime().get_state(WS, "nope") == SandboxState.LOST


async def test_forced_state_stops_lifecycle() -> None:
    runtime = FakeRuntime(run_seconds=0.02)
    await runtime.create(make_spec())
    runtime.set_state(WS, "task-1", SandboxState.FAILED)
    await asyncio.sleep(0.1)
    assert await runtime.get_state(WS, "task-1") == SandboxState.FAILED
    with pytest.raises(SandboxRuntimeError):
        runtime.set_state(WS, "unknown", SandboxState.RUNNING)
    await runtime.aclose()


async def test_no_forcing_while_pr_hook_runs() -> None:
    release = asyncio.Event()
    runtime = FakeRuntime(run_seconds=0.01, simulate_pr=True, merge_seconds=60)

    async def slow_hook(event: FakePrEvent) -> None:
        await release.wait()

    runtime.pr_hook = slow_hook
    await runtime.create(make_spec())
    for _ in range(400):
        if runtime._sandboxes[(WS, "task-1")].completing:
            break
        await asyncio.sleep(0.005)
    with pytest.raises(SandboxRuntimeError, match="is ending"):
        await runtime.finish(WS, "task-1")
    with pytest.raises(SandboxRuntimeError, match="is ending"):
        runtime.set_state(WS, "task-1", SandboxState.FAILED)
    release.set()
    await wait_for_state(runtime, "task-1", SandboxState.SUCCEEDED)
    await runtime.aclose()


async def test_finish_forces_outcome() -> None:
    runtime = FakeRuntime(run_seconds=60)
    await runtime.create(make_spec())
    await runtime.finish(WS, "task-1", "failed")
    assert await runtime.get_state(WS, "task-1") == SandboxState.FAILED
    with pytest.raises(SandboxRuntimeError, match="already ended"):
        await runtime.finish(WS, "task-1")


async def test_delete_is_idempotent() -> None:
    runtime = FakeRuntime(run_seconds=60)
    await runtime.create(make_spec())
    await runtime.delete(WS, "task-1")
    await runtime.delete(WS, "task-1")
    await runtime.delete(WS, "never-created")
    assert await runtime.get_state(WS, "task-1") == SandboxState.LOST
    assert runtime.deleted == [(WS, "task-1")]
    # The name can be reused once deleted.
    await runtime.create(make_spec())
    await runtime.aclose()


async def test_delete_stops_running_sandbox_without_pr() -> None:
    recorder = Recorder()
    runtime = FakeRuntime(run_seconds=0.05, simulate_pr=True, merge_seconds=0, pr_hook=recorder)
    await runtime.create(make_spec())
    await runtime.delete(WS, "task-1")
    await asyncio.sleep(0.15)
    assert recorder.events == []
    await runtime.aclose()


async def test_duplicate_create_and_forced_failure() -> None:
    runtime = FakeRuntime(run_seconds=60)
    await runtime.create(make_spec())
    with pytest.raises(SandboxRuntimeError, match="already exists"):
        await runtime.create(make_spec())
    runtime.fail_next_create("gateway down")
    with pytest.raises(SandboxRuntimeError, match="gateway down"):
        await runtime.create(make_spec("task-2"))
    await runtime.create(make_spec("task-2"))  # only the next call fails
    assert [s.name for s in runtime.created] == ["task-1", "task-2"]
    await runtime.aclose()


async def test_list_filters_by_workspace_and_labels() -> None:
    runtime = FakeRuntime(run_seconds=60)
    await runtime.create(make_spec("a", role="worker"))
    await runtime.create(make_spec("b"))
    await runtime.create(make_spec("c").model_copy(update={"workspace": "other"}))
    runtime.register(WS, "seeded", labels={"project-id": "p2"})
    assert await runtime.list(WS, {}) == ["a", "b", "seeded"]
    assert await runtime.list(WS, {"project-id": "p1"}) == ["a", "b"]
    assert await runtime.list(WS, {"project-id": "p1", "role": "worker"}) == ["a"]
    assert await runtime.list("other", {}) == ["c"]
    await runtime.aclose()


async def test_registered_sandbox_keeps_its_state() -> None:
    runtime = FakeRuntime(run_seconds=0.01)
    runtime.register(WS, "demo", state=SandboxState.RUNNING)
    await asyncio.sleep(0.05)
    assert await runtime.get_state(WS, "demo") == SandboxState.RUNNING
    await runtime.aclose()


async def test_pr_simulation_opened_then_merged() -> None:
    recorder = Recorder()
    runtime = FakeRuntime(run_seconds=0.02, simulate_pr=True, merge_seconds=0.05, pr_hook=recorder)
    recorder.runtime = runtime
    spec = make_spec()
    await runtime.create(spec)
    await wait_for_state(runtime, "task-1", SandboxState.SUCCEEDED)
    assert [e.action for e in recorder.events] == ["opened"]
    # The PR is opened while the sandbox is still running (no "succeeded without PR").
    assert recorder.states_at_call == [SandboxState.RUNNING]
    # The reconciler deletes the sandbox once the task is in review: the merge still happens.
    await runtime.delete(WS, "task-1")
    for _ in range(400):
        if len(recorder.events) == 2:
            break
        await asyncio.sleep(0.005)
    assert [e.action for e in recorder.events] == ["opened", "merged"]
    assert recorder.events[0].pr_number == recorder.events[1].pr_number
    assert recorder.events[0].spec == spec
    assert recorder.events[0].spec.env["BRANCH_NAME"] == "agent/task-1"


async def test_pr_simulation_via_finish() -> None:
    recorder = Recorder()
    runtime = FakeRuntime(run_seconds=60, simulate_pr=True, merge_seconds=60, pr_hook=recorder)
    await runtime.create(make_spec("a"))
    await runtime.create(make_spec("b"))
    await runtime.finish(WS, "a")
    await runtime.finish(WS, "b")
    numbers = [(e.action, e.pr_number) for e in recorder.events]
    assert numbers == [("opened", 1001), ("opened", 1002)]
    await runtime.aclose()  # cancels pending merges
    assert len(recorder.events) == 2


async def test_no_pr_when_failed_or_disabled() -> None:
    recorder = Recorder()
    runtime = FakeRuntime(run_seconds=60, simulate_pr=True, merge_seconds=0, pr_hook=recorder)
    await runtime.create(make_spec("a"))
    await runtime.finish(WS, "a", "failed")
    disabled = FakeRuntime(run_seconds=60, simulate_pr=False, merge_seconds=0, pr_hook=recorder)
    await disabled.create(make_spec("b"))
    await disabled.finish(WS, "b")
    await asyncio.sleep(0.02)
    assert recorder.events == []
    assert await disabled.get_state(WS, "b") == SandboxState.SUCCEEDED


async def test_hook_failure_does_not_break_run() -> None:
    async def broken(event: FakePrEvent) -> None:
        raise RuntimeError("boom")

    runtime = FakeRuntime(run_seconds=0.01, simulate_pr=True, merge_seconds=0, pr_hook=broken)
    await runtime.create(make_spec())
    await wait_for_state(runtime, "task-1", SandboxState.SUCCEEDED)
    await asyncio.sleep(0.02)
    await runtime.aclose()


def test_from_settings() -> None:
    settings = Settings(
        fake_run_seconds=3, fake_outcome="random", fake_simulate_pr=False, fake_merge_seconds=7
    )
    runtime = FakeRuntime.from_settings(settings)
    assert (runtime.run_seconds, runtime.outcome, runtime.simulate_pr, runtime.merge_seconds) == (
        3,
        "random",
        False,
        7,
    )
