"""Composer: per-platform limits, schedule -> approval -> Postiz send only on confirmation, kill switch, idempotency."""

from __future__ import annotations

import pytest
from ct_helpers import CID, OTHER, FakePostiz, account, draft_for, future, use_postiz
from sqlalchemy.orm import Session

from core.connectors.base import ConnectorSendResult
from core.db.models import InboxItemRecord, SendRecord
from core.workflow.accuracy import set_stop_all_sending
from pillars.content.studio import composer as cmp
from pillars.content.studio.posts import check_limits, split_thread


def test_char_limits_per_platform(db: Session) -> None:
    x = account(db, "x")
    li = account(db, "linkedin")
    long_text = "a" * 281
    c = cmp.normalize({"account_ids": [x, li], "text": long_text, "scheduled_for": future()})
    v = cmp.validate(db, CID, c)
    assert not v["ok"] and any("X" in i and "281/280" in i for i in v["issues"])
    assert not any("LinkedIn" in i for i in v["issues"])
    # a per-platform variant for X fixes it
    c = cmp.normalize({"account_ids": [x, li], "text": long_text, "variants": {"x": "Short version for X."}, "scheduled_for": future()})
    assert cmp.validate(db, CID, c)["ok"]
    # thread blocks are checked per block on X
    c = cmp.normalize({"account_ids": [x], "text": "Short.", "thread": ["b" * 300], "scheduled_for": future()})
    assert any("thread block 2" in i for i in cmp.validate(db, CID, c)["issues"])
    # tags count toward the limit
    c = cmp.normalize({"account_ids": [x], "text": "c" * 275, "tags": ["shopify"], "scheduled_for": future()})
    assert not cmp.validate(db, CID, c)["ok"]


def test_written_post_helpers() -> None:
    parts = split_thread(" ".join(["This is one sentence that is fairly long."] * 20))
    assert len(parts) > 1 and all(len(p) <= 280 for p in parts)
    assert check_limits("linkedin", ["x" * 3001])["over"] == [0]
    assert not check_limits("instagram", ["slide"] * 11, kind="carousel")["ok"]


def test_schedule_creates_one_approval_and_never_posts(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakePostiz()
    use_postiz(monkeypatch, fake)
    row = draft_for(db, [account(db)])
    assert row.status == "draft"
    out = cmp.schedule_post(db, CID, row.id)
    assert out["ok"] and out["schedule"]["status"] == "awaiting_approval"
    item = db.get(InboxItemRecord, row.approval_id)
    assert item.decision == "pending" and item.pillar == "content" and item.automation_level == "L2"
    assert out["telegram"]["delivered_via"] == "practice_log"
    assert "ct." in str(out["telegram_payload"]["reply_markup"])
    assert "content?tab=composer" in out["telegram_payload"]["text"]
    assert fake.calls == []  # nothing posted before approval


def test_sent_only_when_postiz_confirms_with_urls(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakePostiz()
    use_postiz(monkeypatch, fake)
    a1, a2 = account(db, "linkedin"), account(db, "x", handle="@hx")
    row = draft_for(db, [a1, a2], tags=["ops"], thread=["Second part."])
    cmp.schedule_post(db, CID, row.id)
    res = cmp.approve_and_publish(db, CID, row.id)
    assert res["schedule"]["status"] == "sent"
    assert len(fake.calls) == 2 and fake.calls[1]["thread"] == ["Second part."]
    item = db.get(InboxItemRecord, row.approval_id)
    assert item.decision == "sent" and item.send_mode == "api"
    sends = db.query(SendRecord).filter_by(inbox_item_id=item.id).all()
    assert len(sends) == 2 and all(s.live_url.startswith("https://") and s.idempotency_key for s in sends)


def test_confirmed_without_url_is_scheduled_not_sent(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakePostiz([ConnectorSendResult(service="postiz", send_mode="api", confirmed=True, external_id="pz-1", live_url="")])
    use_postiz(monkeypatch, fake)
    a = account(db)
    row = draft_for(db, [a])
    cmp.schedule_post(db, CID, row.id)
    out = cmp.approve_and_publish(db, CID, row.id)
    assert out["schedule"]["status"] == "scheduled"
    assert db.get(InboxItemRecord, row.approval_id).decision == "approved"
    # the live link arrives later -> now it is sent
    after = cmp.confirm_live_url(db, CID, row.id, a, "https://www.linkedin.com/feed/update/urn:li:share:9", source="postiz")
    assert after["status"] == "sent"


def test_practice_postiz_is_handed_off_honestly(db: Session) -> None:
    row = draft_for(db, [account(db)])
    cmp.schedule_post(db, CID, row.id)
    out = cmp.approve_and_publish(db, CID, row.id)  # real resolve_connector -> practice stand-in
    assert out["connector_mode"] == "practice"
    assert out["schedule"]["status"] == "handed_off"
    item = db.get(InboxItemRecord, row.approval_id)
    assert item.decision == "handed_off" and item.send_mode == "practice" and item.published_at is None


def test_kill_switch_blocks_posting(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakePostiz()
    use_postiz(monkeypatch, fake)
    row = draft_for(db, [account(db)])
    cmp.schedule_post(db, CID, row.id)
    set_stop_all_sending(db, active=True, reason="test", set_by="test")
    with pytest.raises(ValueError, match="Not posted"):
        cmp.approve_and_publish(db, CID, row.id)
    assert fake.calls == [] and db.query(SendRecord).count() == 0
    assert row.status == "held"
    set_stop_all_sending(db, active=False, set_by="test")
    assert cmp.approve_and_publish(db, CID, row.id)["schedule"]["status"] == "sent"


def test_idempotent_retry_only_resends_failed_accounts(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakePostiz([
        ConnectorSendResult(service="postiz", send_mode="api", confirmed=True, external_id="ok1", live_url="https://x.com/a/status/1"),
        ConnectorSendResult(service="postiz", send_mode="not_sent", confirmed=False, error="timeout"),
    ])
    use_postiz(monkeypatch, fake)
    a1, a2 = account(db, "x", handle="@a"), account(db, "linkedin", handle="@b")
    row = draft_for(db, [a1, a2])
    cmp.schedule_post(db, CID, row.id)
    assert cmp.approve_and_publish(db, CID, row.id)["schedule"]["status"] == "partly_failed"
    assert len(fake.calls) == 2
    out = cmp.approve_and_publish(db, CID, row.id)  # retry
    assert len(fake.calls) == 3 and fake.calls[2]["platform"] == "linkedin"
    assert out["schedule"]["status"] == "sent"
    assert out["schedule"]["accounts_result"][str(a1)]["duplicate_blocked"] is True
    with pytest.raises(ValueError):
        cmp.approve_and_publish(db, CID, row.id)  # double tap after sent
    assert len(fake.calls) == 3


def test_reject_stops_and_saves_reason(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakePostiz()
    use_postiz(monkeypatch, fake)
    row = draft_for(db, [account(db)])
    cmp.schedule_post(db, CID, row.id)
    out = cmp.reject(db, CID, row.id, "Off brand tone")
    assert out["status"] == "rejected" and out["reason"] == "Off brand tone"
    assert db.get(InboxItemRecord, row.approval_id).decision == "rejected"
    with pytest.raises(ValueError):
        cmp.approve_and_publish(db, CID, row.id)
    assert fake.calls == []


def test_video_platform_needs_publishable_video_and_claims_block(db: Session) -> None:
    yt = account(db, "youtube")
    row = draft_for(db, [yt])
    out = cmp.schedule_post(db, CID, row.id)
    assert not out["ok"] and any("needs a video" in i for i in out["issues"])
    row2 = draft_for(db, [account(db)], text="Guaranteed results or your money back.")
    out2 = cmp.schedule_post(db, CID, row2.id)
    assert not out2["ok"] and any("Unverified claim" in i for i in out2["issues"])


def test_other_clients_accounts_are_rejected(db: Session) -> None:
    theirs = account(db, "linkedin", cid=OTHER)
    c = cmp.normalize({"account_ids": [theirs], "text": "Hello there.", "scheduled_for": future()})
    v = cmp.validate(db, CID, c)
    assert not v["ok"] and any("not one of this client's" in i for i in v["issues"])
    assert theirs not in {a["id"] for a in cmp.list_accounts(db, CID)}
