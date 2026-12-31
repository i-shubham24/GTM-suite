"""Fixtures for Govt Tenders (Sprint 10) tests: isolated DB, practice mode, every real HTTP call blocked."""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy.orm import Session


@pytest.fixture()
def db(isolated_db: Session) -> Session:
    return isolated_db


@pytest.fixture(autouse=True)
def _no_real_http(monkeypatch: pytest.MonkeyPatch) -> None:
    from pillar4_outbound.tenders_flow import sources

    class _Blocked:
        def __init__(self, *a: Any, **k: Any) -> None:
            raise AssertionError("Real HTTP attempted in a Tenders test")

    monkeypatch.setattr(sources, "HttpClient", _Blocked)
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
