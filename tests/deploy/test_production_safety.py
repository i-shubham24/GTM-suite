"""Production start-up guard and first-boot kill switch."""

from __future__ import annotations

import pytest
from sqlalchemy.orm import Session

from core.config import Settings, assert_production_safe, production_problems
from core.workflow.accuracy import ensure_first_boot_stop, is_sending_stopped, set_stop_all_sending

SAFE = dict(
    environment="production",
    auth_enabled=True,
    dashboard_admin_password="a-long-team-password-2027",
    session_secret="x" * 48,
    database_url="postgresql+psycopg://gtm:Str0ng-Pg-Pass@gtm-db:5432/gtm_suite",
    app_domain="gtm.assignx.in",
)


def _settings(**over) -> Settings:
    return Settings(_env_file=None, **{**SAFE, **over})


def test_development_is_never_blocked() -> None:
    assert production_problems(Settings(_env_file=None, environment="development")) == []


def test_safe_production_settings_pass() -> None:
    assert production_problems(_settings()) == []
    assert_production_safe(_settings())


@pytest.mark.parametrize(
    "override,needle",
    [
        ({"auth_enabled": False}, "AUTH_ENABLED"),
        ({"dashboard_admin_password": "change-me-strong-password"}, "DASHBOARD_ADMIN_PASSWORD"),
        ({"dashboard_admin_password": "short"}, "DASHBOARD_ADMIN_PASSWORD"),
        ({"session_secret": "dev-insecure-session-secret-change-in-prod"}, "SESSION_SECRET"),
        ({"session_secret": "too-short"}, "SESSION_SECRET"),
        ({"database_url": "sqlite:///data/gtm.db"}, "SQLite"),
        ({"database_url": "postgresql+psycopg://gtm:gtm_change_me@gtm-db:5432/gtm_suite"}, "placeholder Postgres password"),
        ({"app_domain": "gtm.yourdomain.com"}, "APP_DOMAIN"),
        ({"app_domain": "gtm.example.com"}, "APP_DOMAIN"),
        ({"session_secret": "change-me-random-64-char-session-secret"}, "SESSION_SECRET"),
        ({"dashboard_admin_password": "REPLACE_WITH_STRONG_PASSWORD"}, "DASHBOARD_ADMIN_PASSWORD"),
    ],
)
def test_each_unsafe_setting_blocks_start(override: dict, needle: str) -> None:
    problems = production_problems(_settings(**override))
    assert any(needle in p for p in problems), problems
    with pytest.raises(RuntimeError, match="Refusing to start"):
        assert_production_safe(_settings(**override))


def test_first_boot_stops_sending_once_then_respects_people(isolated_db: Session) -> None:
    assert not is_sending_stopped(isolated_db)
    assert ensure_first_boot_stop(isolated_db) is True
    assert is_sending_stopped(isolated_db)
    # a person turns sending back on; later boots must not switch it off again
    set_stop_all_sending(isolated_db, active=False, reason="keys verified", set_by="founder")
    assert ensure_first_boot_stop(isolated_db) is False
    assert not is_sending_stopped(isolated_db)


def test_outbound_reply_webhook_needs_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    from fastapi import HTTPException

    from core.config import get_settings
    from dashboard.api.routes.webhooks import _check_outbound_secret

    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("OUTBOUND_WEBHOOK_SECRET", "")
    get_settings.cache_clear()
    _check_outbound_secret(None)  # local dev without a secret: allowed

    monkeypatch.setenv("ENVIRONMENT", "production")
    get_settings.cache_clear()
    with pytest.raises(HTTPException) as e:
        _check_outbound_secret(None)
    assert e.value.status_code == 503  # production without a secret: refused

    monkeypatch.setenv("OUTBOUND_WEBHOOK_SECRET", "s3cret-value-for-instantly")
    get_settings.cache_clear()
    with pytest.raises(HTTPException) as e:
        _check_outbound_secret("wrong")
    assert e.value.status_code == 401
    _check_outbound_secret("s3cret-value-for-instantly")
    get_settings.cache_clear()
