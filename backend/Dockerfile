# syntax=docker/dockerfile:1
# Backend image: orchestrator (default command) and shared memory service (same image, other
# command, SPEC §10.6). Built by CI only (no Docker on Onyxia), from the repository root:
#   docker build -f backend/Dockerfile .
# The build context must contain backend/ and policies/ (sandbox policy templates).
# No secret is baked in: settings come from the environment (ConfigMap and Secret of the chart).
ARG PYTHON_VERSION=3.12
ARG UV_VERSION=0.11

FROM ghcr.io/astral-sh/uv:${UV_VERSION} AS uv

# --- build: resolve the locked dependencies into /opt/venv ---------------------------------------
FROM python:${PYTHON_VERSION}-slim-bookworm AS build
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/opt/venv
WORKDIR /app/backend
COPY backend/pyproject.toml backend/uv.lock ./
# Runtime dependencies only, plus the OpenShell SDK (RUNTIME=openshell, PROVISIONING=real).
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --extra openshell

# --- runtime ---------------------------------------------------------------------------------------
FROM python:${PYTHON_VERSION}-slim-bookworm
ARG APP_UID=10001
RUN useradd --system --no-create-home --uid "${APP_UID}" --shell /usr/sbin/nologin app
COPY --from=build /opt/venv /opt/venv
# Code is owned by root and read-only for the app user.
COPY backend/alembic.ini /app/backend/alembic.ini
COPY backend/app /app/backend/app
COPY policies /app/policies
RUN /opt/venv/bin/python -m compileall -q /app/backend/app
# HOME in /tmp: the user has no home directory; the chart mounts an emptyDir on /tmp so the root
# filesystem can stay read-only.
ENV PATH=/opt/venv/bin:$PATH \
    HOME=/tmp \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
WORKDIR /app/backend
USER ${APP_UID}
# 8000: orchestrator (default command); 8001: memory service.
EXPOSE 8000 8001
# Memory service: uvicorn app.memory_main:app --host 0.0.0.0 --port 8001
# --proxy-headers only trusts FORWARDED_ALLOW_IPS (set by the chart to the ingress addresses).
# Migrations (chart initContainer): alembic upgrade head
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--no-server-header"]
