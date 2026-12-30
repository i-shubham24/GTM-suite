"""Results reader: viral and negative-comment alerts, honest stats, learning."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest
from ct_helpers import CID, FakePostiz, account, draft_for, topic, use_postiz
from sqlalchemy.orm import Session

from core.db.models import AlertRecord, InboxItemRecord, OutcomeRecord
from pillar2_content.studio import composer as cmp
from pillar2_content.studio import results as res
from pillar2_content.studio import scripts as scr
from pillar2_content.studio.common import parse_iso


def _sent_post(db: Session, monkeypatch: pytest.MonkeyPatch, **extra: Any):
    use_postiz(monkeypatch, FakePostiz())
    row = draft_for(db, [account(db)], **extra)
    cmp.schedule_post(db, CID, row.id)
    cmp.approve_and_publish(db, CID, row.id)
    assert row.status == "sent"
    return row


def _provider(views: int, median: int, comments: list[dict[str, Any]] | None = None):
    def p(row, aid, result, checkpoint):
        return {"views": views, "clicks": 5, "leads": 1, "comments": comments or [], "origin": "live", "channel_median": median}

    return p


def test_nothing_due_before_48h(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    row = _sent_post(db, monkeypatch)
    sent = parse_iso(row.postiz_payload_json["sent_at"])
    assert res.due_checkpoints(row, sent + timedelta(hours=47)) == []
    assert res.due_checkpoints(row, sent + timedelta(hours=49)) == ["48h"]
    assert res.due_checkpoints(row, sent + timedelta(days=8)) == ["48h", "7d"]


def test_viral_alert_over_3x_median_and_topic_learns(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    t = topic(db)
    d = scr.write_script(db, CID, t["id"], prefer_real=False)
    row = _sent_post(db, monkeypatch, source_draft_id=d.id)
    sent = parse_iso(row.postiz_payload_json["sent_at"])
    out = res.run_results_reader(db, CID, now=sent + timedelta(hours=49), provider=_provider(3500, 1000))
    assert out["checked"][0]["measured"] == 1
    alerts = db.query(AlertRecord).filter_by(client_id=CID, kind="content_viral").all()
    assert len(alerts) == 1 and "3.5x" in alerts[0].message
    assert row.views_48h == 3500
    assert db.query(OutcomeRecord).filter_by(client_id=CID).count() == 1
    from core.db.models import ContentTrend

    trend = db.get(ContentTrend, t["id"])
    assert trend.metadata_json["learned_bonus"] > 0 and trend.metadata_json["performance"]
    assert scr.get_script(db, CID, d.id).checks_passed_json["hook_results"][0]["views"] == 3500
    # not viral at 2.9x
    row2 = _sent_post(db, monkeypatch)
    res.run_results_reader(db, CID, now=parse_iso(row2.postiz_payload_json["sent_at"]) + timedelta(hours=49), provider=_provider(2900, 1000))
    assert db.query(AlertRecord).filter_by(client_id=CID, kind="content_viral").count() == 1


def test_negative_comment_alert_with_suggested_reply(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    row = _sent_post(db, monkeypatch)
    comments = [{"id": "c1", "author": "a", "text": "Great tip, thanks"}, {"id": "c2", "author": "b", "text": "This is a scam and a waste of time"}]
    when = parse_iso(row.postiz_payload_json["sent_at"]) + timedelta(hours=49)
    res.run_results_reader(db, CID, now=when, provider=_provider(100, 1000, comments))
    assert db.query(AlertRecord).filter_by(client_id=CID, kind="content_negative").count() == 1
    items = db.query(InboxItemRecord).filter_by(client_id=CID, workflow="content_comment_reply").all()
    assert len(items) == 1 and items[0].decision == "pending" and items[0].draft_text
    assert "\u2014" not in items[0].draft_text
    # rerun at 7d does not duplicate the comment alert
    res.run_results_reader(db, CID, now=when + timedelta(days=6), provider=_provider(100, 1000, comments))
    assert db.query(InboxItemRecord).filter_by(client_id=CID, workflow="content_comment_reply").count() == 1


def test_real_post_without_stats_source_is_skipped_not_invented(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    row = _sent_post(db, monkeypatch)
    when = parse_iso(row.postiz_payload_json["sent_at"]) + timedelta(hours=49)
    out = res.run_results_reader(db, CID, now=when)  # default provider: no YouTube key, LinkedIn has no stats source
    assert out["checked"][0]["measured"] == 0 and out["warnings"]
    assert row.views_48h == 0


def test_practice_handed_off_posts_get_sample_results(db: Session) -> None:
    row = draft_for(db, [account(db)])
    cmp.schedule_post(db, CID, row.id)
    cmp.approve_and_publish(db, CID, row.id)
    assert row.status == "handed_off"
    when = parse_iso(row.postiz_payload_json["handed_off_at"]) + timedelta(hours=49)
    res.run_results_reader(db, CID, now=when)
    r = next(iter(row.postiz_payload_json["results"].values()))["48h"]
    assert r["origin"] == "sample" and r["views"] > 0
    assert db.query(AlertRecord).filter_by(client_id=CID, kind="content_negative").count() == 1  # practice comment fixture
