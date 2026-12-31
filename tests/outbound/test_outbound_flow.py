"""Comprehensive tests for Sprint 5 Outbound v2 pipeline.

Covers:
1. 100-lead pilot check: 0 unverified emails enter sequence, 0 suppressed contacts sent,
   0 double sends (idempotency verified), unsubscribe enforced 100%, smtplib completely unused.
2. ICP CRUD + Apollo discovery + Gate 1 dedup across pillars + website facts + Email Verifier.
3. 20-sample pilot gate (blocks batch approval & L3 follow-ups until 20 step-1 approvals),
   L3 follow-ups stop automatically on reply or suppression, email_writer <= 110 words + opt-out.
4. Reply Sorter accuracy >= 95% on labelled_replies.jsonl + 100% unsubscribe stop + bounce suppression
   + positive reply L2 draft & CRMDeal creation.
5. Cold Call List: 60s call_prep brief + one-tap call outcome logging (OutcomeRecord + CRMDeal + DealActivity).
6. HTTP route tests on /api/outbound/* including client isolation & validation.
"""

from __future__ import annotations

import json
import smtplib
from collections.abc import Generator
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from core.connectors.factory import resolve_connector
from core.db.connection import get_db
from core.db.models import (
    CRMDeal,
    DealActivity,
    FindRecord,
    InboxItemRecord,
    OpportunityRecord,
    OutcomeRecord,
    SendRecord,
    SuppressionEntry,
)
from core.workflow.accuracy import set_stop_all_sending
from dashboard.api.routes.outbound_v2 import router as outbound_router
from pillars.outbound import mailer
from pillars.outbound.outbound_flow.calls import get_or_generate_call_brief, list_call_queue, log_call_outcome
from pillars.outbound.outbound_flow.campaigns import (
    approve_campaign_email,
    batch_approve_campaign,
    create_campaign,
    enroll_leads_in_campaign,
    get_campaign,
    list_campaign_queue,
    run_campaign_followups,
)
from pillars.outbound.outbound_flow.common import SAMPLE_SIZE
from pillars.outbound.outbound_flow.icp import delete_icp, get_icp, list_icps, save_icp, to_apollo_params
from pillars.outbound.outbound_flow.leads import list_leads, pull_and_verify_leads
from pillars.outbound.outbound_flow.replies import (
    add_suppression,
    classify_reply,
    handle_outbound_reply,
    list_suppression,
)
from pillars.outbound.outbound_flow.sequences import OPT_OUT_RE, validate_email_step

CID = "assignxperts"
OTHER = "humble_solutions"
FIXTURES_DIR = Path(__file__).resolve().parents[2] / "pillars" / "outbound" / "outbound_flow" / "fixtures"


@pytest.fixture()
def http_client(db: Session) -> Generator[TestClient, None, None]:
    app = FastAPI()
    app.include_router(outbound_router)

    def _db() -> Generator[Session, None, None]:
        yield db

    app.dependency_overrides[get_db] = _db
    with TestClient(app) as c:
        yield c


def test_smtplib_completely_unused_and_mailer_safe(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    """Raw SMTP is disabled in pillar4_outbound and smtplib is never touched."""
    def _boom(*_a: Any, **_kw: Any) -> None:
        raise AssertionError("smtplib must never be called!")

    monkeypatch.setattr(smtplib, "SMTP", _boom)
    monkeypatch.setattr(smtplib, "SMTP_SSL", _boom)

    with pytest.raises(RuntimeError, match="Raw SMTP sending is removed"):
        mailer.send_raw_smtp()

    # Check source files in pillars/outbound/outbound_flow and mailer.py do not import smtplib
    flow_dir = Path(__file__).resolve().parents[2] / "pillars" / "outbound" / "outbound_flow"
    for py_file in [*flow_dir.glob("*.py"), Path(__file__).resolve().parents[2] / "pillars" / "outbound" / "mailer.py"]:
        assert "smtplib" not in py_file.read_text(encoding="utf-8")


def test_icp_crud_and_apollo_params(db: Session) -> None:
    icp = save_icp(
        db,
        CID,
        {
            "name": "UK Clinics",
            "industries": ["Healthcare", "Dental"],
            "regions": ["United Kingdom"],
            "titles": ["Head of Operations", "COO"],
            "size_bands": ["51,200", "201,500"],
            "signals": ["multi-clinic", "spreadsheets"],
        },
    )
    assert icp["id"] > 0
    assert icp["apollo_params"]["contact_email_status"] == ["verified"]
    assert "United Kingdom" in icp["apollo_params"]["person_locations"]

    params = to_apollo_params(icp, per_page=50)
    assert params["per_page"] == 50
    assert list_icps(db, CID)[0]["name"] == "UK Clinics"
    assert list_icps(db, OTHER) == []

    updated = save_icp(db, CID, {"titles": ["VP Operations"]}, icp_id=icp["id"])
    assert updated["titles"] == ["VP Operations"]
    assert get_icp(db, CID, icp["id"])["titles"] == ["VP Operations"]

    delete_icp(db, CID, icp["id"])
    assert list_icps(db, CID) == []


def test_apollo_fixture_verification_and_gate1_cross_pillar_dedup(db: Session) -> None:
    # Seed an existing CRMDeal and an existing Community Find on a domain to test Gate 1 cross-pillar dedup
    db.add(
        CRMDeal(
            entity_id=CID,
            source_pillar="Pillar 3",
            company_name="Thames Logistics",
            contact_email="dispatch@thameslogistics.example",
            domain="thameslogistics.example",
            stage="Lead",
        )
    )
    db.add(
        FindRecord(
            client_id=CID,
            pillar="communities",
            platform="reddit",
            external_id="reddit-existing-1",
            url="https://coastalpropertymgmt.example/maintenance",
            title="Coastal Property Management question",
            body="Need help at coastalpropertymgmt.example",
            origin="sample",
        )
    )
    db.flush()

    res = pull_and_verify_leads(db, CID, limit=25)
    assert res["counts"]["found"] == 24
    # apollo_people.jsonl has 4 unverified/accept_all/guessed/invalid (p14..p17)
    assert res["counts"]["dropped_unverified"] == 4
    # Duplicate domain p11 (meridianclinics.example) + cross-pillar deals/finds (thameslogistics, coastalpropertymgmt)
    assert res["counts"]["dedup_skipped"] >= 3

    leads = list_leads(db, CID)["leads"]
    by_email = {l["contact_email"]: l for l in leads}

    # Unverified statuses are NEVER qualified
    for bad_email in ("info@catchall.example", "dev@guessedmail.example", "lia@unverified.example", "ray@bouncemail.example"):
        assert by_email[bad_email]["email_verified"] is False
        assert by_email[bad_email]["status"] == "skipped"

    # Second contact at Meridian Clinics (zoe) is deduped against Maya
    assert by_email["maya@meridianclinics.example"]["status"] == "qualified"
    assert by_email["zoe@meridianclinics.example"]["status"] == "skipped"
    assert by_email["zoe@meridianclinics.example"]["dedup_matched"] is True

    # Cross-pillar dedup matched CRMDeal (Thames) and Communities Find (Coastal)
    assert by_email["tom@thameslogistics.example"]["status"] == "skipped"
    assert by_email["ivy@coastalpropertymgmt.example"]["status"] == "skipped"

    # Trap leads (student club, pixel agency) are skipped
    assert by_email["gus@campusclub.example"]["status"] == "skipped"
    assert by_email["nia@pixelagency.example"]["status"] == "skipped"

    # Re-running pull is idempotent
    res2 = pull_and_verify_leads(db, CID, limit=25)
    assert res2["counts"]["new_finds"] == 0


def test_100_lead_pilot_gate_zero_unverified_suppressed_double_sends(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    """100-lead pilot check:
    - 100 candidate leads: 45 verified ICP fits, 25 unverified/accept_all/guessed/invalid,
      15 pre-suppressed, 10 duplicate company domains, 5 low-score traps = 100 total.
    - 0 unverified emails enter sequence.
    - 0 suppressed contacts sent.
    - 20-sample pilot gate blocks batch approval and L3 follow-ups until 20 step-1 approvals complete.
    - 0 double sends (idempotency verified).
    - Unsubscribe stops sequence 100%.
    - Zero smtplib calls.
    """
    def _no_smtp(*_a: Any, **_kw: Any) -> None:
        raise AssertionError("smtplib must never run")

    monkeypatch.setattr(smtplib, "SMTP", _no_smtp)

    # Pre-suppress 15 contacts
    for i in range(15):
        add_suppression(db, CID, f"sup{i}@suppressed{i}.example", reason="unsubscribe")

    batch: list[dict[str, Any]] = []
    # 45 verified qualified leads across unique domains
    for i in range(45):
        batch.append(
            {
                "id": f"pilot-v-{i}",
                "first_name": f"Alex{i}",
                "name": f"Alex{i} Ops",
                "title": "Head of Operations",
                "email": f"alex{i}@validco{i}.example",
                "email_status": "verified",
                "country": "United States",
                "organization": {
                    "name": f"ValidCo {i} Clinics",
                    "website_url": f"https://validco{i}.example",
                    "primary_domain": f"validco{i}.example",
                    "industry": "Healthcare",
                    "estimated_num_employees": 180,
                    "country": "United States",
                },
                "signals": f"Multi-clinic branch {i} scaling; SOP handoffs in spreadsheets; hiring coordinators",
            }
        )
    # 25 unverified / risky / guessed / invalid / accept_all leads
    bad_statuses = ("unverified", "accept_all", "guessed", "invalid", "risky")
    for i in range(25):
        batch.append(
            {
                "id": f"pilot-bad-{i}",
                "first_name": f"Bad{i}",
                "name": f"Bad{i} User",
                "title": "COO",
                "email": f"bad{i}@badmail{i}.example",
                "email_status": bad_statuses[i % len(bad_statuses)],
                "country": "United Kingdom",
                "organization": {
                    "name": f"BadMail {i} Ltd",
                    "website_url": f"https://badmail{i}.example",
                    "primary_domain": f"badmail{i}.example",
                    "industry": "Logistics",
                    "estimated_num_employees": 220,
                },
                "signals": "Multi-depot dispatch handoffs in spreadsheets",
            }
        )
    # 15 suppressed leads (even with verified email_status!)
    for i in range(15):
        batch.append(
            {
                "id": f"pilot-sup-{i}",
                "first_name": f"Sup{i}",
                "name": f"Sup{i} Lead",
                "title": "Operations Director",
                "email": f"sup{i}@suppressed{i}.example",
                "email_status": "verified",
                "country": "United States",
                "organization": {
                    "name": f"SuppressedCo {i}",
                    "website_url": f"https://suppressed{i}.example",
                    "primary_domain": f"suppressed{i}.example",
                    "industry": "Healthcare",
                    "estimated_num_employees": 150,
                },
                "signals": "Multi-clinic handoffs in spreadsheets",
            }
        )
    # 10 duplicate domain contacts (matching validco0..9)
    for i in range(10):
        batch.append(
            {
                "id": f"pilot-dup-{i}",
                "first_name": f"Dup{i}",
                "name": f"Dup{i} Second",
                "title": "VP Operations",
                "email": f"dup{i}@validco{i}.example",
                "email_status": "verified",
                "country": "United States",
                "organization": {
                    "name": f"ValidCo {i} Clinics",
                    "website_url": f"https://validco{i}.example",
                    "primary_domain": f"validco{i}.example",
                    "industry": "Healthcare",
                    "estimated_num_employees": 180,
                },
                "signals": "Second contact at same domain",
            }
        )
    # 5 low-score traps
    for i in range(5):
        batch.append(
            {
                "id": f"pilot-trap-{i}",
                "first_name": f"Stu{i}",
                "name": f"Stu{i} Club",
                "title": "Student",
                "email": f"stu{i}@club{i}.example",
                "email_status": "verified",
                "country": "United States",
                "organization": {
                    "name": f"Campus Club {i}",
                    "website_url": f"https://club{i}.example",
                    "primary_domain": f"club{i}.example",
                    "industry": "Student club",
                    "estimated_num_employees": 5,
                },
                "signals": "Student homework assignment project",
            }
        )

    assert len(batch) == 100
    disc = pull_and_verify_leads(db, CID, prospects=batch, limit=100)
    assert disc["counts"]["found"] == 100
    assert disc["counts"]["dropped_unverified"] == 25
    assert disc["counts"]["dropped_suppressed"] == 15
    assert disc["counts"]["dedup_skipped"] == 10
    assert disc["counts"]["qualified"] == 45

    camp = create_campaign(db, CID, name="100-Lead Pilot", sending_domain="mail.assignx.example", domain_warmed=True)
    # Enroll all 100 opportunities (including explicitly passing bad/suppressed IDs to prove hard block!)
    all_opp_ids = [o.id for o in db.scalars(select(OpportunityRecord).where(OpportunityRecord.client_id == CID)).all()]
    enrolled = enroll_leads_in_campaign(db, CID, camp["id"], opportunity_ids=all_opp_ids, limit=100)

    assert enrolled["enrolled_count"] == 45
    assert enrolled["blocked_count"] == 55

    queue = list_campaign_queue(db, CID, camp["id"])
    assert len(queue) == 45
    for item in queue:
        assert item["email_verified"] is True
        assert item["automation_level"] == "L2"
        assert item["decision"] == "pending"
        assert item["word_count"] <= 110
        assert OPT_OUT_RE.search(item["body"])
        chk = validate_email_step(CID, item["body"], step=1, source_text=item["body"] + " " + item["personal_fact"], subject=item["subject"])
        assert chk["passed"], chk["violations"]

    # 20-sample pilot gate blocks batch approval and L3 follow-ups before 20 approvals
    with pytest.raises(ValueError, match="Pilot gate active"):
        batch_approve_campaign(db, CID, camp["id"])
    with pytest.raises(ValueError, match="Pilot gate active"):
        run_campaign_followups(db, CID, camp["id"], force_due=True)

    # Approve first 20 samples one by one (L2)
    for idx in range(SAMPLE_SIZE):
        res_app = approve_campaign_email(db, CID, camp["id"], queue[idx]["inbox_id"])
        assert res_app["send_mode"] == "practice"
        assert res_app["decision"] == "handed_off"

    camp_after_20 = get_campaign(db, CID, camp["id"])
    assert camp_after_20["pilot_approved_count"] == 20
    assert camp_after_20["pilot_gate_passed"] is True

    # Idempotency: re-approving the same inbox item NEVER creates a second SendRecord
    sends_before = len(db.scalars(select(SendRecord).where(SendRecord.client_id == CID)).all())
    dup_res = approve_campaign_email(db, CID, camp["id"], queue[0]["inbox_id"])
    assert dup_res["publish_result"].get("duplicate_blocked") is not None
    sends_after = len(db.scalars(select(SendRecord).where(SendRecord.client_id == CID)).all())
    assert sends_after == sends_before == 20

    # Prospect 1 unsubscribes and Prospect 2 replies "interested" BEFORE follow-ups run
    handle_outbound_reply(db, CID, sender_email=queue[1]["contact_email"], reply_text="STOP emailing me, unsubscribe please.")
    handle_outbound_reply(db, CID, sender_email=queue[2]["contact_email"], reply_text="Interested. Can we chat next week?")

    # Now L3 follow-ups run for the 20 step-1-sent prospects:
    # Prospect 1 (unsubscribed) and Prospect 2 (replied) MUST stop automatically!
    fu_res = run_campaign_followups(db, CID, camp["id"], force_due=True)
    assert fu_res["sent_count"] == 18
    assert fu_res["stopped_count"] == 2
    stopped_emails = {s["email"] for s in fu_res["stopped"]}
    assert queue[1]["contact_email"] in stopped_emails
    assert queue[2]["contact_email"] in stopped_emails

    # Verify 0 unverified and 0 suppressed emails appear in SendRecord
    all_sends = db.scalars(select(SendRecord).where(SendRecord.client_id == CID)).all()
    assert len(all_sends) == 38
    sent_inbox_ids = {s.inbox_item_id for s in all_sends}
    sent_emails = {
        db.get(InboxItemRecord, iid).channel_label.lower()
        for iid in sent_inbox_ids
        if iid is not None
    }
    assert all(not e.startswith("bad") for e in sent_emails)
    assert all(not e.startswith("sup") for e in sent_emails)

    # Kill switch blocks any further send
    set_stop_all_sending(db, active=True, reason="Test stop")
    with pytest.raises(ValueError, match="stopped"):
        approve_campaign_email(db, CID, camp["id"], queue[20]["inbox_id"])
    set_stop_all_sending(db, active=False, reason="Resume")


def test_reply_sorter_accuracy_on_labelled_replies_and_routing(db: Session) -> None:
    """Reply sorting >= 95% accuracy on labelled_replies.jsonl + 100% unsubscribe stop + L2 reply draft."""
    rows = [json.loads(line) for line in (FIXTURES_DIR / "labelled_replies.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(rows) >= 40

    correct = 0
    unsub_total = 0
    unsub_caught = 0
    for row in rows:
        expected = row["label"]
        pred = classify_reply(db, CID, row["reply_text"], prefer_real=False)
        if pred["category"] == expected:
            correct += 1
        if expected == "unsubscribe":
            unsub_total += 1
            if pred["category"] == "unsubscribe" and pred["suppress_immediately"] is True:
                unsub_caught += 1

    accuracy = correct / len(rows)
    assert accuracy >= 0.95, f"Reply sorting accuracy {accuracy:.1%} below 95%"
    assert unsub_caught == unsub_total, "Unsubscribe stop must be 100%"

    # Bounce detection adds to SuppressionEntry with reason='bounced'
    b_res = handle_outbound_reply(
        db,
        CID,
        sender_email="bounced.lead@example.org",
        reply_text="550 5.1.1 The email account that you tried to reach does not exist. Undeliverable.",
    )
    assert b_res["category"] == "bounce"
    assert b_res["suppressed"] is True
    assert any(s["email"] == "bounced.lead@example.org" and s["reason"] == "bounced" for s in list_suppression(db, CID))

    # Positive reply creates CRMDeal + L2 Inbox response draft
    p_res = handle_outbound_reply(
        db,
        CID,
        sender_email="buyer@goodfit.example",
        company_name="GoodFit Ops",
        reply_text="Yes, this sounds useful. Can you send more details?",
    )
    assert p_res["category"] == "interested"
    assert p_res["deal_id"] is not None
    assert p_res["inbox_id"] is not None
    inbox_item = db.get(InboxItemRecord, p_res["inbox_id"])
    assert inbox_item is not None
    assert inbox_item.decision == "pending"
    assert inbox_item.automation_level == "L2"


def test_cold_call_list_brief_and_one_tap_outcome_logging(db: Session) -> None:
    pull_and_verify_leads(db, CID, limit=5)
    queue = list_call_queue(db, CID, limit=10)
    assert len(queue) >= 1
    target = queue[0]
    opp_id = target["opportunity_id"]

    brief = get_or_generate_call_brief(db, CID, opp_id, force=True, prefer_real=False)
    assert brief["opener"]
    assert brief["question"]
    assert len(brief["facts"]) >= 1

    # Log 'voicemail' first (no deal created yet)
    vm = log_call_outcome(db, CID, opp_id, outcome="voicemail", notes="Left 20s voicemail")
    assert vm["outcome"] == "voicemail"
    assert vm["call_attempts"] == 1

    # Log 'booked' -> creates CRMDeal at 'Call Booked' + DealActivity + OutcomeRecord(call_booked=True)
    bk = log_call_outcome(db, CID, opp_id, outcome="booked", notes="Booked Thursday demo")
    assert bk["outcome"] == "booked"
    assert bk["deal_id"] is not None
    assert bk["activity_id"] is not None

    deal = db.get(CRMDeal, bk["deal_id"])
    assert deal is not None and deal.stage == "Call Booked"
    act = db.get(DealActivity, bk["activity_id"])
    assert act is not None and act.source == "cold_call"
    out = db.get(OutcomeRecord, bk["outcome_id"])
    assert out is not None and out.call_booked is True


def test_outbound_v2_http_routes_and_client_isolation(http_client: TestClient) -> None:
    # client_id required & validated
    assert http_client.get("/api/outbound/overview").status_code == 400
    assert http_client.get("/api/outbound/overview?client_id=unknown").status_code == 404

    ov = http_client.get(f"/api/outbound/overview?client_id={CID}")
    assert ov.status_code == 200
    assert ov.json()["controls"]["raw_smtp"] is False
    assert ov.json()["controls"]["first_email_level"] == "L2"

    # Create ICP -> Discover leads -> Create campaign -> Enroll -> Approve Step 1
    icp = http_client.post(
        f"/api/outbound/icps?client_id={CID}",
        json={"name": "Ops Leaders", "titles": ["Head of Operations", "COO"], "regions": ["United States"]},
    )
    assert icp.status_code == 200
    icp_id = icp.json()["id"]

    disc = http_client.post(f"/api/outbound/leads/discover?client_id={CID}", json={"icp_id": icp_id, "limit": 10})
    assert disc.status_code == 200
    assert disc.json()["counts"]["qualified"] >= 1

    camp = http_client.post(
        f"/api/outbound/campaigns?client_id={CID}",
        json={"name": "HTTP Pilot", "sending_domain": "mail.assignx.example", "domain_warmed": True},
    )
    assert camp.status_code == 200
    cid_camp = camp.json()["id"]

    enr = http_client.post(f"/api/outbound/campaigns/{cid_camp}/enroll?client_id={CID}", json={"limit": 5})
    assert enr.status_code == 200
    assert enr.json()["enrolled_count"] >= 1
    inbox_id = enr.json()["enrolled"][0]["inbox_id"]

    # Client isolation: OTHER client cannot see CID's ICP, campaign, or approve CID's item
    assert http_client.get(f"/api/outbound/icps?client_id={OTHER}").json()["icps"] == []
    assert http_client.get(f"/api/outbound/campaigns?client_id={OTHER}").json()["campaigns"] == []
    assert http_client.post(f"/api/outbound/campaigns/{cid_camp}/approve/{inbox_id}?client_id={OTHER}", json={}).status_code == 404

    app = http_client.post(f"/api/outbound/campaigns/{cid_camp}/approve/{inbox_id}?client_id={CID}", json={})
    assert app.status_code == 200
    assert app.json()["send_mode"] == "practice"

    # Reply classify + Call outcome over HTTP
    rep = http_client.post(
        f"/api/outbound/replies/classify?client_id={CID}",
        json={"sender_email": "optout@test.example", "reply_text": "Remove me from this list"},
    )
    assert rep.status_code == 200
    assert rep.json()["suppressed"] is True

    calls = http_client.get(f"/api/outbound/calls?client_id={CID}").json()["calls"]
    assert len(calls) >= 1
    opp_id = calls[0]["opportunity_id"]
    call_res = http_client.post(
        f"/api/outbound/calls/{opp_id}/outcome?client_id={CID}",
        json={"outcome": "connected", "notes": "Spoke with ops lead"},
    )
    assert call_res.status_code == 200
    assert call_res.json()["outcome"] == "connected"


def test_real_connector_resolution_when_instantly_configured(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify resolve_connector switches to InstantlyRealConnector when mode=real and healthy (with mocked HTTP)."""
    from core.connectors.real.outbound import InstantlyRealConnector
    from core.db.models import ConnectionRecord

    monkeypatch.setenv("INSTANTLY_API_KEY", "test-instantly-key")
    from datetime import datetime, timezone

    conn_row = db.scalars(
        select(ConnectionRecord).where(
            ConnectionRecord.client_id == CID,
            ConnectionRecord.service == "instantly",
        )
    ).first()
    if conn_row is None:
        conn_row = ConnectionRecord(
            client_id=CID,
            service="instantly",
            display_name="Instantly",
            category="delivery",
        )
        db.add(conn_row)
    conn_row.mode = "real"
    conn_row.health_status = "healthy"
    conn_row.last_live_ok_at = datetime.now(timezone.utc)
    db.flush()

    resolved = resolve_connector(db, CID, "instantly")
    assert isinstance(resolved, InstantlyRealConnector)
