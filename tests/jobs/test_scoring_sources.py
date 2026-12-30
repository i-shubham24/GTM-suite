"""Job trap scoring, source labelling, dedupe and Upwork/Fiverr alert ingest."""

from __future__ import annotations

from jobs_helpers import CID, OTHER, alert_messages, scanned
from sqlalchemy.orm import Session

from core.db.models import FindRecord, OpportunityRecord

TRAPS = [
    ("Payments Operations Specialist (Full-time W2 Payroll Role)", "Handle daily payment reconciliation and ACH settlement spreadsheets.", "employment"),
    ("Data entry clerk for product spreadsheets", "Copy rows into a sheet.", "clerical"),
    ("Unpaid internship: build our website", "Great for your portfolio.", "unpaid"),
    ("Write my university assignment on web design", "2000 words please.", "student"),
    ("Call center agents needed", "Inbound support night shift.", "clerical"),
    ("Volunteer web designer for charity", "Help our charity.", "unpaid"),
]


def test_prefilter_catches_traps_and_rescues_contract_roles() -> None:
    from pillar1_listings.jobs_flow.scoring import prefilter

    for title, body, cat in TRAPS:
        r = prefilter(title, body)
        assert r.is_trap and r.category == cat, (title, r)
    assert not prefilter("Contract: Shopify maintenance retainer", "Contract role, open to external agency. Full-time hours for 3 months.").is_trap
    assert not prefilter("Multi-branch clinic needs task assignment tool", "SLA tracking for branch SOP tasks.").is_trap
    assert prefilter("Fix CSS", "small fix", budget_max=20, budget_type="fixed").category == "tiny_budget"


def test_traps_score_at_most_3_and_good_fits_reach_the_list(db: Session) -> None:
    from pillar1_listings.jobs_flow.scoring import score_job

    for title, body, _ in TRAPS:
        assert score_job(db, CID, {"title": title, "body": body}, prefer_real=False).score <= 3
    good = score_job(db, CID, {
        "title": "Shopify checkout speed fix and monthly maintenance",
        "body": "Our US Shopify store checkout is slow on mobile. Need someone to fix speed then maintain monthly.",
        "budget_min": 800, "budget_max": 1500, "budget_type": "fixed", "client_region": "United States",
        "client_payment_verified": True, "client_hires": 6,
    }, prefer_real=False)
    assert good.score >= 8 and good.budget_band == "1k_5k"
    assert any("target region" in r for r in good.reasons)


def test_signals_lower_risky_clients() -> None:
    from pillar1_listings.jobs_flow.scoring import job_signals

    s = job_signals({"budget_type": "hourly", "budget_max": 8, "client_region": "Mars", "client_payment_verified": False}, ["US"])
    assert s.adjust == -2 and len(s.red_flags) == 3


def test_scan_labels_platforms_honestly_dedupes_and_keeps_bad_fit_rejection(db: Session) -> None:
    out = scanned(db)
    assert out["status"] == "completed" and out["counts"]["freelancer_mode"] == "practice"
    finds = db.query(FindRecord).filter_by(client_id=CID, pillar="jobs").all()
    assert finds and all(f.origin == "sample" for f in finds)
    assert {f.platform for f in finds} <= {"freelancer", "job_board"}
    assert all(f.raw_json["platform_label"] != "Upwork" for f in finds)
    # Labelled practice set: every bad fit (expected <= 3) must be skipped, every great fit (>= 8) qualified.
    import json
    from pillar1_listings.jobs_flow.sources import JOBS_FIXTURE

    labels = {r["external_id"]: r["expected_score"] for r in map(json.loads, JOBS_FIXTURE.read_text(encoding="utf-8").splitlines()) if r["target_client"] == CID}
    bad = good = bad_ok = good_ok = 0
    for f in finds:
        opp = db.query(OpportunityRecord).filter_by(find_id=f.id).one()
        if labels[f.external_id] <= 3:
            bad += 1
            bad_ok += opp.score <= 3 and opp.status == "skipped"
        elif labels[f.external_id] >= 8:
            good += 1
            good_ok += opp.status in ("qualified", "in_inbox")
    assert bad and bad_ok / bad >= 0.95
    assert good and good_ok == good
    again = scanned(db)
    assert again["counts"]["new_finds"] == 0 and again["counts"]["duplicates"] >= len(finds)
    # client isolation: the AssignX fixture job never lands in Humble's list
    assert not db.query(FindRecord).filter_by(client_id=CID, external_id="fl-90015").first()


def test_upwork_and_fiverr_alert_ingest_creates_finds_and_dedupes(db: Session) -> None:
    from pillar1_listings.jobs_flow.sources import ingest_alert_messages

    out = ingest_alert_messages(db, CID, alert_messages(), prefer_real_ai=False)
    db.commit()
    c = out["counts"]
    assert c["emails"] == 3 and c["job_emails"] == 2 and c["ignored_emails"] == 1
    assert c["upwork"] == 3 and c["fiverr"] == 1 and c["new_finds"] == 4
    finds = {f.title: f for f in db.query(FindRecord).filter_by(client_id=CID, pillar="jobs").all()}
    up = next(f for t, f in finds.items() if t.startswith("Shopify Plus"))
    assert up.platform == "upwork" and up.origin == "live" and up.url.startswith("https://www.upwork.com/jobs/~")
    assert up.raw_json["source"] == "upwork_alert_email" and up.raw_json["budget_label"]
    trap = next(f for t, f in finds.items() if t.startswith("Payments Operations"))
    assert db.query(OpportunityRecord).filter_by(find_id=trap.id).one().score <= 3
    fv = next(f for f in finds.values() if f.platform == "fiverr")
    assert fv.raw_json["client_region"] == "Canada"
    again = ingest_alert_messages(db, CID, alert_messages(), prefer_real_ai=False)
    assert again["counts"]["new_finds"] == 0 and again["counts"]["duplicates"] == 4
    assert ingest_alert_messages(db, OTHER, alert_messages()[:1], prefer_real_ai=False)["counts"]["new_finds"] == 3


def test_paused_workflow_skips_scan(db: Session) -> None:
    from core.workflow.accuracy import set_workflow_pause

    set_workflow_pause(db, client_id=CID, workflow="jobs_find_check", paused=True)
    assert scanned(db)["status"] == "skipped"
