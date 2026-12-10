"""Shared memory service (MCP server), run as a separate process.

Only exposes /mcp and /healthz; never imports app.api.
"""

from fastapi import FastAPI


def create_memory_app() -> FastAPI:
    app = FastAPI(title="agents-memory", version="0.1.0")

    @app.get("/healthz", tags=["health"])
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_memory_app()
