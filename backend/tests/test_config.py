import json
import logging

import pytest
from pydantic import ValidationError

from app.config import Settings
from app.logs import JsonFormatter, log_context


@pytest.fixture
def clean_env(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    for field in Settings.model_fields:
        monkeypatch.delenv(field.upper(), raising=False)
    return monkeypatch


def test_defaults(clean_env: pytest.MonkeyPatch) -> None:
    s = Settings()
    assert s.env == "dev"
    assert s.auth_mode == "oidc"
    assert s.runtime == "fake"
    assert s.provisioning == "fake"
    assert s.github_mode == "fake"
    assert s.oidc_groups_claim == "groups"
    assert s.oidc_roles_claim == "realm_access.roles"
    assert s.platform_admin_role == "agents-platform-admin"
    assert (s.fake_run_seconds, s.fake_outcome, s.fake_simulate_pr, s.fake_merge_seconds) == (
        20,
        "succeeded",
        True,
        30,
    )
    assert s.memory_public_url == "http://localhost:8001/mcp"
    assert s.memory_host == "agents-memory.agents-platform.svc"
    assert s.memory_prompt_entries == 5
    assert s.memory_rate_limit_per_run == 20
    assert s.github_api_url == "https://api.github.com"
    assert s.github_trigger_label == "agent"
    assert s.scheduler_enabled is True
    assert s.scheduler_interval_seconds == 5
    assert s.cors_origins == ["http://localhost:5173"]
    assert s.mcporal_url == "" and not s.mcporal_enabled
    assert s.project_llm_budget == 100


def test_env_overrides(clean_env: pytest.MonkeyPatch) -> None:
    clean_env.setenv("RUNTIME", "openshell")
    clean_env.setenv("CORS_ORIGINS", "http://a.example, http://b.example")
    clean_env.setenv("MCPORAL_URL", "http://mcporal.example")
    clean_env.setenv("FAKE_RUN_SECONDS", "1.5")
    s = Settings()
    assert s.runtime == "openshell"
    assert s.cors_origins == ["http://a.example", "http://b.example"]
    assert s.mcporal_enabled
    assert s.fake_run_seconds == 1.5


def test_secrets_are_masked(clean_env: pytest.MonkeyPatch) -> None:
    clean_env.setenv("GITHUB_WEBHOOK_SECRET", "super-secret-value")
    clean_env.setenv("DATABASE_URL", "postgresql+asyncpg://u:hunter2@h/db")
    clean_env.setenv("TEST_DATABASE_URL", "postgresql+asyncpg://u:hunter3@h/db")
    clean_env.setenv("LITELLM_MASTER_KEY", "sk-master-secret")
    s = Settings()
    for leak in ("super-secret-value", "hunter2", "hunter3", "sk-master-secret"):
        assert leak not in repr(s)
        assert leak not in str(s.model_dump())
    assert s.github_webhook_secret is not None
    assert s.github_webhook_secret.get_secret_value() == "super-secret-value"
    assert s.database_url is not None
    assert s.database_url.get_secret_value() == "postgresql+asyncpg://u:hunter2@h/db"


def test_prod_refuses_dev_auth(clean_env: pytest.MonkeyPatch) -> None:
    clean_env.setenv("ENV", "prod")
    clean_env.setenv("AUTH_MODE", "dev")
    with pytest.raises(ValidationError, match="AUTH_MODE=dev is forbidden"):
        Settings()


def test_app_refuses_to_start_in_prod_with_dev_auth(clean_env: pytest.MonkeyPatch) -> None:
    from app.config import get_settings
    from app.main import create_app

    clean_env.setenv("ENV", "prod")
    clean_env.setenv("AUTH_MODE", "dev")
    get_settings.cache_clear()
    try:
        with pytest.raises(ValidationError):
            create_app()
    finally:
        get_settings.cache_clear()


def test_prod_with_oidc_is_accepted(clean_env: pytest.MonkeyPatch) -> None:
    clean_env.setenv("ENV", "prod")
    clean_env.setenv("AUTH_MODE", "oidc")
    assert Settings().env == "prod"


def test_dev_auth_allowed_outside_prod(clean_env: pytest.MonkeyPatch) -> None:
    clean_env.setenv("ENV", "dev")
    clean_env.setenv("AUTH_MODE", "dev")
    assert Settings().auth_mode == "dev"


def test_invalid_enum_rejected(clean_env: pytest.MonkeyPatch) -> None:
    clean_env.setenv("RUNTIME", "docker")
    with pytest.raises(ValidationError):
        Settings()


def test_json_log_with_context() -> None:
    record = logging.LogRecord("app.test", logging.INFO, __file__, 1, "hello %s", ("x",), None)
    record.extra_field = 42
    with log_context(task_id="t-1", project_id="p-1"):
        line = JsonFormatter().format(record)
    data = json.loads(line)
    assert data["message"] == "hello x"
    assert data["level"] == "INFO"
    assert data["task_id"] == "t-1"
    assert data["project_id"] == "p-1"
    assert data["extra_field"] == 42
    assert data["ts"].endswith("+00:00")


def test_log_context_is_reset() -> None:
    record = logging.LogRecord("app.test", logging.INFO, __file__, 1, "m", (), None)
    with log_context(task_id="t-1"):
        pass
    assert "task_id" not in json.loads(JsonFormatter().format(record))


@pytest.mark.parametrize(
    "uri",
    [
        "postgresql://agents:pw@agents-pg-cluster-rw:5432/agents",
        "postgres://agents:pw@agents-pg-cluster-rw:5432/agents",
        "postgresql+asyncpg://agents:pw@agents-pg-cluster-rw:5432/agents",
    ],
)
def test_database_url_from_the_cnpg_secret_uses_asyncpg(uri: str) -> None:
    settings = Settings(env="test", database_url=uri, test_database_url=uri)
    expected = "postgresql+asyncpg://agents:pw@agents-pg-cluster-rw:5432/agents"
    assert settings.database_url is not None and settings.test_database_url is not None
    assert settings.database_url.get_secret_value() == expected
    assert settings.test_database_url.get_secret_value() == expected
    assert "pw" not in repr(settings)
