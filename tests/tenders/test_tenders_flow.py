"""Govt Tenders flow: pull + dedupe, Tender Reader + vault, AI fallback rules, Bid / Skip, submit, reminders, results."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy.orm import Session
from tenders_helpers import CID, NOW, OTHER, find_id, pulled, seed_vault

from core.db.models import FindRecord, InboxItemRecord, OpportunityRecord, SendRecord, TelegramMessageLog


def test_pull_dedupes_by_bid_number_and_labels_samples(db: Session) -> None:
    seed_vault(db)
    first = pulled(db)
    c = first["counts"]
    assert first["status"] == "completed" and c["gem_mode"] == "practice" and c["cppp_mode"] == "practice"
    # The CPPP GeM page lists GEM/2026/B/7154021 again: stored once. The server-rack bid is outside the keywords.
    assert c["duplicates"] == 1 and c["filtered_out"] == 1 and c["new_bids"] == 6
    rows = db.query(FindRecord).filter_by(client_id=CID, pillar="tenders").all()
    assert len({r.external_id for r in rows}) == len(rows) == 6
    assert all(r.origin == "sample" and r.raw_json.get("sample_data") for r in rows)
    assert db.query(FindRecord).filter_by(external_id="GEM/2026/B/7154021").count() == 1
    again = pulled(db)
    assert again["counts"]["new_bids"] == 0 and again["counts"]["duplicates"] == 7


def test_real_deadline_and_fields_with_page_quotes(db: Session) -> None:
    seed_vault(db)
    pulled(db)
    f = db.get(FindRecord, find_id(db, "GEM/2026/B/7154021"))
    fields = f.raw_json["fields"]
    assert fields["bid_number"]["value"] == "GEM/2026/B/7154021" and fields["bid_number"]["source"] == "regex"
    assert fields["bid_end_datetime"]["value"] == "2027-01-09T15:00:00" and fields["bid_end_datetime"]["page"] == 1
    assert fields["min_avg_turnover_inr"]["value"] == 1_000_000 and fields["min_avg_turnover_inr"]["page"] == 2
    assert "Turnover" in fields["min_avg_turnover_inr"]["snippet"]
    assert f.raw_json["deadline_ist"].startswith("2027-01-09T15:00:00")


def test_vault_pass_fail_unknown_never_guesses(db: Session) -> None:
    seed_vault(db, msme=False)
    pulled(db)
    rules = lambda bid: {r["rule"]: r["status"] for r in db.get(FindRecord, find_id(db, bid)).raw_json["vault_match"]["rules"]}  # noqa: E731
    good = rules("GEM/2026/B/7154021")
    assert good["turnover"] == "pass" and good["experience"] == "pass" and good["deadline"] == "pass"
    assert good["emd"] == "unknown"  # we never recorded the EMD we can pay
    assert good["oem_authorization"] == "unknown"  # the bid does not say
    big = rules("GEM/2026/B/7181260")
    assert big["turnover"] == "fail" and big["experience"] == "fail" and big["oem_authorization"] == "fail"
    nothing = rules("GEM/2026/B/7193377")
    assert nothing["turnover"] == "unknown"  # no turnover line in the bid
    closed = rules("GEM/2026/B/7140552")
    assert closed["deadline"] == "fail"
    big_raw = db.get(FindRecord, find_id(db, "GEM/2026/B/7181260")).raw_json
    assert big_raw["suggestion"] == "no_bid"
    closed_opp = db.query(OpportunityRecord).filter_by(find_id=find_id(db, "GEM/2026/B/7140552")).one()
    assert closed_opp.status == "skipped" and closed_opp.score == 1


def test_empty_vault_gives_unknown_not_fail(db: Session) -> None:
    pulled(db)
    raw = db.get(FindRecord, find_id(db, "GEM/2026/B/7154021")).raw_json
    st = {r["rule"]: r["status"] for r in raw["vault_match"]["rules"]}
    assert st["turnover"] == "unknown" and st["experience"] == "unknown"
    assert raw["suggestion"] == "check"


class _FakeRunner:
    def __init__(self, out: dict[str, Any], mode: str = "real") -> None:
        self.out, self.mode, self.calls = out, mode, 0

    def run_with_meta(self, name: str, payload: dict[str, Any], **_: Any) -> tuple[dict[str, Any], str, list[str]]:
        self.calls += 1
        assert name == "tender_reader"
        return self.out, self.mode, []


def test_regex_hits_never_overridden_by_ai(db: Session) -> None:
    from pillar4_outbound.tenders_flow.reader import ai_fallback, hit_dict
    from pillar4_outbound.tenders_flow.sources import load_practice_bids
    from pillar4_outbound.tender_pdf import parse_tender_text

    pages = load_practice_bids(CID, NOW)[0]["document_pages"]
    fields = parse_tender_text(pages)
    found = {n: hit_dict(getattr(fields, n)) for n in fields.found_fields()}
    runner = _FakeRunner({"bid_number": "GEM/2099/B/1111111", "deadline": "2099-01-01 10:00", "checks": [
        {"field": "min_avg_turnover_inr", "value": 1, "quote": "Bid End Date/Time"},
        {"field": "bid_end_datetime", "value": "2099-01-01T10:00:00", "quote": "Bid End Date/Time"},
    ]})
    filled, mode, _ = ai_fallback(db, CID, pages, found, prefer_real=True, runner=runner)
    assert filled == {} and runner.calls == 0  # every field was read by regex: the helper is not even asked
    found.pop("pre_bid_datetime")  # one field missing -> the helper is asked, but may only fill that one
    runner.out["checks"].append({"field": "pre_bid_datetime", "value": "2027-01-03T11:00:00", "quote": "Pre-Bid Date and Time 03-01-2027 11:00:00"})
    filled, mode, _ = ai_fallback(db, CID, pages, found, prefer_real=True, runner=runner)
    assert mode == "real" and runner.calls == 1
    assert set(filled) == {"pre_bid_datetime"} and filled["pre_bid_datetime"]["source"] == "ai"
    # End to end: a full read keeps the regex bid number and deadline even with a "real" helper.
    seed_vault(db)
    pulled(db)
    f = db.get(FindRecord, find_id(db, "GEM/2026/B/7154021"))
    from pillar4_outbound.tenders_flow.reader import read_and_check

    read_and_check(db, CID, f, now=NOW, prefer_real_ai=True, runner=runner)
    fields_now = db.get(FindRecord, f.id).raw_json["fields"]
    assert fields_now["bid_number"]["value"] == "GEM/2026/B/7154021" and fields_now["bid_number"]["source"] == "regex"
    assert fields_now["bid_end_datetime"]["value"] == "2027-01-09T15:00:00"


def test_ai_fills_only_missing_fields_with_a_real_quote(db: Session) -> None:
    from pillar4_outbound.tenders_flow.reader import ai_fallback

    pages = ["Tender notice\nLast day to apply is 20-01-2027 at 3 PM sharp\nWork: website upkeep"]
    runner = _FakeRunner({"bid_number": "GEM/2026/B/9999999", "deadline": "2027-01-20T15:00:00", "deadline_quote": "Last day to apply is 20-01-2027", "checks": [
        {"field": "estimated_value_inr", "value": 500000, "quote": "Estimated value 5 lakh"},
    ]})
    filled, _mode, warnings = ai_fallback(db, CID, pages, {}, prefer_real=True, runner=runner)
    assert filled["bid_end_datetime"]["value"] == "2027-01-20T15:00:00" and filled["bid_end_datetime"]["source"] == "ai"
    assert "bid_number" not in filled  # the number is not in the text: dropped, never guessed
    assert "estimated_value_inr" not in filled
    assert any("dropped" in w for w in warnings)
    practice = _FakeRunner({"deadline": "2027-01-20T15:00:00", "deadline_quote": "Last day to apply is 20-01-2027"}, mode="practice")
    assert ai_fallback(db, CID, pages, {}, prefer_real=True, runner=practice)[0] == {}


def test_bid_skip_flow_and_manual_submit(db: Session) -> None:
    from pillar4_outbound.tenders_flow import decisions as d

    seed_vault(db)
    pulled(db)
    fid = find_id(db, "GEM/2026/B/7154021")
    item = db.query(InboxItemRecord).filter_by(client_id=CID, pillar="tenders", source_ref="gem_portal:GEM/2026/B/7154021").one()
    assert item.decision == "pending" and item.assignee == "ops_inbound" and item.send_mode == "not_sent" and item.automation_level == "L2"
    with pytest.raises(ValueError):
        d.mark_submitted(db, CID, fid, "GEM-REF-1")  # Bid first
    res = d.decide_bid(db, CID, fid, by="ops")
    pack = res["bid_pack"]
    assert res["status"] == "approved" and pack["checklist"] and pack["technical_outline"] and pack["price_sheet"]
    assert all(r["unit_price_inr"] is None for r in pack["price_sheet"])  # never invents a price
    assert any(m["required"] == "Bidder Turnover" and m["status"] == "have" for m in pack["mapped_documents"])
    assert "\u2014" not in res["bid_pack_text"]
    assert db.query(SendRecord).filter_by(client_id=CID).count() == 0  # Bid never submits
    sub = d.mark_submitted(db, CID, fid, "GEM/2026/B/7154021/SELLER/88", by="ops", our_price_inr=1_650_000)
    assert sub["send_mode"] == "manual" and sub["status"] == "sent"
    send = db.query(SendRecord).filter_by(client_id=CID).one()
    assert send.send_mode == "manual" and send.external_message_id.endswith("/88") and send.idempotency_key == f"tenders:{item.id}:manual"
    assert d.mark_submitted(db, CID, fid, "GEM/2026/B/7154021/SELLER/88")["duplicate"] is True
    with pytest.raises(ValueError):
        d.mark_submitted(db, CID, fid, "OTHER-REF")
    # Skip needs a reason.
    other = find_id(db, "GEM/2026/B/7162388")
    with pytest.raises(ValueError):
        d.skip_bid(db, CID, other, "")
    sk = d.skip_bid(db, CID, other, "Deadline too close", by="ops")
    assert sk["status"] == "rejected" and sk["reason"] == "Deadline too close"


def test_results_and_pricing_intel(db: Session) -> None:
    from pillar4_outbound.tenders_flow import decisions as d

    seed_vault(db)
    pulled(db)
    fid = find_id(db, "GEM/2026/B/7154021")
    with pytest.raises(ValueError):
        d.record_result(db, CID, fid, result="lost", l1_price_inr=1)
    d.decide_bid(db, CID, fid)
    d.mark_submitted(db, CID, fid, "REF-7154021", our_price_inr=1_100_000)
    out = d.record_result(db, CID, fid, result="lost", l1_price_inr=1_000_000, winner="Acme Infotech", our_rank=2)
    assert out["status"] == "lost" and out["result"]["gap_pct"] == 10.0
    intel = d.pricing_intel(db, CID)
    assert intel["total"]["lost"] == 1 and intel["total"]["avg_gap_pct"] == 10.0
    assert intel["by_category"][0]["category"].startswith("Custom Bid for Services")
    assert d.pricing_intel(db, OTHER)["total"]["results"] == 0


def test_reminders_t7_t3_t1_idempotent_and_overdue(db: Session) -> None:
    from pillar4_outbound.tenders_flow.reminders import run_reminders

    seed_vault(db)
    pulled(db)
    fid = find_id(db, "GEM/2026/B/7154021")  # closes 9 Jan 2027 15:00 IST
    msgs = lambda: db.query(TelegramMessageLog).filter(TelegramMessageLog.item_ref.like(f"tender:{fid}:%")).all()  # noqa: E731
    run_reminders(db, CID, now=NOW)
    assert msgs() == []  # 9 days left: nothing yet
    t7 = NOW + timedelta(days=2, hours=10)  # inside 7 days
    run_reminders(db, CID, now=t7)
    run_reminders(db, CID, now=t7 + timedelta(hours=2))
    assert [m.item_ref for m in msgs()] == [f"tender:{fid}:T-7"]
    run_reminders(db, CID, now=NOW + timedelta(days=6, hours=10))
    run_reminders(db, CID, now=NOW + timedelta(days=8, hours=10))
    run_reminders(db, CID, now=NOW + timedelta(days=8, hours=11))
    refs = [m.item_ref.split(":")[-1] for m in msgs()]
    assert refs == ["T-7", "T-3", "T-1"]
    assert all(m.delivered_via in ("practice_log", "no_chat") for m in msgs())  # never a live send in tests
    # The 2-day bid was first seen inside the window: only the nearest reminder is sent.
    short = find_id(db, "GEM/2026/B/7193377")
    short_refs = [m.item_ref for m in db.query(TelegramMessageLog).filter(TelegramMessageLog.item_ref.like(f"tender:{short}:T-%")).all()]
    assert short_refs == [f"tender:{short}:T-3"]
    # Past the deadline without a submission: overdue, flagged once.
    late = NOW + timedelta(days=10)
    run_reminders(db, CID, now=late)
    out = run_reminders(db, CID, now=late + timedelta(hours=1))
    assert "GEM/2026/B/7154021" in out["overdue"]
    assert sum(1 for m in msgs() if m.item_ref.endswith(":overdue")) == 1


def test_tick_pulls_at_slots_and_respects_active_pillars(db: Session) -> None:
    from pillar4_outbound.tenders_flow.reminders import run_tenders_tick

    first = run_tenders_tick(db, CID, NOW)  # 09:30 IST: the 08:00 slot has started
    assert first["pull"] and first["pull"]["counts"]["new_bids"] == 6
    again = run_tenders_tick(db, CID, NOW + timedelta(hours=1))
    assert again["pull"] is None
    evening = run_tenders_tick(db, CID, NOW + timedelta(hours=9))  # 18:30 IST
    assert evening["pull"] is not None
    off = run_tenders_tick(db, OTHER, NOW)
    assert off["status"] == "skipped"
    with pytest.raises(PermissionError):
        pulled(db, OTHER)


def test_client_isolation(db: Session) -> None:
    from pillar4_outbound.tenders_flow import decisions as d

    seed_vault(db)
    pulled(db)
    fid = find_id(db, "GEM/2026/B/7154021")
    with pytest.raises(KeyError):
        d.bid_parts(db, OTHER, fid)
    assert d.list_bids(db, OTHER) == []


def test_attach_text_rereads_and_vault_recheck(db: Session) -> None:
    from pillar4_outbound.tenders_flow.reader import add_vault_document, recheck_all, reread
    from pillar4_outbound.tenders_flow.sources import add_manual_bid

    res = add_manual_bid(db, CID, {"bid_number": "gem/2026/b/7000001", "title": "Portal AMC", "deadline": "2027-01-20 15:00"}, now=NOW)
    f = db.get(FindRecord, res["find_id"])
    assert f.external_id == "GEM/2026/B/7000001" and f.origin == "manual" and f.raw_json["read_status"] == "listing_only"
    assert f.raw_json["fields"]["bid_end_datetime"]["source"] == "listing"
    text = "--- Page 1 ---\nBid Number: GEM/2026/B/7000001\nBid End Date/Time 21-01-2027 15:00:00\n--- Page 2 ---\nMinimum Average Annual Turnover of the bidder (For 3 Years) 30 Lakh (s)\n"
    out = reread(db, CID, f.id, text=text, now=NOW)
    f = db.get(FindRecord, f.id)
    assert f.raw_json["read_status"] == "read" and f.raw_json["fields"]["min_avg_turnover_inr"]["value"] == 3_000_000
    assert f.raw_json["deadline_ist"].startswith("2027-01-21T15:00")
    assert any("different end dates" in w for w in out["warnings"])
    rule = lambda: {r["rule"]: r["status"] for r in db.get(FindRecord, f.id).raw_json["vault_match"]["rules"]}["turnover"]  # noqa: E731
    assert rule() == "unknown"
    add_vault_document(db, CID, {"doc_type": "turnover", "label": "CA turnover certificate", "turnover_inr": 5_000_000})
    assert recheck_all(db, CID, now=NOW) >= 1
    assert rule() == "pass"
