"""Capture + bookmarklet token, manual round, weekly digest + topics, Telegram payloads, metrics."""

from __future__ import annotations

from datetime import timedelta

import pytest
from cq_helpers import CID, OTHER, drafted_reply
from sqlalchemy.orm import Session

from core.db.models import (
    ContentQuestion,
    FindRecord,
    OpportunityRecord,
    SubstackDigest,
)
from pillars.communities.communities import capture as cap
from pillars.communities.communities import digest as dig
from pillars.communities.communities import manual_round as mr
from pillars.communities.communities import metrics as met
from pillars.communities.communities import replies as rep
from pillars.communities.communities import telegram_flow as tg
from pillars.communities.communities import tracker as trk
from pillars.communities.communities.common import utcnow
from pillars.communities.communities.watchlists import create_target, rotate_capture_token

FB_TEXT = (
    "Anyone know a reliable team for website maintenance? Our WooCommerce site keeps crashing every weekend "
    "and our current freelancer stopped answering. We need someone on a monthly retainer."
)


def test_capture_pasted_text_from_facebook_group(db: Session) -> None:
    tgt = create_target(db, CID, {"platform": "facebook", "name": "Ecommerce Owners India", "url": "https://facebook.com/groups/ecomindia"})
    res = cap.capture_thread(db, CID, text=FB_TEXT, platform="facebook", target_id=tgt.id, captured_by="priya", prefer_real=False)
    assert res["platform"] == "facebook" and res["inbox_id"] and res["score"] >= 7
    find = db.get(FindRecord, res["find_id"])
    assert find.origin == "manual" and find.raw_json["captured_by"] == "priya" and find.raw_json["community"] == "Ecommerce Owners India"
    again = cap.capture_thread(db, CID, text=FB_TEXT, platform="facebook", prefer_real=False)
    assert again["duplicate"] is True and again["find_id"] == res["find_id"]


def test_capture_url_draws_even_low_score_with_warning(db: Session) -> None:
    res = cap.capture_thread(db, CID, url="https://www.reddit.com/r/webdev/comments/abc123/x/", text="useEffect infinite loop, why does my component re-render?", prefer_real=False)
    assert res["score"] <= 3 and res["trap"] == "coding_help"
    assert res["inbox_id"] is not None  # a person picked it, so it is drafted
    assert "trap" in res["message"].lower()


def test_capture_needs_something(db: Session) -> None:
    with pytest.raises(ValueError):
        cap.capture_thread(db, CID)


def test_capture_token_roundtrip_and_rotation(db: Session) -> None:
    token = cap.make_capture_token(db, CID, "priya")
    assert cap.verify_capture_token(db, token) == (CID, "priya")
    with pytest.raises(PermissionError):
        cap.verify_capture_token(db, token[:-2] + "xx")
    rotate_capture_token(db, CID)
    with pytest.raises(PermissionError):
        cap.verify_capture_token(db, token)
    js = cap.bookmarklet_js("https://gtm.example.test", cap.make_capture_token(db, CID, "priya"))
    assert js.startswith("javascript:(function(){")
    assert "https://gtm.example.test/api/communities/capture/bookmarklet" in js
    assert "getSelection" in js and "location.href" in js


def test_manual_round_and_mark_checked(db: Session) -> None:
    fb = create_target(db, CID, {"platform": "facebook", "name": "FB Owners"})
    create_target(db, CID, {"platform": "reddit", "name": "shopify"})  # searchable, not in the round
    lg = create_target(db, CID, {"platform": "linkedin_group", "name": "SaaS Founders", "cadence": "weekly"})
    rnd = mr.manual_round(db, CID)
    assert rnd["total"] == 2 and rnd["due_count"] == 2
    cap.capture_thread(db, CID, text=FB_TEXT, platform="facebook", target_id=fb.id, prefer_real=False)
    mr.mark_checked(db, CID, fb.id, by="priya")
    rnd = mr.manual_round(db, CID)
    fb_row = next(i for i in rnd["items"] if i["id"] == fb.id)
    assert fb_row["checked_today"] and not fb_row["due"] and fb_row["captured_today"] == 1
    assert rnd["captured_today"] == 1
    assert next(i for i in rnd["items"] if i["id"] == lg.id)["manual"] is True
    with pytest.raises(KeyError):
        mr.mark_checked(db, OTHER, fb.id)


def _posted_with_reply(db: Session) -> None:
    item = drafted_reply(db)
    rep.mark_posted(db, CID, item.id, "https://www.reddit.com/r/shopify/comments/1h8x2k/need_a_dev/m9q1x0/", posted_by="aarav", now=utcnow() - timedelta(hours=25))
    trk.run_tracker(db, CID)
    db.commit()


def test_digest_from_posted_answers_and_topics(db: Session) -> None:
    empty = dig.build_weekly_digest(db, CID)
    assert empty["items"] == [] and "nothing to compile" in empty["message"]
    _posted_with_reply(db)
    out = dig.build_weekly_digest(db, CID)
    assert out["publish_mode"] == "manual" and out["digest_id"]
    assert "Need a dev to fix my Shopify checkout" in out["markdown"]
    assert "\u2014" not in out["markdown"]
    assert out["items"][0]["got_replies"] is True
    row = db.get(SubstackDigest, out["digest_id"])
    assert row.status == "draft" and row.entity_id == CID
    topics = dig.push_top_questions(db, CID)
    assert topics["count"] >= 1
    assert db.query(ContentQuestion).filter_by(entity_id=CID).count() == topics["count"]
    assert dig.push_top_questions(db, CID)["count"] == 0  # deduped by opportunity


def test_telegram_approval_payload_is_signed(db: Session) -> None:
    from core.integrations.telegram_bot import verify_callback

    item = drafted_reply(db)
    secret = "unit-test-secret-1234567890"
    msg = tg.approval_message(db, CID, item.id, secret=secret, chat_id=42)
    payload = msg["payload"]
    assert msg["practice_secret"] is False and payload["chat_id"] == 42
    buttons = [b for row in payload["reply_markup"]["inline_keyboard"] for b in row]
    labels = [b["text"] for b in buttons]
    assert any("Approve" in x for x in labels) and any("Fix" in x for x in labels) and any("Skip" in x for x in labels)
    approve = next(b for b in buttons if "Approve" in b["text"])
    ver = verify_callback(approve["callback_data"], secret, chat_id=42)
    assert ver.valid and ver.action == "approve" and ver.item_id == f"cm.{item.id}"
    assert not verify_callback(approve["callback_data"], secret, chat_id=43).valid  # bound to the chat


def test_telegram_approve_then_mark_posted_then_fix(db: Session) -> None:
    from core.integrations.telegram_bot import sign_callback

    item = drafted_reply(db)
    secret = "unit-test-secret-1234567890"
    out = tg.handle_callback(db, sign_callback("approve", f"cm.{item.id}", secret, chat_id=7), secret=secret, chat_id=7)
    assert out["ok"]
    text = out["payload"]["text"]
    assert "<pre>" in text and "Post it yourself" in text
    rows = out["payload"]["reply_markup"]["inline_keyboard"]
    assert rows[0][0]["url"] == "https://reddit.com/r/shopify/comments/1h8x2k/"
    assert db.get(OpportunityRecord, item.opportunity_id).status == "approved"
    mp = tg.handle_callback(db, rows[-1][0]["callback_data"], secret=secret, chat_id=7)
    assert mp["payload"]["reply_markup"]["force_reply"] is True
    prompt = mp["payload"]["text"]
    assert f"#cmp{item.id}" in prompt
    bad = tg.handle_text_reply(db, "not a link", prompt, secret=secret)
    assert bad["ok"] is False
    done = tg.handle_text_reply(db, "https://www.reddit.com/r/shopify/comments/1h8x2k/x/q1w2e3/", prompt, secret=secret, actor="telegram:aarav")
    assert done["ok"] and done["result"]["send_mode"] == "manual"
    assert db.get(OpportunityRecord, item.opportunity_id).status == "sent"


def test_telegram_fix_redrafts_and_skip(db: Session) -> None:
    from core.integrations.telegram_bot import sign_callback

    item = drafted_reply(db)
    secret = "unit-test-secret-1234567890"
    fix = tg.handle_callback(db, sign_callback("fix", f"cm.{item.id}", secret), secret=secret)
    redo = tg.handle_text_reply(db, "Make it shorter", fix["payload"]["text"], secret=secret)
    assert redo["ok"] and redo["payload"]["reply_markup"]["inline_keyboard"]
    skip = tg.handle_callback(db, sign_callback("skip", f"cm.{item.id}", secret), secret=secret)
    assert skip["ok"] and db.get(OpportunityRecord, item.opportunity_id).status == "rejected"
    forged = tg.handle_callback(db, sign_callback("approve", f"cm.{item.id}", "another-secret-0987654321"), secret=secret)
    assert forged["ok"] is False


def test_telegram_practice_secret_when_not_configured(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TELEGRAM_CALLBACK_SECRET", raising=False)
    item = drafted_reply(db)
    assert tg.approval_message(db, CID, item.id)["practice_secret"] is True


def test_metrics_per_client_and_teammate(db: Session) -> None:
    _posted_with_reply(db)
    trk.convert_to_deal(db, CID, opportunity_id=db.query(OpportunityRecord).filter_by(client_id=CID, status="replied").one().id)
    m = met.communities_metrics(db, CID)
    assert m["threads_found"] >= 1 and m["qualified"] >= 1 and 0 < m["pct_qualified"] <= 1
    assert m["replies_posted"] == 1 and m["conversations"] == 1 and m["reply_to_conversation_rate"] == 1.0
    assert m["deals"] == 1 and m["conversation_to_deal_rate"] == 1.0
    assert m["per_teammate"] == [{"teammate": "aarav", "posted": 1, "conversations": 1, "deals": 1, "conversation_rate": 1.0}]
    other = met.communities_metrics(db, OTHER)
    assert other["threads_found"] == 0 and other["replies_posted"] == 0
    board = met.board_counts(db, CID)
    assert board["send"]["count"] == 1 and board["track"]["new_replies"] == 1
