"""Pause rules hardening (rejected twice, unverified claim, negative comments >= threshold, viral review) and new content_v2 routes."""

from __future__ import annotations

from collections.abc import Generator
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from ct_helpers import CID, FakePostiz, account, draft_for, future, topic, use_postiz
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from core.db.connection import get_db
from core.db.models import AlertRecord, InboxItemRecord
from core.workflow.accuracy import is_workflow_paused
from dashboard.api.routes.content_v2 import router
from pillars.content.studio import composer as cmp
from pillars.content.studio import overview as ov
from pillars.content.studio import results as res
from pillars.content.studio import scripts as scr
from pillars.content.studio.common import POST_WORKFLOW, parse_iso


@pytest.fixture()
def client(db: Session) -> Generator[TestClient, None, None]:
    app = FastAPI()
    app.include_router(router)

    def _db() -> Generator[Session, None, None]:
        yield db

    app.dependency_overrides[get_db] = _db
    with TestClient(app) as c:
        yield c


def test_rejected_twice_auto_pauses_and_blocks(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakePostiz()
    use_postiz(monkeypatch, fake)
    aid = account(db)
    row = draft_for(db, [aid])
    cmp.schedule_post(db, CID, row.id)

    first = cmp.reject(db, CID, row.id, "Too long")
    assert first["rejection_count"] == 1
    assert not is_workflow_paused(db, CID, POST_WORKFLOW)

    # Re-save as draft, re-schedule, and reject a second time
    cmp.save_draft(db, CID, {"account_ids": [aid], "text": "Still too long.", "scheduled_for": future()}, schedule_id=row.id)
    assert cmp.schedule_post(db, CID, row.id)["ok"] is True
    second = cmp.reject(db, CID, row.id, "Still off brand")

    assert second["rejection_count"] == 2
    assert second["pause_triggered"] == "rejected_twice"
    assert is_workflow_paused(db, CID, POST_WORKFLOW) is True
    assert db.query(AlertRecord).filter_by(client_id=CID, kind="content_rejected_twice").count() == 1

    # Twice-rejected item cannot be scheduled again even if re-saved
    cmp.save_draft(db, CID, {"account_ids": [aid], "text": "Retry.", "scheduled_for": future()}, schedule_id=row.id)
    res_sched = cmp.schedule_post(db, CID, row.id)
    assert res_sched["ok"] is False and "rejected twice" in res_sched["issues"][0]

    # Another post is held because content_post is paused
    row2 = draft_for(db, [aid], text="Fresh valid post.")
    cmp.schedule_post(db, CID, row2.id)
    with pytest.raises(ValueError, match="Not posted"):
        cmp.approve_and_publish(db, CID, row2.id)
    assert row2.status == "held" and fake.calls == []

    # Resume clears the workflow pause
    ov.resume_pause_rules(db, CID, reason="Checked rejections")
    assert is_workflow_paused(db, CID, POST_WORKFLOW) is False


def test_negative_comment_threshold_pauses_posting(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    use_postiz(monkeypatch, FakePostiz())
    row = draft_for(db, [account(db)])
    cmp.schedule_post(db, CID, row.id)
    cmp.approve_and_publish(db, CID, row.id)
    sent = parse_iso(row.postiz_payload_json["sent_at"])

    def prov(comments: list[dict[str, Any]]):
        return lambda _r, _a, _res, _cp: {"views": 200, "clicks": 2, "leads": 0, "comments": comments, "origin": "live", "channel_median": 500}

    # 1 negative comment: alert + Inbox item, not paused yet
    res.run_results_reader(db, CID, now=sent + timedelta(hours=49), provider=prov([{"id": "n1", "author": "u1", "text": "This is a scam"}]))
    assert not is_workflow_paused(db, CID, POST_WORKFLOW)

    # 2nd negative comment on a 2nd post reaches threshold (2) -> auto-pauses
    row2 = draft_for(db, [account(db, handle="@h2")])
    cmp.schedule_post(db, CID, row2.id)
    cmp.approve_and_publish(db, CID, row2.id)
    sent2 = parse_iso(row2.postiz_payload_json["sent_at"])
    res.run_results_reader(db, CID, now=sent2 + timedelta(hours=49), provider=prov([{"id": "n2", "author": "u2", "text": "Total waste and garbage"}]))

    assert is_workflow_paused(db, CID, POST_WORKFLOW) is True
    assert db.query(AlertRecord).filter_by(client_id=CID, kind="content_negative_pause").count() == 1


def test_viral_outlier_creates_operator_review_and_unverified_claim_surfaces(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    use_postiz(monkeypatch, FakePostiz())
    t = topic(db)
    d = scr.write_script(db, CID, t["id"], prefer_real=False)
    scr.update_script(db, CID, d.id, hooks=["Guaranteed results in 48 hours."], prefer_real=False)

    # Viral post triggers operator review item
    row = draft_for(db, [account(db)])
    cmp.schedule_post(db, CID, row.id)
    cmp.approve_and_publish(db, CID, row.id)
    sent = parse_iso(row.postiz_payload_json["sent_at"])
    res.run_results_reader(
        db,
        CID,
        now=sent + timedelta(hours=49),
        provider=lambda _r, _a, _res, _cp: {"views": 4000, "clicks": 20, "leads": 2, "comments": [], "origin": "live", "channel_median": 1000},
    )

    reviews = db.query(InboxItemRecord).filter_by(client_id=CID, workflow="content_viral_review", decision="pending").all()
    assert len(reviews) == 1

    status = ov.pause_rules_status(db, CID)
    by_id = {r["id"]: r for r in status["rules"]}
    assert by_id["unverified_claim"]["triggered"] is True and by_id["unverified_claim"]["active_count"] == 1
    assert by_id["viral_outlier"]["triggered"] is True and len(status["pending_reviews"]) == 1

    ov.acknowledge_review(db, CID, reviews[0].id)
    assert ov.pause_rules_status(db, CID)["counts"]["pending_operator_reviews"] == 0


def test_v2_routes_pause_rules_topics_videos_and_telegram_preview(client: TestClient, db: Session, tmp_path: Path) -> None:
    q = f"?client_id={CID}"

    # Create manual topic + write script + build practice video + inspect props
    created_topic = client.post(f"/api/content/topics{q}", json={"title": "Checkout speed tips", "channel": "youtube", "note": "Customer call"}).json()
    assert created_topic["status"] == "picked"

    script = client.post(f"/api/content/scripts{q}", json={"topic_id": created_topic["id"], "channel": "youtube"}).json()
    build = client.post(f"/api/content/videos{q}", json={"draft_id": script["id"], "mode": "ai_voice", "composition": "Vertical916"}).json()
    props = client.get(f"/api/content/videos/{build['id']}/props{q}").json()
    assert props["id"] == build["id"] and props["composition"] == "Vertical916"
    assert client.get(f"/api/content/videos/{build['id']}/file{q}&kind=video").status_code == 404

    health = client.get(f"/api/content/video-service/health{q}").json()
    assert "healthy" in health

    # Draft telegram preview works before pressing Schedule
    acc = client.post(f"/api/content/accounts{q}", json={"platform": "linkedin", "handle": "@humble"}).json()
    draft = client.post(f"/api/content/composer/drafts{q}", json={"account_ids": [acc["id"]], "text": "Root cause first.", "scheduled_for": future()}).json()
    preview = client.get(f"/api/content/schedule/{draft['id']}/telegram-preview{q}").json()
    assert preview["sent"] is False and "Root cause first." in preview["payload"]["text"]

    # Pause rules endpoints
    pr = client.get(f"/api/content/pause-rules{q}").json()
    assert len(pr["rules"]) == 4 and pr["paused"] is False

    # Reject twice via route and resume via route
    client.post(f"/api/content/schedule/{draft['id']}/request-approval{q}")
    client.post(f"/api/content/schedule/{draft['id']}/reject{q}", json={"reason": "First reject"})
    client.put(f"/api/content/composer/drafts/{draft['id']}{q}", json={"account_ids": [acc["id"]], "text": "Edited.", "scheduled_for": future()})
    client.post(f"/api/content/schedule/{draft['id']}/request-approval{q}")
    client.post(f"/api/content/schedule/{draft['id']}/reject{q}", json={"reason": "Second reject"})

    pr2 = client.get(f"/api/content/pause-rules{q}").json()
    assert pr2["paused"] is True and pr2["counts"]["twice_rejected_posts"] == 1

    resumed = client.post(f"/api/content/pause-rules/resume{q}", json={"reason": "Operator cleared"}).json()
    assert resumed["resumed"] is True and resumed["status"]["paused"] is False
