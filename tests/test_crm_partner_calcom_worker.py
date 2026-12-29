"""Tests for Central CRM, Agency Partner Portal (20%), Cal.com webhooks, and 15m Worker."""

from __future__ import annotations

import hashlib
import hmac
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from core.config import get_settings
from core.db import connection as db_conn
from core.db.connection import build_engine, init_db
from dashboard.api.main import create_app
from workers.scheduler import GTMWorker


@pytest.fixture()
def backbone_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    db_file = tmp_path / "backbone_test.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("LLM_MODE", "mock")
    monkeypatch.setenv("AUTH_ENABLED", "false")
    monkeypatch.setenv("CALCOM_WEBHOOK_SECRET", "cal-secret-123")
    get_settings.cache_clear()

    eng = build_engine(db_url)
    db_conn.engine = eng
    db_conn.SessionLocal.configure(bind=eng)
    init_db(target_engine=eng, seed_defaults=True)

    app = create_app()
    with TestClient(app) as client:
        yield client
    eng.dispose()
    get_settings.cache_clear()


def test_partner_onboarding_isolation_and_20_percent_ledger(backbone_client: TestClient) -> None:
    # Admin creates a partner
    created = backbone_client.post(
        "/api/partners",
        json={
            "agency_name": "NorthStar Digital",
            "contact_name": "Alex",
            "contact_email": "alex@northstar.example",
            "password": "partner-pass-123",
            "partner_code": "NORTHSTAR",
        },
    )
    assert created.status_code == 201
    assert "partner=NORTHSTAR" in created.json()["tracking_link"]
    partner_id = created.json()["id"]

    # Unauthenticated partner portal access must fail
    assert backbone_client.get("/api/partner-portal/dashboard").status_code == 401

    # Sign in as partner
    login = backbone_client.post(
        "/api/partner-portal/login",
        json={"identifier": "NORTHSTAR", "password": "partner-pass-123"},
    )
    assert login.status_code == 200

    # Partner submits a 4-field referral lead
    lead = backbone_client.post(
        "/api/partner-portal/leads",
        json={
            "company_name": "Maple Retail Co",
            "contact_name": "Chris",
            "contact_email": "chris@mapleretail.ca",
            "service_interest": "Tech AMC & Maintenance Retainer",
            "region": "CA",
        },
    )
    assert lead.status_code == 201
    assert lead.json()["milestone"] == "Intro Scheduled"

    # Admin records cleared Monthly AMC invoice -> 20% commission
    comm = backbone_client.post(
        f"/api/partners/{partner_id}/commissions",
        json={
            "deal_id": lead.json()["deal_id"],
            "invoice_type": "Monthly AMC",
            "invoice_amount": 1500.0,
            "status": "Ready for Payout",
            "notes": "Month 1 AMC cleared",
        },
    )
    assert comm.status_code == 201
    assert comm.json()["commission_amount"] == 300.0

    # Partner views scoped dashboard & downloads Co-Sell Kit
    dash = backbone_client.get("/api/partner-portal/dashboard")
    assert dash.status_code == 200
    body = dash.json()
    assert body["totals"]["ready_usd"] == 300.0
    assert len(body["pipeline"]) == 1
    assert body["pipeline"][0]["client_name"] == "Maple Retail Co"
    assert len(body["cosell_kit"]) >= 3

    kit = backbone_client.get(body["cosell_kit"][0]["download_url"])
    assert kit.status_code == 200
    assert "Humble Solutions" in kit.text


def test_calcom_booking_webhook_creates_deal_and_precall_brief(backbone_client: TestClient) -> None:
    # Create partner first so partner attribution resolves
    backbone_client.post(
        "/api/partners",
        json={
            "agency_name": "AgencyX",
            "contact_name": "Sam",
            "contact_email": "sam@agencyx.example",
            "password": "pw",
            "partner_code": "AGENCYX",
        },
    )

    payload = {
        "triggerEvent": "BOOKING_CREATED",
        "payload": {
            "uid": "cal_uid_999",
            "type": "humble-tech-amc-discovery",
            "attendees": [{"name": "Jordan Lee", "email": "jordan@acmeshop.co.uk", "timeZone": "Europe/London"}],
            "metadata": {"utm_source": "reddit", "utm_pillar": "Pillar 3", "partner": "AGENCYX"},
            "responses": {"company": "Acme Shop UK", "notes": "Need Shopify AMC and speed fixes"},
        },
    }
    raw = json.dumps(payload).encode("utf-8")
    sig = hmac.new(b"cal-secret-123", raw, hashlib.sha256).hexdigest()

    # Reject tampered signature
    bad = backbone_client.post("/api/webhooks/calcom", content=raw, headers={"X-Cal-Signature-256": "bad"})
    assert bad.status_code == 401

    ok = backbone_client.post("/api/webhooks/calcom", content=raw, headers={"X-Cal-Signature-256": sig})
    assert ok.status_code == 200
    data = ok.json()
    assert data["company_entity"] == "Humble Solutions"
    assert data["stage"] == "Call Booked"
    assert data["partner_id"] is not None
    assert "Acme Shop UK" in data["pre_call_brief"]


def test_worker_single_cycle(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db_file = tmp_path / "worker_test.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("LLM_MODE", "mock")
    get_settings.cache_clear()

    eng = build_engine(db_url)
    db_conn.engine = eng
    db_conn.SessionLocal.configure(bind=eng)
    init_db(target_engine=eng, seed_defaults=True)

    worker = GTMWorker(interval_minutes=15, include_fixtures=True)
    summary = worker.run_once()
    assert "[humble_solutions]" in summary
    assert "[assignxperts]" in summary
    assert "communities_find_check=" in summary or "jobs_find_check=" in summary

    eng.dispose()
    get_settings.cache_clear()
