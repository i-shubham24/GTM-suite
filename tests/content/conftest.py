"""Fixtures for the Content studio tests: isolated DB, no real HTTP, practice media adapters only."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from sqlalchemy.orm import Session


@pytest.fixture()
def db(isolated_db: Session) -> Session:
    return isolated_db


@pytest.fixture(autouse=True)
def _no_real_http(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Any accidental real HTTP from this package fails loudly; media files stay under tmp_path."""
    from pillars.content.studio import youtube_client

    class _Blocked:
        def __init__(self, *a: Any, **k: Any) -> None:
            raise AssertionError("Real HTTP attempted in a Content test")

    monkeypatch.setattr(youtube_client, "HttpClient", _Blocked)
    monkeypatch.setenv("MEDIA_WORK_DIR", str(tmp_path / "media"))
    monkeypatch.setenv("MEDIA_FORCE_PRACTICE", "1")
    for var in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "POSTIZ_API_KEY", "YOUTUBE_API_KEY"):
        monkeypatch.delenv(var, raising=False)
