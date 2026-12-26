from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://cersai:cersai@localhost:5432/cersai"

    @field_validator("database_url")
    @classmethod
    def _psycopg_driver(cls, v: str) -> str:
        # Hosted Postgres (Neon, Render, Supabase) hands out postgres:// or postgresql:// URLs.
        for prefix in ("postgres://", "postgresql://"):
            if v.startswith(prefix):
                return "postgresql+psycopg://" + v[len(prefix):]
        return v

    # Shared secret the dashboard sends as X-API-Key. Empty disables the check (local dev only).
    api_key: str = ""
    cors_origins: str = "http://localhost:3000"

    # Fernet key used to encrypt sensitive search inputs (PAN, DOB, CKYC) at rest.
    # Generate one with: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
    encryption_key: str = ""

    storage_dir: Path = Path("storage")
    # "local": files only on this machine. "db": also copied into PostgreSQL (needed when the bot agent
    # runs on a different machine from the API, e.g. API hosted online and agent on a tester's PC).
    storage_backend: str = "local"
    # Shared secret a bot agent presents to fetch its configuration from the API (agent setup script).
    agent_token: str = ""
    # Name shown in the dashboard for this bot agent (defaults to the computer name).
    agent_name: str = ""
    # Record details to open per search (each takes a few seconds); the rest stay in the result list.
    max_detail_records: int = 50
    # Seconds to wait for the user to pick which asset's report to download before using the first one.
    report_choice_seconds: int = 180

    # Worker
    portal_base_url: str = "https://www.cersai.org.in/CERSAI"
    # The portal answers 403 to headless browsers, and the user needs the window to pay,
    # so the worker runs a visible browser.
    headless: bool = False
    # "" = Playwright's bundled Chromium; "msedge" / "chrome" = the installed browser
    # (useful on Windows when Smart App Control blocks the downloaded Chromium).
    browser_channel: str = ""
    slow_mo_ms: int = 150
    worker_poll_seconds: float = 2.0
    nav_timeout_ms: int = 45_000
    captcha_wait_seconds: int = 300
    user_action_wait_seconds: int = 900
    captcha_max_attempts: int = 3
    job_max_attempts: int = 2


@lru_cache
def get_settings() -> Settings:
    return Settings()
