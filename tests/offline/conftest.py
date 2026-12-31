"""Fixtures for Offline & Partners (Sprint 10) tests: isolated DB, practice mode, every real HTTP call blocked."""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy.orm import Session


@pytest.fixture()
def db(isolated_db: Session) -> Session:
    return isolated_db


@pytest.fixture(autouse=True)
def _no_real_http(monkeypatch: pytest.MonkeyPatch) -> None:
    from pillars.offline import qr, shops

    class _Blocked:
        def __init__(self, *a: Any, **k: Any) -> None:
            raise AssertionError("Real HTTP attempted in an Offline test")

    monkeypatch.setattr(shops, "HttpClient", _Blocked)
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    qr.reset_rate_limits()
