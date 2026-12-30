"""Route tests: a FastAPI app with ONLY the communities router, on the isolated test database."""

from __future__ import annotations

from collections.abc import Generator

import pytest
from cq_helpers import CID, OTHER
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from core.db.connection import get_db
from dashboard.api.routes.communities import router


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


def test_client_is_required_and_must_exist(client: TestClient) -> None:
    assert client.get("/api/communities/overview").status_code == 400
    assert client.get("/api/communities/overview?client_id=nope").status_code == 404
    r = client.get("/api/communities/overview?entity_id=humble_solutions")
    assert r.status_code == 200
    body = r.json()
    assert body["search_mode"] == "practice" and body["controls"]["posting"] == "manual"


def test_full_flow_over_http(client: TestClient) -> None:
    r = client.post(f"/api/communities/watchlists{q()}", json={"name": "Shopify", "service": "tech_amc", "keywords": "shopify checkout", "phrase_variants": False})
    assert r.status_code == 200, r.text
    wl_id = r.json()["id"]
    assert client.post(f"/api/communities/targets{q()}", json={"platform": "reddit", "name": "r/shopify"}).json()["name"] == "shopify"
    assert client.post(f"/api/communities/targets{q()}", json={"platform": "facebook", "name": "FB group"}).json()["manual"] is True
    assert client.get(f"/api/communities/watchlists/queries{q()}").json()["count"] == 1

    run = client.post(f"/api/communities/finder/run{q()}", json={}).json()
    assert run["status"] == "completed" and run["counts"]["new_finds"] >= 1

    threads = client.get(f"/api/communities/threads{q()}&min_score=7&platform=reddit").json()["threads"]
    t = next(x for x in threads if "Shopify checkout" in x["title"])
    assert t["platform_label"] == "Reddit" and t["origin"] == "sample" and t["inbox_id"]

    replies = client.get(f"/api/communities/replies{q()}").json()["replies"]
    rid = next(x["inbox_id"] for x in replies if x["opportunity_id"] == t["opportunity_id"])
    edited = client.put(f"/api/communities/replies/{rid}{q()}", json={"text": "Check your app embeds first. Which apps did you add recently? https://spam.io"}).json()
    assert any(v["code"] == "link_policy" for v in edited["violations"])
    cp = client.get(f"/api/communities/replies/{rid}/copy{q()}").json()
    assert cp["ready"] is False and cp["thread_url"].startswith("https://reddit.com/")

    bad = client.post(f"/api/communities/replies/{rid}/posted{q()}", json={"live_url": "https://linkedin.com/posts/x"})
    assert bad.status_code == 400
    ok = client.post(f"/api/communities/replies/{rid}/posted{q()}", json={"live_url": "https://www.reddit.com/r/shopify/comments/1h8x2k/x/m9q1x0/", "final_text": "Check your app embeds first, defer the ones that do not touch checkout. Which apps did you add recently?"})
    assert ok.status_code == 200 and ok.json()["send_mode"] == "manual"

    trk = client.post(f"/api/communities/tracker/run{q()}", json={"force": True}).json()
    assert trk["counts"]["new_replies"] >= 1
    tracked = client.get(f"/api/communities/tracker{q()}").json()
    tid = tracked["tracked"][0]["tracker_id"]
    assert tracked["reply_inbox"]
    deal = client.post(f"/api/communities/tracker/{tid}/deal{q()}", json={"notes": "DM'd"}).json()
    assert deal["deal_id"]

    m = client.get(f"/api/communities/metrics{q()}").json()
    assert m["replies_posted"] == 1 and m["deals"] == 1
    d = client.post(f"/api/communities/digest{q()}", json={}).json()
    assert d["digest_id"] and d["topics"]["count"] >= 1
    assert client.delete(f"/api/communities/watchlists/{wl_id}{q()}").status_code == 200


def test_isolation_between_clients(client: TestClient) -> None:
    wl = client.post(f"/api/communities/watchlists{q()}", json={"keywords": ["shopify checkout"]}).json()
    assert client.put(f"/api/communities/watchlists/{wl['id']}{q(OTHER)}", json={"name": "x"}).status_code == 404
    assert client.get(f"/api/communities/watchlists{q(OTHER)}").json()["watchlists"] == []
    cap = client.post(f"/api/communities/capture{q()}", json={"text": "Need a Shopify developer to fix our checkout this week, budget ready.", "platform": "facebook"}).json()
    assert client.get(f"/api/communities/replies/{cap['inbox_id']}/copy{q(OTHER)}").status_code == 404
    assert client.get(f"/api/communities/threads{q(OTHER)}").json()["threads"] == []


def test_bookmarklet_endpoints(client: TestClient) -> None:
    info = client.get(f"/api/communities/capture/bookmarklet{q()}&base_url=https://gtm.example.test").json()
    js = info["bookmarklet"]
    token = js.split('token:"', 1)[1].split('"', 1)[0]
    r = client.post(
        "/api/communities/capture/bookmarklet",
        content=f"token={token}&url=https%3A%2F%2Fwww.linkedin.com%2Fposts%2Fa_b-activity-7281234567890777777-x&title=LinkedIn&text=Looking+for+a+white+label+dev+partner+for+agency+overflow+work",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    assert r.status_code == 200 and "Thread captured" in r.text
    bad = client.post("/api/communities/capture/bookmarklet", content="token=nope&url=x", headers={"Content-Type": "application/x-www-form-urlencoded"})
    assert bad.status_code == 400 and "not valid" in bad.text
    client.post(f"/api/communities/capture/bookmarklet/rotate{q()}")
    old = client.post("/api/communities/capture/bookmarklet", content=f"token={token}&url=https%3A%2F%2Freddit.com%2Fr%2Fx%2Fcomments%2Fzz11zz%2F", headers={"Content-Type": "application/x-www-form-urlencoded"})
    assert old.status_code == 400


def test_manual_round_settings_and_telegram_preview(client: TestClient) -> None:
    t = client.post(f"/api/communities/targets{q()}", json={"platform": "linkedin_group", "name": "SaaS Founders"}).json()
    rnd = client.get(f"/api/communities/manual-round{q()}").json()
    assert rnd["total"] == 1 and rnd["due_count"] == 1
    assert client.post(f"/api/communities/manual-round/{t['id']}/checked{q()}", json={"note": "nothing new"}).json()["last_checked_at"]
    assert client.get(f"/api/communities/manual-round{q()}").json()["due_count"] == 0
    s = client.put(f"/api/communities/settings{q()}", json={"daily_query_budget": 5000}).json()
    assert s["daily_query_budget"] == 1000  # clamped
    cap = client.post(f"/api/communities/capture{q()}", json={"text": "Need a Shopify developer to fix our checkout this week, budget ready.", "platform": "facebook"}).json()
    prev = client.get(f"/api/communities/telegram/preview/{cap['inbox_id']}{q()}").json()
    assert prev["sent"] is False and prev["payload"]["reply_markup"]["inline_keyboard"]
    assert client.post(f"/api/communities/threads/999999/draft{q()}", json={}).status_code == 404
