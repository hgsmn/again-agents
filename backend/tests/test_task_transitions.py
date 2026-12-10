import itertools

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    GithubOutbox,
    OutboxAction,
    RunStatus,
    TaskEvent,
    TaskEventKind,
    TaskStatus,
)
from app.domain.tasks import (
    TRANSITIONS,
    Actor,
    ActorKind,
    FeedbackRequired,
    InvalidTransition,
    allowed_targets,
    transition,
)
from tests.factories import make_project, make_run, make_task

S = TaskStatus

ACTORS: dict[ActorKind, Actor] = {
    "system": Actor.system(),
    "github": Actor.github("octocat"),
    "human": Actor.human("user-sub-1"),
}

ALLOWED = sorted(
    ((frm, to, kind) for (frm, to), kinds in TRANSITIONS.items() for kind in kinds),
    key=str,
)
FORBIDDEN = sorted(
    (
        (frm, to, kind)
        for frm, to, kind in itertools.product(S, S, ACTORS)
        if kind not in TRANSITIONS.get((frm, to), frozenset())
    ),
    key=str,
)


def test_table_matches_spec() -> None:
    expected = {
        (S.todo, S.running, "system"),
        (S.running, S.review, "github"),
        (S.needs_decision, S.review, "github"),
        (S.running, S.needs_decision, "system"),
        (S.running, S.needs_decision, "github"),
        (S.review, S.done, "github"),
        (S.review, S.needs_decision, "github"),
        (S.review, S.todo, "human"),
        (S.needs_decision, S.todo, "human"),
        (S.todo, S.cancelled, "human"),
        (S.needs_decision, S.cancelled, "human"),
        (S.review, S.cancelled, "human"),
        (S.running, S.cancelled, "human"),
        (S.todo, S.cancelled, "github"),
    }
    assert set(ALLOWED) == expected


@pytest.mark.parametrize(("frm", "to", "kind"), ALLOWED)
async def test_allowed_transition(
    db_session: AsyncSession, frm: TaskStatus, to: TaskStatus, kind: ActorKind
) -> None:
    task = await make_task(db_session, status=frm)
    feedback = "please add tests" if (frm, to) == (S.review, S.todo) else None
    event = await transition(db_session, task, to, ACTORS[kind], feedback=feedback)

    assert task.status is to
    events = (await db_session.scalars(select(TaskEvent).where(TaskEvent.task_id == task.id))).all()
    assert events == [event]
    assert event.kind is TaskEventKind.status_changed
    assert event.actor == ACTORS[kind].name
    assert event.data["from"] == frm.value
    assert event.data["to"] == to.value


@pytest.mark.parametrize(("frm", "to", "kind"), FORBIDDEN)
async def test_forbidden_transition(
    db_session: AsyncSession, frm: TaskStatus, to: TaskStatus, kind: ActorKind
) -> None:
    task = await make_task(db_session, status=frm)
    with pytest.raises(InvalidTransition) as exc:
        await transition(db_session, task, to, ACTORS[kind], feedback="x")
    assert exc.value.code == "invalid_transition"
    assert task.status is frm
    events = (await db_session.scalars(select(TaskEvent).where(TaskEvent.task_id == task.id))).all()
    assert events == []


async def test_relaunch_from_review_requires_feedback(db_session: AsyncSession) -> None:
    task = await make_task(db_session, status=S.review)
    for empty in (None, "", "   "):
        with pytest.raises(FeedbackRequired):
            await transition(db_session, task, S.todo, ACTORS["human"], feedback=empty)
    assert task.status is S.review


async def test_relaunch_keeps_attempts_and_sets_feedback(db_session: AsyncSession) -> None:
    task = await make_task(db_session, status=S.review, attempts=2, feedback="old")
    event = await transition(db_session, task, S.todo, ACTORS["human"], feedback=" use pytest ")
    assert task.attempts == 2
    assert task.feedback == "use pytest"
    assert event.data["feedback"] == "use pytest"


async def test_relaunch_from_needs_decision_feedback_optional(db_session: AsyncSession) -> None:
    task = await make_task(db_session, status=S.needs_decision, attempts=1, feedback="old")
    await transition(db_session, task, S.todo, ACTORS["human"])
    assert task.status is S.todo
    assert task.feedback is None
    assert task.attempts == 1


@pytest.mark.parametrize(
    ("frm", "to", "kind"),
    [
        (S.running, S.cancelled, "human"),
        (S.review, S.done, "github"),
        (S.review, S.cancelled, "human"),
    ],
)
async def test_done_or_cancelled_marks_runs_for_deletion(
    db_session: AsyncSession, frm: TaskStatus, to: TaskStatus, kind: ActorKind
) -> None:
    task = await make_task(db_session, status=frm)
    old = await make_run(db_session, task, attempt=1, status=RunStatus.failed)
    current = await make_run(
        db_session,
        task,
        attempt=2,
        status=RunStatus.running if frm is S.running else RunStatus.succeeded,
    )
    gone = await make_run(db_session, task, attempt=3, status=RunStatus.deleted)
    await transition(db_session, task, to, ACTORS[kind])
    assert old.delete_requested_at is not None
    assert current.delete_requested_at is not None
    assert gone.delete_requested_at is None


async def test_label_removed_while_running_stops_active_run(db_session: AsyncSession) -> None:
    task = await make_task(db_session, status=S.running)
    run = await make_run(db_session, task)
    await transition(db_session, task, S.needs_decision, ACTORS["github"], reason="label removed")
    assert run.delete_requested_at is not None


async def test_system_failure_keeps_run_unmarked(db_session: AsyncSession) -> None:
    task = await make_task(db_session, status=S.running)
    run = await make_run(db_session, task, status=RunStatus.running)
    await transition(db_session, task, S.needs_decision, ACTORS["system"], reason="failed")
    assert run.delete_requested_at is None


async def _outbox(db_session: AsyncSession, task_id: object) -> list[GithubOutbox]:
    rows = await db_session.scalars(
        select(GithubOutbox).where(GithubOutbox.task_id == task_id).order_by(GithubOutbox.action)
    )
    return list(rows.all())


async def test_outbox_written_for_linked_issue(db_session: AsyncSession) -> None:
    task = await make_task(db_session, status=S.todo, github_issue_number=42, attempts=1)
    await transition(db_session, task, S.running, ACTORS["system"])
    rows = await _outbox(db_session, task.id)
    by_action = {r.action: r for r in rows}
    assert set(by_action) == {OutboxAction.set_label, OutboxAction.comment}
    assert by_action[OutboxAction.set_label].payload == {
        "issue_number": 42,
        "add": "agent:running",
        "remove": None,
    }
    assert "tentative 1" in by_action[OutboxAction.comment].payload["body"]


async def test_outbox_labels_use_dashes(db_session: AsyncSession) -> None:
    task = await make_task(db_session, status=S.running, github_issue_number=7)
    await transition(db_session, task, S.needs_decision, ACTORS["system"], reason="timeout")
    rows = {r.action: r for r in await _outbox(db_session, task.id)}
    assert rows[OutboxAction.set_label].payload["add"] == "agent:needs-decision"
    assert rows[OutboxAction.set_label].payload["remove"] == "agent:running"
    assert "timeout" in rows[OutboxAction.comment].payload["body"]


async def test_no_outbox_without_issue(db_session: AsyncSession) -> None:
    task = await make_task(db_session, status=S.todo)
    await transition(db_session, task, S.running, ACTORS["system"])
    assert await _outbox(db_session, task.id) == []


async def test_no_outbox_when_sync_disabled(db_session: AsyncSession) -> None:
    project = await make_project(db_session, github_sync_enabled=False)
    task = await make_task(db_session, project=project, status=S.todo, github_issue_number=3)
    await transition(db_session, task, S.running, ACTORS["system"])
    assert await _outbox(db_session, task.id) == []


def test_allowed_targets_for_human() -> None:
    assert set(allowed_targets(S.review, "human")) == {S.todo, S.cancelled}
    assert allowed_targets(S.done, "human") == []


async def test_outbox_review_to_done_only_swaps_label(db_session: AsyncSession) -> None:
    task = await make_task(db_session, status=S.review, github_issue_number=5)
    await transition(db_session, task, S.done, ACTORS["github"])
    rows = await _outbox(db_session, task.id)
    assert [r.action for r in rows] == [OutboxAction.set_label]
    assert rows[0].payload == {"issue_number": 5, "add": "agent:done", "remove": "agent:review"}


async def test_outbox_relaunch_removes_label(db_session: AsyncSession) -> None:
    task = await make_task(db_session, status=S.review, github_issue_number=5)
    await transition(db_session, task, S.todo, ACTORS["human"], feedback="again")
    rows = await _outbox(db_session, task.id)
    assert [r.action for r in rows] == [OutboxAction.set_label]
    assert rows[0].payload["add"] is None
    assert rows[0].payload["remove"] == "agent:review"


async def test_outbox_pr_opened_comment(db_session: AsyncSession) -> None:
    task = await make_task(db_session, status=S.running, github_issue_number=9)
    task.pr_number = 12
    task.pr_url = "https://github.com/org/repo/pull/12"
    await transition(db_session, task, S.review, ACTORS["github"])
    rows = {r.action: r for r in await _outbox(db_session, task.id)}
    assert rows[OutboxAction.comment].payload["body"].endswith("/pull/12")


async def test_event_data_cannot_override_core_keys(db_session: AsyncSession) -> None:
    task = await make_task(db_session, status=S.todo)
    event = await transition(
        db_session, task, S.running, ACTORS["system"], data={"to": "done", "run_id": "r1"}
    )
    assert event.data["to"] == "running"
    assert event.data["run_id"] == "r1"
