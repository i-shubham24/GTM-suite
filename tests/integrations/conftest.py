"""Shared helpers for the offline integration tests.

* ``block_real_network`` (autouse): any real HTTP attempt fails the test, so
  every test must inject an ``httpx.MockTransport``.
* ``_loader.load_module``: imports a module normally; if its *package*
  ``__init__`` fails to import (other packages are edited concurrently), loads
  the file directly. The modules under test only need stdlib + pydantic + httpx.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest

FIXTURES = Path(__file__).resolve().parent / "fixtures"


@pytest.fixture(autouse=True)
def block_real_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def _refuse(self: Any, request: httpx.Request) -> httpx.Response:  # noqa: ARG001
        raise AssertionError(f"Real network call attempted: {request.method} {request.url.host}")

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", _refuse)


class Recorder:
    """Collects requests and answers them from a route function."""

    def __init__(self, route: Callable[[httpx.Request], httpx.Response]) -> None:
        self.route = route
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self.route(request)

    def client(self) -> httpx.Client:
        return httpx.Client(transport=httpx.MockTransport(self))

    def bodies(self) -> list[Any]:
        out = []
        for req in self.requests:
            try:
                out.append(json.loads(req.content or b"null"))
            except ValueError:
                out.append(req.content.decode())
        return out


@pytest.fixture()
def recorder_factory() -> Callable[[Callable[[httpx.Request], httpx.Response]], Recorder]:
    return Recorder


@pytest.fixture()
def fixtures_dir() -> Path:
    return FIXTURES
