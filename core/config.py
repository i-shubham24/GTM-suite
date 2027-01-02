"""Application configuration loader combining environment variables and YAML configs."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """Typed application settings loaded from `.env` and environment variables."""

    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        env_ignore_empty=True,  # a blank KEY= copied from .env.example falls back to the default
    )

    environment: str = "development"
    database_url: str = f"sqlite:///{(BASE_DIR / 'data' / 'gtm.db').as_posix()}"

    # LLM routing
    llm_mode: str = "auto"  # auto | live | mock
    gemini_api_key: str = ""
    anthropic_api_key: str = ""
    gemini_triage_model: str = ""
    claude_craft_model: str = ""

    # Subdomain / Dashboard security
    app_domain: str = "localhost"
    conversion_hub_url: str = "https://yourdomain.com"
    allowed_hosts: str = "localhost,127.0.0.1,testserver"
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000,http://localhost:8000"
    auth_enabled: bool = False
    dashboard_admin_password: str = "change-me-strong-password"
    session_secret: str = "dev-insecure-session-secret-change-in-prod"
    # On the very first production boot, start with "Stop all sending" ON; a person turns it off
    # in Settings once each connected service passes its live check.
    start_with_sending_stopped: bool = False
    # Shared secret the sending tool (Instantly / n8n) puts in the X-Webhook-Secret header when it
    # forwards outbound email replies to /api/webhooks/outbound-reply. Required in production.
    outbound_webhook_secret: str = ""

    # Background Worker Scheduler
    worker_enabled: bool = False
    pillar3_poll_interval_minutes: int = Field(default=15, ge=1)

    # Pillar 3 live connectors (optional)
    reddit_client_id: str = ""
    reddit_client_secret: str = ""
    reddit_username: str = ""
    reddit_password: str = ""
    reddit_user_agent: str = "HumbleSolutionsGTM/0.1"
    discord_bot_token: str = ""

    # Pillar 3 safety defaults (1-10 buyer intent scale; >= 7 qualifies)
    pillar3_daily_auto_post_limit: int = Field(default=5, ge=0)
    pillar3_cooldown_minutes: int = Field(default=30, ge=0)
    pillar3_min_intent_score: int = Field(default=7, ge=1, le=10)

    # Shared Backbone: Cal.com, CRM & Notifications
    calcom_webhook_secret: str = ""
    twenty_crm_url: str = ""
    twenty_crm_api_key: str = ""
    hubspot_access_token: str = ""
    n8n_webhook_url: str = ""
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""
    slack_webhook_url: str = ""

    # Pillar 2 & Pillar 4 Delivery Connectors (optional)
    postiz_api_url: str = ""
    postiz_api_key: str = ""
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from_email: str = ""
    # Pillars the team works in now; the app menu, assistant and Claude connector show only these.
    visible_pillars: str = "jobs,content,communities,outbound"
    # Claude / Antigravity connector tokens, one per person: "shubham:<token>,riya:<token>" (24+ chars each).
    mcp_tokens: str = ""
    # Real outbound email over SMTP only when this is true (credentials alone are not enough).
    smtp_send_enabled: bool = False
    # Which brand this mailbox belongs to (e.g. assignxperts). The other brand never sends from it.
    smtp_client_id: str = ""
    # IMAP reply polling reuses SMTP_USER / SMTP_PASSWORD (Gmail App Password). Host defaults
    # from SMTP_HOST (smtp.gmail.com -> imap.gmail.com).
    imap_host: str = ""
    imap_port: int = 993
    imap_folder: str = "INBOX"
    outbound_webhook_url: str = ""

    @property
    def config_dir(self) -> Path:
        return BASE_DIR / "config"

    @property
    def data_dir(self) -> Path:
        path = BASE_DIR / "data"
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def dashboard_dist_dir(self) -> Path:
        return BASE_DIR / "dashboard" / "web" / "dist"

    @property
    def allowed_hosts_list(self) -> list[str]:
        hosts = [h.strip() for h in self.allowed_hosts.split(",") if h.strip()]
        if self.app_domain and self.app_domain not in hosts:
            hosts.append(self.app_domain)
        return hosts or ["*"]

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def has_reddit_publish_creds(self) -> bool:
        return bool(
            self.reddit_client_id
            and self.reddit_client_secret
            and self.reddit_username
            and self.reddit_password
        )

    @property
    def has_discord_creds(self) -> bool:
        return bool(self.discord_bot_token)


DEFAULT_ADMIN_PASSWORD = "change-me-strong-password"
DEFAULT_SESSION_SECRET = "dev-insecure-session-secret-change-in-prod"
PLACEHOLDER_DB_PASSWORDS = ("gtm_change_me", "change_me", "changeme", "password")
PLACEHOLDER_MARKERS = ("change-me", "change_me", "changeme", "replace", "example", "your-")


def _looks_placeholder(value: str) -> bool:
    v = (value or "").lower()
    return any(m in v for m in PLACEHOLDER_MARKERS)


def production_problems(settings: Settings) -> list[str]:
    """Settings that are unsafe on a public server. Empty list = safe, or not in production."""
    if settings.environment.strip().lower() != "production":
        return []
    problems: list[str] = []
    if not settings.auth_enabled:
        problems.append("AUTH_ENABLED must be true (otherwise anyone with the link can open the app).")
    pw = settings.dashboard_admin_password or ""
    if pw == DEFAULT_ADMIN_PASSWORD or len(pw) < 12 or _looks_placeholder(pw):
        problems.append("DASHBOARD_ADMIN_PASSWORD must be changed from the default and be at least 12 characters.")
    secret = settings.session_secret or ""
    if secret == DEFAULT_SESSION_SECRET or len(secret) < 32 or _looks_placeholder(secret):
        problems.append("SESSION_SECRET must be changed from the default and be at least 32 characters "
                        "(python -c \"import secrets; print(secrets.token_urlsafe(48))\").")
    url = settings.database_url or ""
    if url.startswith("sqlite"):
        problems.append("DATABASE_URL points at SQLite; production uses the Postgres service (postgresql+psycopg://...).")
    elif any(f":{p}@" in url for p in PLACEHOLDER_DB_PASSWORDS):
        problems.append("DATABASE_URL still uses a placeholder Postgres password; set POSTGRES_PASSWORD and DATABASE_URL.")
    if settings.app_domain in ("", "localhost") or "yourdomain" in settings.app_domain or settings.app_domain.endswith("example.com"):
        problems.append("APP_DOMAIN must be your real domain (e.g. gtm.example.com).")
    return problems


def assert_production_safe(settings: Settings | None = None) -> None:
    """Refuse to start a production server with unsafe settings."""
    problems = production_problems(settings or get_settings())
    if problems:
        raise RuntimeError("Refusing to start in production with unsafe settings:\n- " + "\n- ".join(problems))


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()


def load_yaml_file(path: Path) -> dict[str, Any]:
    """Load a YAML mapping safely, returning an empty dict if missing."""
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    return data if isinstance(data, dict) else {}


def load_routing_config(config_dir: Path | None = None) -> dict[str, Any]:
    """Load collaborative LLM routing configuration from `config/routing.yaml`."""
    base = config_dir or get_settings().config_dir
    return load_yaml_file(base / "routing.yaml")


def load_pillar3_config(config_dir: Path | None = None) -> dict[str, Any]:
    """Load Pillar 3 default sources and safety configuration."""
    base = config_dir or get_settings().config_dir
    return load_yaml_file(base / "pillar3_sources.yaml")
