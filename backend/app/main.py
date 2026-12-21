"""Orchestrator FastAPI application (API + background loops)."""

import asyncio
import hashlib
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.api.errors import install_error_handlers
from app.api.router import api_router
from app.auth.jwks import JwksCache
from app.config import Settings, get_settings
from app.db.migrate import is_up_to_date
from app.db.session import make_engine, make_sessionmaker
from app.github.factory import build_github_client
from app.github.ports import GitHubClient
from app.github.webhooks import WebhookProcessor, fake_pr_payload
from app.github.worker import OUTBOX_INTERVAL_SECONDS, OutboxWorker, run_outbox_loop
from app.logs import configure_logging
from app.provisioning.factory import build_provisioner
from app.provisioning.ports import FakeProvisioner, ProjectProvisioner
from app.provisioning.service import BackgroundProvisioner
from app.runtime.factory import build_runtime
from app.runtime.fake import FakePrEvent, FakeRuntime
from app.runtime.ports import SandboxRuntime
from app.scheduler.loop import adopt_active_runs, run_scheduler_loop
from app.scheduler.service import Scheduler

logger = logging.getLogger(__name__)

SHUTDOWN_TIMEOUT_SECONDS = 10


def create_app(
    settings: Settings | None = None,
    engine: AsyncEngine | None = None,
    *,
    provisioner: ProjectProvisioner | None = None,
    runtime: SandboxRuntime | None = None,
    github: GitHubClient | None = None,
) -> FastAPI:
    # Settings() raises if the configuration is unsafe (e.g. ENV=prod with AUTH_MODE=dev),
    # so the process refuses to start.
    settings = settings or get_settings()
    configure_logging(settings.log_level)

    owns_engine = engine is None
    if engine is None and settings.database_url is not None:
        engine = make_engine(settings.database_url.get_secret_value())

    app = FastAPI(
        title="agents-platform",
        version="0.1.0",
        openapi_url="/api/openapi.json",
        docs_url="/api/docs",
        redoc_url=None,
    )
    install_error_handlers(app)
    if settings.cors_origins:
        # Front served from another origin (dev port-forwards, SPEC §9). No cookies: the API
        # authenticates with a bearer token, or the X-Dev-* headers in dev mode.
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_methods=["*"],
            allow_headers=["*"],
        )
    app.include_router(api_router)
    app.state.settings = settings
    app.state.engine = engine
    app.state.sessionmaker = make_sessionmaker(engine) if engine is not None else None
    # PROVISIONING=fake marks projects ready immediately; the real provisioner needs the GitHub
    # client and is built in the lifespan.
    if provisioner is None and settings.provisioning == "fake":
        provisioner = FakeProvisioner()
    app.state.provisioner = provisioner
    app.state.jwks = (
        JwksCache(settings.oidc_issuer)
        if settings.auth_mode == "oidc" and settings.oidc_issuer
        else None
    )

    app.state.runtime = runtime
    # Built in the lifespan when not injected (GITHUB_MODE=app needs its settings to be valid).
    app.state.github = github

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        stop = asyncio.Event()
        loop_task: asyncio.Task[None] | None = None
        outbox_task: asyncio.Task[None] | None = None
        owned_runtime: SandboxRuntime | None = None
        owned_github: GitHubClient | None = None
        if application.state.github is None:
            owned_github = application.state.github = build_github_client(settings)
        if application.state.provisioner is None:
            application.state.provisioner = build_provisioner(
                settings, application.state.sessionmaker, application.state.github
            )
        if isinstance(application.state.provisioner, BackgroundProvisioner):
            try:
                await application.state.provisioner.resume_pending()
            except Exception:
                logger.warning("could not resume pending provisioning", exc_info=True)
        sessionmaker = application.state.sessionmaker
        if settings.scheduler_enabled and engine is not None and sessionmaker is not None:
            if application.state.runtime is None:
                owned_runtime = application.state.runtime = build_runtime(
                    settings, pr_hook=_fake_pr_hook(application, sessionmaker)
                )
            sandbox_runtime = application.state.runtime
            if isinstance(sandbox_runtime, FakeRuntime):
                try:
                    adopted = await adopt_active_runs(sessionmaker, sandbox_runtime)
                    logger.info("fake runtime adopted active runs", extra={"count": adopted})
                except Exception:
                    logger.warning("could not adopt active runs", exc_info=True)
            scheduler = Scheduler(sessionmaker, sandbox_runtime, settings)
            loop_task = asyncio.create_task(
                run_scheduler_loop(engine, scheduler, settings.scheduler_interval_seconds, stop)
            )
            # Rows are locked with SKIP LOCKED: the outbox worker runs in every replica.
            worker = OutboxWorker(sessionmaker, application.state.github)
            outbox_task = asyncio.create_task(
                run_outbox_loop(worker, OUTBOX_INTERVAL_SECONDS, stop)
            )
        try:
            yield
        finally:
            stop.set()
            for name, task in (("scheduler", loop_task), ("github outbox", outbox_task)):
                if task is None:
                    continue
                try:
                    await asyncio.wait_for(task, SHUTDOWN_TIMEOUT_SECONDS)
                except TimeoutError:  # a call is stuck: wait_for cancelled the loop
                    logger.warning("background loop cancelled at shutdown", extra={"loop": name})
            if isinstance(application.state.provisioner, BackgroundProvisioner):
                await application.state.provisioner.aclose()
            if owned_github is not None:
                await owned_github.aclose()
            if isinstance(owned_runtime, FakeRuntime):
                await owned_runtime.aclose()
            elif owned_runtime is not None and hasattr(owned_runtime, "close"):
                owned_runtime.close()  # OpenShellRuntime: closes the gRPC channel
            if application.state.jwks is not None:
                await application.state.jwks.aclose()
            if owns_engine and engine is not None:
                await engine.dispose()

    app.router.lifespan_context = lifespan

    @app.get("/healthz", tags=["health"])
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/readyz", tags=["health"])
    async def readyz() -> JSONResponse:
        if engine is None:
            return JSONResponse({"status": "no_database"}, status_code=503)
        try:
            up_to_date = await is_up_to_date(engine)
        except Exception:
            logger.warning("readiness check failed", exc_info=True)
            return JSONResponse({"status": "database_unreachable"}, status_code=503)
        if not up_to_date:
            return JSONResponse({"status": "migrations_pending"}, status_code=503)
        return JSONResponse({"status": "ready"})

    return app


def _fake_pr_hook(
    application: FastAPI, sessionmaker: async_sessionmaker[AsyncSession]
) -> Callable[[FakePrEvent], Awaitable[None]]:
    """Feed the fake runtime's simulated PRs through the webhook processing (dev demo)."""

    async def hook(event: FakePrEvent) -> None:
        settings: Settings = application.state.settings
        name, payload = fake_pr_payload(
            action=event.action,
            pr_number=event.pr_number,
            repo_full_name=event.spec.env["REPO_FULL_NAME"],
            branch=event.spec.env["BRANCH_NAME"],
        )
        processor = WebhookProcessor(application.state.github, settings.github_trigger_label)
        key = f"{event.spec.name}/{event.pr_number}/{event.action}"
        async with sessionmaker() as session, session.begin():
            await processor.process(
                session,
                delivery_id="fake-" + hashlib.sha256(key.encode()).hexdigest()[:48],
                event=name,
                payload=payload,
            )

    return hook


app = create_app()
