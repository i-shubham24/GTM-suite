"""Route tests: a FastAPI app with ONLY the offline router, on the isolated test database."""

from __future__ import annotations

from collections.abc import Generator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from offline_helpers import CID, LANDING, OTHER
from sqlalchemy.orm import Session

from core.db.connection import get_db
from core.db.models import CRMDeal, OutboundLead, OutcomeRecord, SendRecord
from dashboard.api.routes.offline_v2 import router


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
    assert client.get("/api/offline/overview").status_code == 400
    assert client.get("/api/offline/overview?client_id=nope").status_code == 404
    body = client.get(f"/api/offline/overview{q()}").json()
    assert body["active"] is True and body["sources"]["places"]["mode"] == "practice" and body["controls"]["whatsapp"] == "link_only"
    other = client.get(f"/api/offline/overview{q(OTHER)}").json()
    assert other["active"] is False and other["inactive_reason"]


def test_qr_png_and_public_redirect_logs_scan(client: TestClient, db: Session) -> None:
    assert client.put(f"/api/offline/settings{q()}", json={"landing_url": "not a url"}).status_code == 400
    assert client.put(f"/api/offline/settings{q()}", json={"landing_url": LANDING}).status_code == 200
    camp = client.post(f"/api/offline/qr{q()}", json={"name": "Flyers Sector 17", "owner": "ravi"}).json()
    png = client.get(f"/api/offline/qr/{camp['id']}/png{q()}")
    assert png.status_code == 200 and png.headers["content-type"] == "image/png" and png.content[:4] == b"\x89PNG"
    assert client.get(f"/api/offline/qr/{camp['id']}/png{q(OTHER)}").status_code == 404
    # Public redirect: no client_id, no auth.
    r = client.get(f"/api/offline/r/{camp['code']}", follow_redirects=False)
    assert r.status_code == 302 and r.headers["location"] == camp["tracked_url"] and "utm_campaign=flyers-sector-17" in r.headers["location"]
    scans = [o for o in db.query(OutcomeRecord).filter_by(client_id=CID).all() if (o.metadata_json or {}).get("kind") == "qr_scan"]
    assert len(scans) == 1 and scans[0].metadata_json["code"] == camp["code"]
    assert client.get("/api/offline/r/zzzzzzz", follow_redirects=False).status_code == 404
    listed = client.get(f"/api/offline/qr{q()}").json()["campaigns"]
    assert listed[0]["scans"] == 1
    client.post(f"/api/offline/qr/{camp['id']}/active{q()}", json={"active": False})
    assert client.get(f"/api/offline/r/{camp['code']}", follow_redirects=False).status_code == 404


def test_qr_redirect_rate_limited(client: TestClient, db: Session) -> None:
    from pillar6_offline import qr

    client.put(f"/api/offline/settings{q()}", json={"landing_url": LANDING})
    camp = client.post(f"/api/offline/qr{q()}", json={"name": "Stickers"}).json()
    codes = [client.get(f"/api/offline/r/{camp['code']}", follow_redirects=False).status_code for _ in range(qr.HARD_LIMIT + 1)]
    assert codes[0] == 302 and codes[qr.COUNT_LIMIT] == 302 and codes[-1] == 429
    scans = [o for o in db.query(OutcomeRecord).filter_by(client_id=CID).all() if (o.metadata_json or {}).get("kind") == "qr_scan"]
    assert len(scans) == qr.COUNT_LIMIT  # scans above the soft limit still redirect but are not counted


def test_shops_route_visit_deal_whatsapp_over_http(client: TestClient, db: Session) -> None:
    found = client.post(f"/api/offline/shops/find{q()}", json={"area": "Chandigarh", "category": "grocery"}).json()
    assert found["counts"]["new_shops"] == 5
    shops = client.get(f"/api/offline/shops{q()}&min_score=6").json()["shops"]
    ids = [s["find_id"] for s in shops]
    route = client.post(f"/api/offline/shops/route{q()}", json={"find_ids": ids}).json()
    assert len(route["stops"]) == len(ids) and route["stops"][0]["stop"] == 1
    pitch = client.get(f"/api/offline/shops/{ids[0]}/pitch{q()}").json()
    assert pitch["text"]
    visits = client.post(f"/api/offline/shops/visits{q()}", json={"find_ids": ids[:1]}).json()["visits"]
    vid = visits[0]["id"]
    assert client.patch(f"/api/offline/visits/{vid}{q()}", json={"status": "interested", "notes": "Wants a site"}).json()["status"] == "interested"
    deal = client.post(f"/api/offline/visits/{vid}/deal{q()}", json={"deal_value": 20000}).json()
    assert db.get(CRMDeal, deal["deal_id"]).source_pillar == "Offline"
    wa = client.post(f"/api/offline/visits/{vid}/whatsapp{q()}", json={"sender": "Ravi"}).json()
    assert wa["wa_link"].startswith("https://wa.me/") and wa["sent"] is False
    assert db.query(SendRecord).count() == 0
    walk = client.post(f"/api/offline/visits{q()}", json={"shop_name": "Gupta Sweets", "status": "visited"}).json()
    assert walk["status"] == "visited"
    lst = client.get(f"/api/offline/visits{q()}").json()
    assert lst["counts"]["total"] == 2 and lst["counts"]["deals"] == 1
    assert client.get(f"/api/offline/visits{q(OTHER)}").json()["visits"] == []
    assert client.post(f"/api/offline/visits/{vid}/deal{q(OTHER)}", json={}).status_code == 403


def test_referrals_and_agencies_over_http(client: TestClient, db: Session) -> None:
    client.put(f"/api/offline/settings{q()}", json={"landing_url": LANDING, "reward_inr": 2500})
    code = client.post(f"/api/offline/referrals/codes{q()}", json={"referrer_name": "Meera Textiles"}).json()
    assert code["reward_inr"] == 2500 and f"ref={code['code']}" in code["link"]
    lead = client.post(f"/api/offline/referrals/leads{q()}", json={"code": code["code"], "name": "Kiran"}).json()
    won = client.post(f"/api/offline/referrals/leads/{lead['id']}/won{q()}", json={"deal_value": 30000}).json()
    rid = won["reward_id"]
    assert client.post(f"/api/offline/referrals/rewards/{rid}/status{q()}", json={"status": "paid", "paid_reference": "x"}).status_code == 400
    assert client.post(f"/api/offline/referrals/rewards/{rid}/status{q()}", json={"status": "approved"}).json()["status"] == "approved"
    ov = client.get(f"/api/offline/referrals{q()}").json()
    assert ov["ledger_totals"]["approved"] == 2500 and ov["leads"][0]["name"] == "Kiran"
    found = client.post(f"/api/offline/agencies/find{q()}", json={"area": "Chandigarh"}).json()
    assert found["counts"]["mode"] == "practice"
    ags = client.get(f"/api/offline/agencies{q()}").json()["agencies"]
    res = client.post(f"/api/offline/agencies/outbound{q()}", json={"find_ids": [ags[0]["find_id"]]}).json()
    assert len(res["created"]) == 1 and db.query(OutboundLead).filter_by(entity_id=CID, track="agency_partner").count() == 1
    assert client.post(f"/api/offline/agencies/outbound{q()}", json={"find_ids": []}).status_code == 400
