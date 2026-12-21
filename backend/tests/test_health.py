import httpx

from app.main import create_app


async def test_healthz_returns_200() -> None:
    transport = httpx.ASGITransport(app=create_app())
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


async def test_cors_allows_the_configured_front_origin_only() -> None:
    from app.config import Settings

    settings = Settings(
        env="test", auth_mode="dev", database_url=None, cors_origins="http://localhost:8080"
    )
    transport = httpx.ASGITransport(app=create_app(settings))
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        allowed = await client.options(
            "/api/me",
            headers={
                "Origin": "http://localhost:8080",
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Headers": "x-dev-user,x-dev-groups",
            },
        )
        other = await client.get("/healthz", headers={"Origin": "http://evil.example.org"})
    assert allowed.status_code == 200
    assert allowed.headers["access-control-allow-origin"] == "http://localhost:8080"
    assert "x-dev-user" in allowed.headers["access-control-allow-headers"].lower()
    assert "access-control-allow-origin" not in other.headers
