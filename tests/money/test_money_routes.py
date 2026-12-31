"""Route tests: a FastAPI app with ONLY the money router, on the isolated test database."""

from __future__ import annotations

from collections.abc import Generator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from money_helpers import CID, OTHER, add_deal, days_ago, partner, team
from sqlalchemy.orm import Session

from core.crm.service import update_deal_stage
from core.db.connection import get_db
from dashboard.api.routes.money import router


@pytest.fixture()
def client(db: Session) -> Generator[TestClient, None, None]:
    app = FastAPI()
    app.include_router(router)

    def _db() -> Generator[Session, None, None]:
        yield db

    app.dependency_overrides[get_db] = _db
    with TestClient(app) as c:
        yield c


def test_overview_keeps_old_keys_and_excludes_samples(client: TestClient, db: Session) -> None:
    add_deal(db, company_name="Sample Fake", stage="Won", deal_value=99999, mrr=9999, origin="sample")
    body = client.get(f"/api/money/overview?entity_id={CID}").json()
    for key in ("one_time_won_usd", "active_mrr_usd", "partner_payouts_due_usd", "ai_spend_usd", "revenue_by_pillar", "cost_per_qualified_lead_usd"):
        assert key in body
    assert body["one_time_won_usd"] == 0 and body["sample_only"] is True and "Practice sample" in body["practice_note"]
    assert len(body["cash_flow_trend"]) == 6 and len(body["per_pillar"]) == 7

    add_deal(db, company_name="Real Win", contact_email="r@realwin.io", stage="Won", deal_value=3200, mrr=850)
    body = client.get(f"/api/money/overview?entity_id={CID}").json()
    assert body["one_time_won_usd"] == 3200 and body["mrr_usd"] == 850 and body["sample_only"] is False
    assert client.get(f"/api/money/overview?entity_id={OTHER}").json()["one_time_won_usd"] == 0


def test_report_preview_and_send(client: TestClient, db: Session) -> None:
    team(db)
    prev = client.post("/api/money/reports/run", json={"entity_id": CID}).json()
    assert prev["delivered"] == [] and "Monday report" in prev["text"]
    sent = client.post("/api/money/reports/run", json={"entity_id": CID, "send": True}).json()
    assert len(sent["delivered"]) == 2
    hist = client.get(f"/api/money/reports?entity_id={CID}").json()
    assert len(hist["reports"]) == 1 and hist["reports"][0]["week"] == hist["last_full_week"]
    assert client.post("/api/money/reports/run", json={"entity_id": CID, "week": "bad"}).status_code == 422


def test_followups_commissions_and_case_study_routes(client: TestClient, db: Session) -> None:
    team(db)
    stale = add_deal(db, company_name="Stale Corp", contact_email="a@stalecorp.io", stage="Lead", at=days_ago(20))
    res = client.post(f"/api/money/followups/check?entity_id={CID}").json()
    assert res["created"] == 1 and res["drafted"] == 1
    fus = client.get(f"/api/money/followups?entity_id={CID}").json()["followups"]
    assert fus[0]["deal_id"] == stale.id and fus[0]["draft_status"] == "pending"
    done = client.post(f"/api/money/followups/{fus[0]['id']}/status", json={"entity_id": CID, "status": "dismissed"}).json()
    assert done["status"] == "dismissed"
    assert client.post(f"/api/money/followups/{fus[0]['id']}/status", json={"entity_id": OTHER, "status": "done"}).status_code == 404

    p = partner(db)
    won = add_deal(db, company_name="Partner Win", contact_email="b@partnerwin.io", stage="Proposal", deal_value=1000, mrr=100, partner_id=p.id,
                   notes="We automated their weekly invoicing. Invoicing time dropped from 6 hours to 1 hour.")
    update_deal_stage(db, won.id, stage="Won")
    ledger = client.get(f"/api/money/commissions?entity_id={CID}").json()
    assert len(ledger["rows"]) == 2 and ledger["totals"]["pending_usd"] == 220.0
    row = next(r for r in ledger["rows"] if r["invoice_type"] == "One-Time")
    assert client.post(f"/api/money/commissions/{row['id']}/status", json={"entity_id": CID, "status": "Paid"}).status_code == 422
    assert client.post(f"/api/money/commissions/{row['id']}/cash-received?entity_id={CID}").json()["commission"]["status"] == "Ready for Payout"
    assert client.post(f"/api/money/commissions/{row['id']}/status", json={"entity_id": CID, "status": "Paid"}).json()["status"] == "Paid"

    studies = client.get(f"/api/money/case-studies?entity_id={CID}").json()
    assert len(studies) == 1 and "6 hours" in studies[0]["text"]
    ok = client.post(f"/api/money/case-studies/{studies[0]['id']}/approve", json={"entity_id": CID}).json()
    assert ok["status"] == "ready_to_publish"

    rules = client.put("/api/money/rules", json={"entity_id": CID, "stale_days": 14, "tool_costs_monthly_usd": {"Instantly": 37}}).json()
    assert rules["stale_days"] == 14 and rules["tool_costs_monthly_usd"] == {"Instantly": 37.0}
    assert client.put("/api/money/rules", json={"entity_id": CID, "stale_days": 0}).status_code == 422
    assert client.post(f"/api/money/deals/{won.id}/cash", json={"entity_id": CID, "amount": 100, "kind": "monthly", "period": "2027-01"}).status_code == 200
