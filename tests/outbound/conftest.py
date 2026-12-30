"""Fixtures for Outbound v2 tests (offline, isolated DB, no real HTTP or SMTP)."""

from __future__ import annotations

import pytest
from sqlalchemy.orm import Session


@pytest.fixture()
def db(isolated_db: Session) -> Session:
    return isolated_db
