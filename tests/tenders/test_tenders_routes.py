"""Route tests: a FastAPI app with ONLY the tenders router, on the isolated test database."""

from __future__ import annotations

import base64
from collections.abc import Generator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from tenders_helpers import CID, OTHER, seed_vault

from core.db.connection import get_db
from core.db.models import SendRecord
from dashboard.api.routes.tenders_v2 import router


@pytest.fixture()
def client(db: Session) -> Generator[TestClient, None, None]:
    app = FastAPI()
    app.include_router(router)

    def _db() -> Generator[Session, None, None]:
        yield db

    app.dependency_overrides[get_db] = _db
    with TestClient(app) as c:
        yield c


def q(cid: str = CID) -> str:
    return f"?client_id={cid}"


def test_client_required_and_overview(client: TestClient) -> None:
    assert client.get("/api/tenders/overview").status_code == 400
    assert client.get("/api/tenders/overview?client_id=nope").status_code == 404
    body = client.get(f"/api/tenders/overview{q()}").json()
    assert body["active"] is True and body["sources"]["gem"]["mode"] == "practice" and body["controls"]["submitting"] == "manual"
    assert "Deadline too close" in body["skip_reasons"]
    off = client.get(f"/api/tenders/overview{q(OTHER)}").json()
    assert off["active"] is False
    assert client.post(f"/api/tenders/pull{q(OTHER)}").status_code == 403


def test_full_bid_flow_over_http(client: TestClient, db: Session) -> None:
    seed_vault(db)
    db.commit()
    pulled = client.post(f"/api/tenders/pull{q()}").json()
    assert pulled["counts"]["new_bids"] == 6 and pulled["counts"]["duplicates"] == 1
    decide = client.get(f"/api/tenders/bids{q()}&view=decide").json()["bids"]
    assert decide and all(b["status"] == "in_inbox" and b["origin"] == "sample" for b in decide)
    bid = next(b for b in decide if b["bid_number"] == "GEM/2026/B/7154021")
    fid = bid["find_id"]
    assert any(f["name"] == "bid_end_datetime" and f["page"] == 1 for f in bid["fields"])
    assert client.post(f"/api/tenders/bids/{fid}/submitted{q()}", json={"bid_reference": "REF-1"}).status_code == 400
    assert client.get(f"/api/tenders/bids/{fid}/pack{q()}").status_code == 400
    res = client.post(f"/api/tenders/bids/{fid}/bid{q()}", json={"note": "Good fit"}).json()
    assert res["status"] == "approved" and res["bid"]["has_bid_pack"] is True
    pack = client.get(f"/api/tenders/bids/{fid}/pack{q()}").json()
    assert pack["pack"]["checklist"] and "never submits" in pack["text"]
    assert db.query(SendRecord).count() == 0
    sub = client.post(f"/api/tenders/bids/{fid}/submitted{q()}", json={"bid_reference": "GEM-SUB-778", "our_price_inr": 1700000}).json()
    assert sub["send_mode"] == "manual" and sub["bid"]["bid_reference"] == "GEM-SUB-778"
    result = client.post(f"/api/tenders/bids/{fid}/result{q()}", json={"result": "lost", "l1_price_inr": 1600000, "winner": "Acme", "our_rank": 2}).json()
    assert result["status"] == "lost" and result["result"]["gap_pct"] == 6.25
    assert client.get(f"/api/tenders/pricing{q()}").json()["total"]["lost"] == 1
    other = next(b for b in decide if b["find_id"] != fid)
    assert client.post(f"/api/tenders/bids/{other['find_id']}/skip{q()}", json={"reason": ""}).status_code == 400
    assert client.post(f"/api/tenders/bids/{other['find_id']}/skip{q()}", json={"reason": "Value too low"}).json()["status"] == "rejected"
    # Client isolation over HTTP.
    assert client.get(f"/api/tenders/bids/{fid}{q(OTHER)}").status_code == 404
    assert client.get(f"/api/tenders/bids{q(OTHER)}").json()["bids"] == []


def test_manual_bid_attach_vault_and_reminders(client: TestClient) -> None:
    added = client.post(f"/api/tenders/bids{q()}", json={"bid_number": "GEM/2026/B/7000002", "title": "Portal AMC", "deadline": "2027-02-20 15:00"}).json()
    fid = added["find_id"]
    assert added["bid"]["read_status"] == "listing_only"
    assert client.post(f"/api/tenders/bids{q()}", json={"bid_number": "GEM/2026/B/7000002"}).status_code == 400
    assert client.post(f"/api/tenders/bids/{fid}/attach{q()}", json={}).status_code == 400
    bad = base64.b64encode(b"hello").decode()
    assert client.post(f"/api/tenders/bids/{fid}/attach{q()}", json={"pdf_base64": bad}).status_code == 400
    text = "Bid Number: GEM/2026/B/7000002\nBid End Date/Time 20-02-2027 15:00:00\nMinimum Average Annual Turnover of the bidder (For 3 Years) 20 Lakh (s)"
    att = client.post(f"/api/tenders/bids/{fid}/attach{q()}", json={"text": text}).json()
    assert att["bid"]["read_status"] == "read"
    v = client.post(f"/api/tenders/vault{q()}", json={"doc_type": "turnover", "label": "CA certificate", "turnover_inr": 5000000}).json()
    assert v["rechecked_bids"] >= 1
    vault = client.get(f"/api/tenders/vault{q()}").json()
    assert vault["facts"]["avg_annual_turnover_inr"] == 5000000
    bid = client.get(f"/api/tenders/bids/{fid}{q()}").json()
    assert {r["rule"]: r["status"] for r in bid["rules"]}["turnover"] == "pass"
    rem = client.post(f"/api/tenders/reminders/run{q()}").json()
    assert "sent" in rem
    assert client.get(f"/api/tenders/runs{q()}").json()["runs"]
    assert client.put(f"/api/tenders/settings{q()}", json={"min_score": 11}).status_code == 400
    s = client.put(f"/api/tenders/settings{q()}", json={"keywords": "website, amc", "states": ["Delhi"]}).json()
    assert s["keywords"] == ["website", "amc"] and s["states"] == ["Delhi"]
