from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(REPO_ROOT / "backend" / ".env"), extra="ignore")

    environment: Literal["development", "test", "production"] = "development"
    log_level: str = "INFO"

    database_url: str = "postgresql+psycopg://postgres:postgres@localhost:5432/resolveiq"

    # --- auth ---
    auth_mode: Literal["supabase", "dev"] = "dev"
    supabase_url: str = ""                 # https://<ref>.supabase.co  (JWKS lives under it)
    supabase_jwt_secret: str = ""          # legacy HS256 secret; if empty, JWKS is used
    supabase_jwt_audience: str = "authenticated"
    dev_jwt_secret: str = "dev-only-secret-change-me-0123456789abcdef"

    cors_origins: list[str] = ["http://localhost:5173"]

    # --- LLM ---
    anthropic_api_key: str = ""
    # Routine work (agent steps, PRD drafting) runs on anthropic_model. An issue becomes "hard" once a fix
    # has failed its tests or the issue was reopened; its agent runs then use anthropic_model_hard (D31).
    anthropic_model: str = "claude-sonnet-5-5"
    anthropic_model_hard: str = "claude-opus-5-5"
    anthropic_effort: Literal["low", "medium", "high", "xhigh", "max"] = "medium"
    anthropic_timeout_s: float = 180.0
    anthropic_max_retries: int = 2
    anthropic_refusal_fallback: bool = True

    # --- agent budgets ---
    agent_max_model_steps: int = 10
    agent_max_tool_calls: int = 14
    agent_max_patch_attempts: int = 2
    agent_recent_messages: int = 12
    org_daily_llm_budget_usd: float = 5.0

    # --- sandbox ---
    sandbox_mode: Literal["local", "remote", "disabled"] = "local"
    sandbox_runner_url: str = ""
    sandbox_runner_token: str = ""
    sandbox_allow_no_netns: bool = False
    sandbox_test_timeout_s: int = 60

    # --- github ---
    github_token: str = Field(default="", validation_alias="RESOLVEIQ_GITHUB_TOKEN")
    github_repo: str = ""                  # owner/name
    github_base_branch: str = "main"
    github_sandbox_path: str = "sandbox/collectionops"

    # --- worker ---
    worker_enabled: bool = True
    worker_poll_interval_s: float = 1.0
    job_lease_s: int = 300
    cron_secret: str = ""

    rate_limit_per_minute: int = 60

    @model_validator(mode="after")
    def _refuse_unsafe_production(self) -> "Settings":
        if self.environment == "production":
            if self.auth_mode == "dev":
                raise ValueError("AUTH_MODE=dev is not allowed in production")
            if self.sandbox_mode == "local":
                raise ValueError("SANDBOX_MODE=local is not allowed in production; use remote or disabled")
            if self.auth_mode == "supabase" and not (self.supabase_url or self.supabase_jwt_secret):
                raise ValueError("SUPABASE_URL or SUPABASE_JWT_SECRET is required for supabase auth")
            if any(o == "*" for o in self.cors_origins):
                raise ValueError("Wildcard CORS origin is not allowed in production")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
