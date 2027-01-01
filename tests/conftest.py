"""Pytest fixtures providing isolated temp databases and clean settings."""

from __future__ import annotations

import os
from collections.abc import Generator
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from core.config import get_settings
from core.db.connection import init_db


@pytest.fixture(autouse=True)
def _never_read_local_env(monkeypatch: pytest.MonkeyPatch) -> Generator[None, None, None]:
    """Tests never read the developer's .env, so real API keys there are never used or billed.

    A test that needs a key or live mode sets it itself with monkeypatch.setenv.
    """
    from core.config import Settings

    monkeypatch.setitem(Settings.model_config, "env_file", None)
    monkeypatch.setenv("LLM_MODE", "mock")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


# Set TEST_DATABASE_URL (e.g. postgresql+psycopg://gtm:gtm@localhost:5432/gtm_test) to run every
# isolated_db test on Postgres, as CI does. Each test starts from an empty public schema.
TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL", "").strip()


def _fresh_engine(tmp_path: Path):
    if TEST_DATABASE_URL:
        eng = create_engine(TEST_DATABASE_URL, future=True)
        with eng.begin() as conn:
            conn.execute(text("DROP SCHEMA IF EXISTS public CASCADE"))
            conn.execute(text("CREATE SCHEMA public"))
        return TEST_DATABASE_URL, eng
    db_url = f"sqlite:///{(tmp_path / 'test_gtm.db').as_posix()}"
    return db_url, create_engine(db_url, connect_args={"check_same_thread": False}, future=True)


@pytest.fixture()
def isolated_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[Session, None, None]:
    db_url, eng = _fresh_engine(tmp_path)
    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("LLM_MODE", "mock")
    monkeypatch.setenv("AUTH_ENABLED", "false")
    get_settings.cache_clear()

    init_db(target_engine=eng, seed_defaults=True)
    factory = sessionmaker(bind=eng, autoflush=False, autocommit=False, expire_on_commit=False)
    with factory() as session:
        yield session
    eng.dispose()
    get_settings.cache_clear()


class _OfflineProbeResponse:
    status_code = 200

    def json(self) -> dict:
        return {"ok": True, "is_logged_in": True, "labels": []}


class _OfflineProbeClient:
    """Default stand-in for httpx.Client inside live health probes: tests never hit real endpoints."""

    def __init__(self, *args: object, **kwargs: object) -> None: ...

    def __enter__(self) -> "_OfflineProbeClient":
        return self

    def __exit__(self, *args: object) -> None: ...

    def request(self, method: str, url: str, **kwargs: object) -> _OfflineProbeResponse:
        return _OfflineProbeResponse()


@pytest.fixture(autouse=True)
def _no_live_health_network(monkeypatch: pytest.MonkeyPatch) -> None:
    import core.connectors.live_health as live_health

    monkeypatch.setattr(live_health, "_HttpClient", _OfflineProbeClient)
