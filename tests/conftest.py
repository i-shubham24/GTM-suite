"""Pytest fixtures providing isolated temp databases and clean settings."""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from core.config import get_settings
from core.db.connection import init_db


@pytest.fixture()
def isolated_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[Session, None, None]:
    db_file = tmp_path / "test_gtm.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("LLM_MODE", "mock")
    monkeypatch.setenv("AUTH_ENABLED", "false")
    get_settings.cache_clear()

    eng = create_engine(db_url, connect_args={"check_same_thread": False}, future=True)
    init_db(target_engine=eng, seed_defaults=True)
    factory = sessionmaker(bind=eng, autoflush=False, autocommit=False, expire_on_commit=False)
    with factory() as session:
        yield session
    eng.dispose()
    get_settings.cache_clear()
