"""Fixtures for the Money (Sprint 9) tests: isolated DB, practice mode, every real HTTP call blocked."""

from __future__ import annotations

from typing import Any

import httpx
import pytest
from sqlalchemy.orm import Session


@pytest.fixture()
def db(isolated_db: Session) -> Session:
    return isolated_db


@pytest.fixture(autouse=True)
def _no_real_http(monkeypatch: pytest.MonkeyPatch) -> None:
    """Any real network transport fails the test (FastAPI's TestClient uses its own in-process transport)."""

    def _blocked(self: Any, request: httpx.Request) -> httpx.Response:
        raise AssertionError(f"Real HTTP attempted in a Money test: {request.url}")

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", _blocked)
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
