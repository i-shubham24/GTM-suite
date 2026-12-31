"""Fixtures for the Communities package tests (all HTTP mocked; practice fixtures for search)."""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy.orm import Session


@pytest.fixture()
def db(isolated_db: Session) -> Session:
    return isolated_db


@pytest.fixture(autouse=True)
def _no_real_http(monkeypatch: pytest.MonkeyPatch) -> None:
    """Any accidental real HTTP call from this package fails loudly."""
    from pillars.communities.communities import search, tracker

    class _Blocked:
        def __init__(self, *a: Any, **k: Any) -> None:
            raise AssertionError("Real HTTP attempted in a Communities test")

    monkeypatch.setattr(search, "HttpClient", _Blocked)
    monkeypatch.setattr(tracker, "HttpClient", _Blocked)
