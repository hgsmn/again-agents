"""Demo data for `make dev` (idempotent): team `equipe-demo`, projects `portail` and `api-stats`."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    CreatorKind,
    MemoryEntry,
    MemoryKind,
    MemoryScope,
    MemorySourceKind,
    MemoryStatus,
    Project,
    ProvisioningStatus,
    Repository,
    Run,
    RunStatus,
    Task,
    TaskStatus,
    Team,
)
from app.domain.naming import sandbox_name
from app.domain.task_creation import create_task
from app.domain.tasks import Actor, transition

DEMO_TEAM = "equipe-demo"
DEMO_USER = "dev-user"


@dataclass(frozen=True)
class DemoTask:
    repo: int
    title: str
    status: TaskStatus
    description: str = ""


PROJECTS: dict[str, tuple[str, list[str], list[DemoTask]]] = {
    "portail": (
        "Portail",
        ["demo-org/portail-front", "demo-org/portail-back"],
        [
            DemoTask(0, "Ajouter le mode sombre", TaskStatus.todo, "Respecter le DSFR."),
            DemoTask(1, "Paginer l'endpoint /search", TaskStatus.todo),
            DemoTask(0, "Corriger le focus du menu", TaskStatus.running),
            DemoTask(1, "Mettre à jour FastAPI", TaskStatus.review),
            DemoTask(1, "Supprimer le code mort de l'export CSV", TaskStatus.needs_decision),
            DemoTask(0, "Traduire la page d'accueil", TaskStatus.done),
        ],
    ),
    "api-stats": (
        "API Stats",
        ["demo-org/api-stats", "demo-org/api-stats-client"],
        [
            DemoTask(0, "Ajouter un cache sur /series", TaskStatus.todo),
            DemoTask(0, "Documenter les codes d'erreur", TaskStatus.running),
            DemoTask(1, "Publier le client 2.0", TaskStatus.review),
            DemoTask(1, "Migrer vers httpx", TaskStatus.cancelled),
        ],
    ),
}

MEMORIES: list[tuple[str | None, MemoryKind, str, str, list[str], MemoryStatus]] = [
    (
        "portail",
        MemoryKind.convention,
        "Tests front avec vitest",
        "Lancer `npm run test` ; les composants DSFR sont mockés dans `src/test/setup.ts`.",
        ["frontend", "tests"],
        MemoryStatus.approved,
    ),
    (
        "portail",
        MemoryKind.pitfall,
        "Le back attend des dates en UTC",
        "Toujours envoyer des dates ISO 8601 avec fuseau, sinon l'API répond 422.",
        ["api", "dates"],
        MemoryStatus.approved,
    ),
    (
        "portail",
        MemoryKind.note,
        "Le build Docker est lent",
        "Proposition d'agent : mettre en cache `node_modules` dans la CI.",
        ["ci"],
        MemoryStatus.proposed,
    ),
    (
        "api-stats",
        MemoryKind.decision,
        "Pagination par curseur",
        "Les nouveaux endpoints paginent par curseur opaque, pas par offset.",
        ["api", "pagination"],
        MemoryStatus.approved,
    ),
    (
        None,
        MemoryKind.convention,
        "Messages de commit en anglais",
        "Format : `<type>: <résumé>` (feat, fix, chore…), en anglais.",
        ["git"],
        MemoryStatus.approved,
    ),
]


async def seed_demo(session: AsyncSession) -> bool:
    """Create the demo data; returns False (and changes nothing) if it already exists."""
    if await session.scalar(select(Team.id).where(Team.slug == DEMO_TEAM)) is not None:
        return False
    team = Team(
        slug=DEMO_TEAM, name="Équipe démo", oidc_group=DEMO_TEAM, openshell_workspace=DEMO_TEAM
    )
    session.add(team)
    await session.flush()

    projects: dict[str, Project] = {}
    # Running task of each project: provenance of the agent-proposed memory entries.
    agent_runs: dict[str, tuple[Task, Run]] = {}
    repo_id = 900
    for slug, (name, repo_names, tasks) in PROJECTS.items():
        project = Project(
            team_id=team.id, slug=slug, name=name, provisioning_status=ProvisioningStatus.ready
        )
        session.add(project)
        await session.flush()
        projects[slug] = project
        repos = []
        for full_name in repo_names:
            repo_id += 1
            repo = Repository(project_id=project.id, full_name=full_name, github_repo_id=repo_id)
            session.add(repo)
            repos.append(repo)
        await session.flush()
        for demo in tasks:
            task = await create_task(
                session,
                project=project,
                repository=repos[demo.repo],
                title=demo.title,
                description=demo.description,
                created_by_sub=DEMO_USER,
                created_by_kind=CreatorKind.human,
                actor=DEMO_USER,
            )
            run = await _drive_to(session, task, demo.status, repos[demo.repo].full_name)
            if run is not None and demo.status is TaskStatus.running:
                agent_runs.setdefault(slug, (task, run))

    now = datetime.now(UTC)
    for project_slug, kind, title, content, tags, status in MEMORIES:
        owner = projects[project_slug] if project_slug else None
        proposed = status is MemoryStatus.proposed
        source = agent_runs[project_slug] if proposed and project_slug else None
        session.add(
            MemoryEntry(
                team_id=team.id,
                project_id=owner.id if owner else None,
                scope=MemoryScope.project if owner else MemoryScope.team,
                kind=kind,
                title=title,
                content=content,
                tags=tags,
                status=status,
                source_kind=MemorySourceKind.agent if source else MemorySourceKind.human,
                source_task_id=source[0].id if source else None,
                source_run_id=source[1].id if source else None,
                created_by=f"agent:{source[0].id}" if source else DEMO_USER,
                approved_by=DEMO_USER if status is MemoryStatus.approved else None,
                approved_at=now if status is MemoryStatus.approved else None,
            )
        )
    await session.flush()
    return True


async def _start_run(session: AsyncSession, task: Task, status: RunStatus) -> Run:
    task.attempts += 1
    started = datetime.now(UTC) - timedelta(minutes=5 * task.number)
    run = Run(
        task_id=task.id,
        attempt=task.attempts,
        runtime="fake",
        sandbox_name=sandbox_name(task.id, task.attempts),
        workspace=DEMO_TEAM,
        status=status,
        started_at=started,
    )
    session.add(run)
    await session.flush()
    await transition(session, task, TaskStatus.running, Actor.system())
    return run


async def _drive_to(session: AsyncSession, task: Task, target: TaskStatus, repo: str) -> Run | None:
    """Reach the target status through allowed transitions only; returns the run, if any."""
    system, github, human = Actor.system(), Actor.github("demo-bot"), Actor.human(DEMO_USER)
    if target is TaskStatus.todo:
        return None
    if target is TaskStatus.cancelled:
        await transition(session, task, TaskStatus.cancelled, human)
        return None
    run = await _start_run(session, task, RunStatus.running)
    if target is TaskStatus.running:
        return run
    if target is TaskStatus.needs_decision:
        run.status = RunStatus.failed
        run.ended_at = datetime.now(UTC)
        run.exit_reason = "tests failed"
        await transition(session, task, TaskStatus.needs_decision, system, reason="tests failed")
        return run
    task.pr_number = 100 + task.number
    task.pr_url = f"https://github.com/{repo}/pull/{task.pr_number}"
    await transition(session, task, TaskStatus.review, github)
    if target is TaskStatus.review:
        return run
    run.status = RunStatus.deleted
    run.ended_at = datetime.now(UTC)
    await transition(session, task, TaskStatus.done, github)
    return run


async def main() -> int:
    """`python -m app.demo_seed`: dev data in DATABASE_URL (make dev, chart option demoSeed)."""
    import sys

    from app.config import get_settings
    from app.db.session import make_engine

    url = get_settings().database_url
    if url is None:
        print("DATABASE_URL is not set (see make db-env)", file=sys.stderr)
        return 1
    engine = make_engine(url.get_secret_value())
    try:
        async with AsyncSession(engine, expire_on_commit=False) as session:
            created = await seed_demo(session)
            await session.commit()
    finally:
        await engine.dispose()
    print("demo data created" if created else "demo data already present", file=sys.stderr)
    return 0


if __name__ == "__main__":
    import asyncio

    raise SystemExit(asyncio.run(main()))
