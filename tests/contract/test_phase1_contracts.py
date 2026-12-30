"""Contract tests: verify helper schemas, connector parity, and Settings Real/Practice toggling."""

from __future__ import annotations

from sqlalchemy.orm import Session

from core.ai.runner import HELPERS_DIR, HelperRunner, _load_schema
from core.connectors.practice.client import PracticeConnector
from core.connectors.registry import (
    check_connection_health,
    list_client_connections,
    toggle_connection_mode,
)
from helpers.catalog_builder import HELPER_SPECS


def test_all_23_helpers_have_valid_folders_and_schemas(isolated_db: Session) -> None:
    runner = HelperRunner(isolated_db, "humble_solutions")
    assert len(HELPER_SPECS) >= 23
    for spec in HELPER_SPECS:
        name = spec["name"]
        hdir = HELPERS_DIR / name
        assert (hdir / "prompt.md").exists(), f"Missing prompt.md for {name}"
        assert (hdir / "schema.py").exists(), f"Missing schema.py for {name}"
        assert (hdir / "examples.jsonl").exists(), f"Missing examples.jsonl for {name}"
        assert (hdir / "README.md").exists(), f"Missing README.md for {name}"

        schema_cls = _load_schema(hdir)
        assert schema_cls is not None
        out, ai_mode = runner.run(
            name,
            {
                "title": "Need Shopify checkout optimization",
                "body": "LCP is 4.6s on US mobile traffic, budget $3500",
                "company_name": "Meridian Clinics",
                "reply_text": "Happy to see a demo Thursday",
                "bid_number": "GEM/2026/B/742001",
            },
        )
        assert ai_mode == "practice"
        validated = schema_cls.model_validate(out)
        assert validated is not None


def test_practice_connector_send_never_claims_confirmed() -> None:
    conn = PracticeConnector("postiz", "Postiz Social Scheduler", "delivery")
    health = conn.health()
    assert health.mode == "practice"
    assert health.healthy is True

    res = conn.send(client_id="humble_solutions", payload={"text": "Test post"})
    assert res.send_mode == "practice"
    assert res.confirmed is False
    assert res.live_url == ""


class _FakeResp:
    def __init__(self, status_code: int = 200, payload: dict | None = None) -> None:
        self.status_code = status_code
        self._payload = payload or {}

    def json(self) -> dict:
        return self._payload


class _FakeClient:
    """Stands in for httpx.Client so no real (or paid) endpoint is ever called."""

    calls: list[str] = []
    status = 200

    def __init__(self, *a, **k) -> None: ...

    def __enter__(self):
        return self

    def __exit__(self, *a) -> None: ...

    def request(self, method: str, url: str, **kwargs) -> _FakeResp:
        _FakeClient.calls.append(url)
        return _FakeResp(_FakeClient.status, {"is_logged_in": True})


def test_toggle_connection_real_with_key_requires_no_code_change(isolated_db: Session, monkeypatch) -> None:
    import core.connectors.live_health as lh

    monkeypatch.setattr(lh, "_HttpClient", _FakeClient)
    _FakeClient.calls = []
    conns = list_client_connections(isolated_db, "humble_solutions")
    assert len(conns) >= 15

    # Switching Apollo to Real without a key reports missing_key honestly
    missing = toggle_connection_mode(
        isolated_db,
        client_id="humble_solutions",
        service="apollo",
        mode="real",
    )
    assert missing["mode"] == "real"
    assert missing["health_status"] == "missing_key"
    assert missing["healthy"] is False

    # Adding the key in Settings makes the connection healthy once the live test call succeeds (mocked here)
    ready = toggle_connection_mode(
        isolated_db,
        client_id="humble_solutions",
        service="apollo",
        mode="real",
        config_updates={"APOLLO_API_KEY": "test_apollo_secret_123"},
    )
    assert ready["healthy"] is True
    assert ready["health_status"] == "healthy"
    assert check_connection_health(isolated_db, client_id="humble_solutions", service="apollo").healthy is True
    assert any("api.apollo.io" in u for u in _FakeClient.calls)

    # A rejected key is never reported healthy
    _FakeClient.status = 401
    bad = toggle_connection_mode(
        isolated_db,
        client_id="humble_solutions",
        service="apollo",
        mode="real",
        config_updates={"APOLLO_API_KEY": "rejected_key"},
    )
    _FakeClient.status = 200
    assert bad["healthy"] is False
    assert bad["health_status"] == "error"
