"""Reply validators, manual posting flow (manual Send), tracker at 24 h / 72 h, convert to deal."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest
from cq_helpers import CID, OTHER, drafted_reply
from sqlalchemy.orm import Session

from core.db.models import (
    CRMDeal,
    InboxItemRecord,
    OpportunityRecord,
    OutcomeRecord,
    SendRecord,
)
from pillars.communities.communities import replies as rep
from pillars.communities.communities import tracker as trk
from pillars.communities.communities.common import utcnow

GOOD = (
    "Slow mobile checkout with a high LCP usually comes from app embeds loading before the payment step. "
    "First, open the theme editor and list every app embed added in the last month. Second, defer the scripts "
    "that do not touch checkout. Third, test Apple Pay in an incognito window with embeds off. "
    "Which apps did you install recently?"
)


def test_validator_blocks_links_unless_asked() -> None:
    no_ask = rep.validate_reply(client_id=CID, text=GOOD + " See https://some-tool.io/guide", platform="reddit", title="Checkout is slow", body="It takes 6 seconds")
    assert not no_ask.passed
    assert any(v["code"] == "link_policy" for v in no_ask.violations)
    clean = rep.validate_reply(client_id=CID, text=GOOD, platform="reddit", title="Checkout is slow", body="It takes 6 seconds")
    assert not any(v["code"] == "link_policy" for v in clean.violations)


def test_link_allowed_when_thread_asks_but_must_be_neutral() -> None:
    asked = rep.validate_reply(client_id=CID, text=GOOD + " https://web.dev/lcp", platform="reddit", title="Which tool do you recommend to measure LCP?", body="Share a link please")
    assert not any(v["message"].startswith("No links unless") for v in asked.violations)


def test_validator_pitch_price_and_platform_word_limit() -> None:
    pitch = rep.validate_reply(client_id=CID, text=GOOD + " DM me and our agency can do it for $500.", platform="reddit", title="t", body="b")
    codes = {v["code"] for v in pitch.violations}
    assert "community_pitch" in codes and "price" in codes
    long = rep.validate_reply(client_id=CID, text=" ".join(["word"] * 100), platform="discord", title="t", body="b")
    assert any(v["code"] == "platform_word_limit" for v in long.violations)


def test_em_dash_is_flagged() -> None:
    res = rep.validate_reply(client_id=CID, text=GOOD.replace(". First", " \u2014 first"), platform="reddit", title="t", body="b")
    assert any(v["code"] == "em_dash" for v in res.violations)


def test_style_per_platform() -> None:
    assert rep.style_for("reddit")["tone"] == "peer_casual"
    assert rep.style_for("linkedin")["tone"] == "structured_professional"
    assert rep.style_for("quora")["tone"] == "structured_answer"
    assert rep.style_for("indiehackers")["tone"] == "founder_to_founder"
    assert all(s["max_words"] <= 180 for s in rep.PLATFORM_STYLE.values())


def test_reply_never_auto_sent_even_at_l3(db: Session) -> None:
    from core.workflow.accuracy import set_level

    set_level(db, client_id=CID, task_key="community_scanning", level="L3", threshold=0.05)
    item = drafted_reply(db)
    assert item.decision == "pending" and item.send_mode == "not_sent"
    assert db.query(SendRecord).filter_by(client_id=CID).count() == 0


def test_copy_payload_and_manual_post_flow(db: Session) -> None:
    item = drafted_reply(db)
    cp = rep.copy_payload(db, CID, item.id, copied_by="aarav")
    assert cp["thread_url"] == "https://reddit.com/r/shopify/comments/1h8x2k/"
    assert cp["send_mode"] == "manual" and cp["platform_label"] == "Reddit"
    assert cp["posting_steps"] and cp["reply_text"]
    # Wrong platform and the bare thread link are refused.
    with pytest.raises(ValueError):
        rep.mark_posted(db, CID, item.id, "https://www.linkedin.com/feed/update/urn:li:activity:1/")
    with pytest.raises(ValueError):
        rep.mark_posted(db, CID, item.id, "https://reddit.com/r/shopify/comments/1h8x2k/")
    live = "https://www.reddit.com/r/shopify/comments/1h8x2k/need_a_dev/m9q1x0/"
    out = rep.mark_posted(db, CID, item.id, live, posted_by="aarav")
    db.commit()
    send = db.get(SendRecord, out["send_id"])
    assert send.send_mode == "manual" and send.live_url == live and send.pillar == "communities"
    opp = db.get(OpportunityRecord, item.opportunity_id)
    assert opp.status == "sent"
    db.refresh(item)
    assert item.decision == "sent" and item.send_mode == "manual"
    tracker = db.get(OutcomeRecord, out["tracker_id"])
    assert tracker.metadata_json["kind"] == "community_tracker" and tracker.metadata_json["posted_by"] == "aarav"
    again = rep.mark_posted(db, CID, item.id, live)
    assert again["duplicate"] is True
    assert db.query(SendRecord).filter_by(client_id=CID).count() == 1


def test_client_isolation_on_replies(db: Session) -> None:
    item = drafted_reply(db)
    with pytest.raises(KeyError):
        rep.copy_payload(db, OTHER, item.id)
    with pytest.raises(KeyError):
        rep.mark_posted(db, OTHER, item.id, "https://reddit.com/r/shopify/comments/1h8x2k/x/abc123/")


def test_redraft_with_note_keeps_versions(db: Session) -> None:
    from core.db.models import DraftRecord

    item = drafted_reply(db)
    again = rep.draft_for_opportunity(db, CID, item.opportunity_id, note="Shorter, mention Apple Pay first")
    assert again.id == item.id
    draft = db.get(DraftRecord, again.draft_id)
    assert len(draft.versions_json) == 2 and draft.checks_passed_json["fix_note"].startswith("Shorter")


def _post(db: Session) -> tuple[InboxItemRecord, dict[str, Any]]:
    item = drafted_reply(db)
    posted_at = utcnow() - timedelta(hours=25)
    out = rep.mark_posted(db, CID, item.id, "https://www.reddit.com/r/shopify/comments/1h8x2k/need_a_dev/m9q1x0/", posted_by="aarav", now=posted_at)
    db.commit()
    return item, out


def test_tracker_detects_new_reply_from_fixture(db: Session) -> None:
    item, out = _post(db)
    res = trk.run_tracker(db, CID)
    assert res["counts"]["checked"] == 1 and res["counts"]["new_replies"] == 1 and res["counts"]["inbox_items"] == 1
    opp = db.get(OpportunityRecord, item.opportunity_id)
    assert opp.status == "replied"
    notes = db.query(InboxItemRecord).filter_by(client_id=CID, workflow="communities_reply_tracker").all()
    assert len(notes) == 1 and "replied to you on Reddit" in notes[0].title
    # 72 h check is not due yet; nothing new.
    res2 = trk.run_tracker(db, CID)
    assert res2["counts"]["checked"] == 0
    # Forced 72 h check picks up only the second (new) reply.
    res3 = trk.run_tracker(db, CID, force=True)
    assert res3["counts"]["new_replies"] == 1
    tracked = trk.list_tracked(db, CID)[0]
    assert len(tracked["new_replies"]) == 2 and tracked["replied"] is True and tracked["next_check"] is None


def test_tracker_marks_linkedin_check_by_hand_when_live(db: Session) -> None:
    from pillars.communities.communities.capture import capture_thread

    res = capture_thread(db, CID, url="https://www.linkedin.com/posts/x_y-activity-7281234567890000001-Ab", text="Looking for a white label dev partner for our agency overflow", prefer_real=False)
    rep.mark_posted(db, CID, res["inbox_id"], "https://www.linkedin.com/feed/update/urn:li:activity:7281234567890000001?commentUrn=1", now=utcnow() - timedelta(hours=30))
    out = trk.run_tracker(db, CID)
    assert out["counts"]["check_by_hand"] == 1 and out["counts"]["new_replies"] == 0
    assert trk.list_tracked(db, CID)[0]["check_by_hand"] is True


def test_tracker_hn_real_api_mocked(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    from pillars.communities.communities.capture import capture_thread

    class _Resp:
        status_code = 200

        def json(self) -> dict[str, Any]:
            return {"id": 555, "children": [{"id": 556, "author": "pg_fan", "text": "<p>Good point, can you share more?</p>"}]}

    class _Client:
        def __init__(self, *a: Any, **k: Any) -> None: ...

        def __enter__(self) -> _Client:
            return self

        def __exit__(self, *a: object) -> None: ...

        def get(self, url: str, **k: Any) -> _Resp:
            assert url.endswith("/items/555")
            return _Resp()

    monkeypatch.setattr(trk, "HttpClient", _Client)
    res = capture_thread(db, CID, url="https://news.ycombinator.com/item?id=777", text="Ask HN: who do you hire for website maintenance? We need a retainer.", prefer_real=False)
    rep.mark_posted(db, CID, res["inbox_id"], "https://news.ycombinator.com/item?id=555", now=utcnow() - timedelta(hours=25))
    out = trk.run_tracker(db, CID)
    assert out["counts"]["new_replies"] == 1
    assert trk.list_tracked(db, CID)[0]["new_replies"][0]["author"] == "pg_fan"


def test_convert_to_deal_once(db: Session) -> None:
    _item, out = _post(db)
    trk.run_tracker(db, CID)
    d1 = trk.convert_to_deal(db, CID, tracker_id=out["tracker_id"], notes="Wants Apple Pay fixed")
    db.commit()
    deal = db.get(CRMDeal, d1["deal_id"])
    assert deal.entity_id == CID and deal.stage == "Replied" and deal.contact_name == "u/checkout_woes"
    assert "[communities]" in deal.notes and "reddit.com" in deal.notes
    d2 = trk.convert_to_deal(db, CID, tracker_id=out["tracker_id"])
    assert d2["duplicate"] is True and d2["deal_id"] == d1["deal_id"]
    with pytest.raises(KeyError):
        trk.convert_to_deal(db, OTHER, tracker_id=out["tracker_id"])
