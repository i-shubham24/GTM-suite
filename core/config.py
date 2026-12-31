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
