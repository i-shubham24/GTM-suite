"""Telegram one-tap approval, routes (practice end to end) and the scheduler tick."""

from __future__ import annotations

from collections.abc import Generator

import pytest
from ct_helpers import CID, OTHER, FakePostiz, account, draft_for, future, use_postiz
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from core.db.connection import get_db
from core.db.models import RunRecord
from core.integrations.telegram_bot import sign_callback
from dashboard.api.routes.content_v2 import router
from pillar2_content.studio import composer as cmp
from pillar2_content.studio import telegram as tg
from pillar2_content.studio.scheduled import run_content_tick


def _btn(action: str, sid: int) -> str:
    return sign_callback(action, f"ct.{sid}", tg.PRACTICE_SECRET)


def test_telegram_approve_posts_via_postiz(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakePostiz()
    use_postiz(monkeypatch, fake)
    row = draft_for(db, [account(db)])
    cmp.schedule_post(db, CID, row.id)
    out = tg.handle_callback(db, _btn("approve", row.id))
    assert out["ok"] and "Posted" in out["answer"] and row.status == "sent"
    again = tg.handle_callback(db, _btn("approve", row.id))
    assert again["ok"] is False and len(fake.calls) == 1


def test_telegram_skip_and_fix(db: Session) -> None:
    row = draft_for(db, [account(db)])
    cmp.schedule_post(db, CID, row.id)
    fix = tg.handle_callback(db, _btn("fix", row.id))
    assert "#ctf" in fix["payload"]["text"]
    done = tg.handle_text_reply(db, "Make it shorter", fix["payload"]["text"])
    assert done["ok"] and row.status == "draft" and row.postiz_payload_json["fix_note"] == "Make it shorter"
    cmp.schedule_post(db, CID, row.id)
    skip = tg.handle_callback(db, _btn("skip", row.id))
    assert skip["ok"] and row.status == "rejected"
    with pytest.raises(PermissionError):
        tg.handle_callback(db, _btn("approve", row.id), client_id=OTHER)


def test_bad_signature_rejected(db: Session) -> None:
    row = draft_for(db, [account(db)])
    assert tg.handle_callback(db, sign_callback("approve", f"ct.{row.id}", "another-secret-that-is-long"))["ok"] is False


@pytest.fixture()
def client(db: Session) -> Generator[TestClient, None, None]:
    app = FastAPI()
    app.include_router(router)

    def _db() -> Generator[Session, None, None]:
        yield db

    app.dependency_overrides[get_db] = _db
    with TestClient(app) as c:
        yield c


def test_routes_practice_end_to_end(client: TestClient, db: Session) -> None:
    assert client.get("/api/content/overview").status_code == 400
    assert client.get("/api/content/overview?client_id=nope").status_code == 404
    q = f"?client_id={CID}"
    ov = client.get(f"/api/content/overview{q}").json()
    assert ov["modes"]["postiz"] == "practice" and ov["controls"]["posting"] == "after approval only"
    topics = client.post(f"/api/content/topics/rank{q}", json={"limit": 5}).json()["topics"]
    assert topics and topics[0]["evidence"]
    picked = client.post(f"/api/content/topics/pick{q}", json={"auto_top": 3}).json()["picked"]
    assert len(picked) == 3
    assert client.post(f"/api/content/competitors/practice{q}").status_code == 200
    w = client.post(f"/api/content/competitors/watch{q}", json={}).json()
    assert w["counts"]["channels"] >= 3 and w["counts"]["qualified"] > 0
    s = client.post(f"/api/content/scripts{q}", json={"topic_id": picked[0]["id"], "channel": "youtube"}).json()
    assert s["status"] == "ready"
    p = client.post(f"/api/content/posts{q}", json={"kind": "x_thread", "topic_id": picked[0]["id"]}).json()
    assert p["limits"]["ok"] and all(n <= 280 for n in p["limits"]["counts"])
    acc = client.post(f"/api/content/accounts{q}", json={"platform": "linkedin", "handle": "@humble"}).json()
    d = client.post(f"/api/content/composer/drafts{q}", json={"account_ids": [acc["id"]], "text": "Root cause first.", "scheduled_for": future()}).json()
    assert d["status"] == "draft"
    r = client.post(f"/api/content/schedule/{d['id']}/request-approval{q}").json()
    assert r["ok"] and r["schedule"]["status"] == "awaiting_approval"
    a = client.post(f"/api/content/schedule/{d['id']}/approve{q}").json()
    assert a["schedule"]["status"] == "handed_off"
    assert client.get(f"/api/content/schedule/{d['id']}?client_id={OTHER}").status_code == 404
    cal = client.get(f"/api/content/schedule{q}").json()["items"]
    assert len(cal) == 1


def test_content_tick(db: Session) -> None:
    out = run_content_tick(db, CID, prefer_real=False)
    assert out["competitor_watch"] is not None and out["topics"] is not None
    again = run_content_tick(db, CID, prefer_real=False)
    assert again["competitor_watch"] is None and again["topics"] is None  # daily / weekly cadence
    assert db.query(RunRecord).filter_by(client_id=CID, workflow="content_results_reader").count() == 2
