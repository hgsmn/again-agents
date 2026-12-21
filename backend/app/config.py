"""Backend settings, read from environment variables (SPEC §9)."""

from __future__ import annotations

from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=None, extra="ignore", case_sensitive=False)

    env: Literal["dev", "test", "prod"] = "dev"
    # URLs carry the database password: SecretStr keeps them out of repr() and logs.
    database_url: SecretStr | None = None
    test_database_url: SecretStr | None = None

    # Authentication
    auth_mode: Literal["oidc", "dev"] = "oidc"
    oidc_issuer: str | None = None
    oidc_audience: str | None = None
    oidc_groups_claim: str = "groups"
    oidc_roles_claim: str = "realm_access.roles"
    platform_admin_role: str = "agents-platform-admin"

    # Sandbox runtime
    runtime: Literal["fake", "openshell"] = "fake"
    fake_run_seconds: float = 20
    fake_outcome: Literal["succeeded", "failed", "random"] = "succeeded"
    fake_simulate_pr: bool = True
    fake_merge_seconds: float = 30
    openshell_gateway: str | None = None
    openshell_oidc_issuer: str | None = None
    openshell_client_id: str | None = None
    openshell_client_secret: SecretStr | None = None
    # Not in SPEC §9, added by T29 (DECISIONS): token audience, private CA, call deadlines,
    # GitHub App client ID (JWT issuer of the installation provider) and provider profile ids.
    openshell_oidc_audience: str | None = None
    openshell_ca_file: str | None = None
    openshell_timeout_seconds: float = Field(default=30, gt=0)
    openshell_delete_timeout_seconds: float = Field(default=120, gt=0)
    openshell_profile_llm: str = "agents-llm"
    openshell_profile_memory: str = "agents-memory"
    openshell_profile_mcp: str = "agents-mcp"
    openshell_profile_github: str = "agents-github-app"
    github_app_client_id: str | None = None

    # Image of agent profiles still on the image of the seed migration (`agents-platform/agent:dev`,
    # T32): the CI image, e.g. ghcr.io/<owner>/agents-platform-agent:latest. Empty = no override.
    agent_image: str = ""

    # Provisioning
    provisioning: Literal["fake", "real"] = "fake"
    litellm_admin_url: str | None = None
    litellm_master_key: SecretStr | None = None
    litellm_public_host: str | None = None
    project_llm_budget: float = 100

    # MCPoral (optional: empty = not wired)
    mcporal_url: str = ""
    mcporal_host: str = ""

    # Shared memory
    memory_public_url: str = "http://localhost:8001/mcp"
    memory_host: str = "agents-memory.agents-platform.svc"
    memory_prompt_entries: int = Field(default=5, ge=0)
    memory_rate_limit_per_run: int = Field(default=20, ge=0)

    # GitHub
    github_mode: Literal["fake", "app"] = "fake"
    github_api_url: str = "https://api.github.com"
    github_app_id: str | None = None
    github_app_private_key: SecretStr | None = None
    github_webhook_secret: SecretStr | None = None
    github_trigger_label: str = "agent"

    # Scheduler
    scheduler_enabled: bool = True
    scheduler_interval_seconds: float = Field(default=5, gt=0)

    # HTTP
    cors_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:5173"]
    )

    # Logs
    log_level: str = "INFO"

    @model_validator(mode="before")
    @classmethod
    def _split_cors(cls, data: object) -> object:
        if isinstance(data, dict):
            for key in list(data):
                if key.lower() == "cors_origins" and isinstance(data[key], str):
                    data[key] = [o.strip() for o in data[key].split(",") if o.strip()]
        return data

    @field_validator("database_url", "test_database_url", mode="before")
    @classmethod
    def _asyncpg_driver(cls, value: object) -> object:
        """Accept the `uri` of the CNPG Secret as is (`postgresql://...`, T32)."""
        raw = value.get_secret_value() if isinstance(value, SecretStr) else value
        if isinstance(raw, str):
            for prefix in ("postgresql://", "postgres://"):
                if raw.startswith(prefix):
                    return "postgresql+asyncpg://" + raw[len(prefix) :]
        return value

    @model_validator(mode="after")
    def _check_safety(self) -> Settings:
        if self.env == "prod" and self.auth_mode == "dev":
            raise ValueError("AUTH_MODE=dev is forbidden when ENV=prod")
        return self

    @property
    def mcporal_enabled(self) -> bool:
        return bool(self.mcporal_url)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
