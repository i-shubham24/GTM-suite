"""Monday report: every number equals the database; practice samples never count; history + delivery."""

from __future__ import annotations

from datetime import timedelta

from money_helpers import CID, OTHER, add_deal, team
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from core.db.models import (
    AICallRecord,
    CRMDeal,
    FindRecord,
    InboundLead,
    InboxItemRecord,
    OpportunityRecord,
    PartnerCommission,
    TelegramMessageLog,
    WeeklyReport,
)
from core.money.commissions import record_cash_received
from core.money.common import week_bounds
from core.money.report import build_weekly_report, compute_weekly_metrics, list_reports, send_weekly_report


def _seed_week(db: Session) -> dict:
    label, start, end = week_bounds(None)
    d1 = start + timedelta(days=1)
    a = add_deal(db, company_name="Apex Storefront", stage="Won", deal_value=3000, mrr=500, source_pillar="Pillar 4", at=d1, won_at=d1,
                 amc_renewal_date=end + timedelta(days=10))
    b = add_deal(db, company_name="Bravo Labs", contact_email="ops@bravolabs.io", stage="Won", deal_value=1000, mrr=200, source_pillar="Pillar 1",
                 at=start - timedelta(days=30), won_at=start - timedelta(days=20))
    c = add_deal(db, company_name="Cobalt Health", contact_email="cto@cobalthealth.io", stage="Proposal", deal_value=2000, at=start + timedelta(days=2))
    d = add_deal(db, company_name="Delta Freight", contact_email="it@deltafreight.io", stage="Lead", mrr=100, at=start - timedelta(days=40))
    add_deal(db, company_name="Echo Retail", contact_email="me@echoretail.io", stage="Lost", at=start - timedelta(days=10), stage_changed_at=start + timedelta(days=3))
    s = add_deal(db, company_name="Sample Fake Co", contact_email="x@samplefake.io", stage="Won", deal_value=99999, mrr=9999, origin="sample", at=d1, won_at=d1)
    add_deal(db, cid=OTHER, company_name="Other Client Win", contact_email="a@otherclient.io", stage="Won", deal_value=5555, mrr=55, at=d1, won_at=d1)

    record_cash_received(db, CID, a.id, amount=1500, kind="one_time", received_at=start + timedelta(days=2))
    record_cash_received(db, CID, b.id, amount=200, kind="monthly", period="2020-01", received_at=start - timedelta(days=5))
    record_cash_received(db, CID, s.id, amount=7777, kind="one_time", received_at=start + timedelta(days=2))

    db.add_all([
        AICallRecord(client_id=CID, helper_name="email_writer", ai_mode="real", cost_usd=0.25, created_at=d1),
        AICallRecord(client_id=CID, helper_name="email_writer", ai_mode="real", cost_usd=0.5, created_at=start - timedelta(days=3)),
        AICallRecord(client_id=OTHER, helper_name="email_writer", ai_mode="real", cost_usd=9.0, created_at=d1),
    ])
    db.add_all([
        InboundLead(client_id=CID, contact_email="l1@x1.io", received_at=d1, first_reply_at=d1 + timedelta(minutes=10)),
        InboundLead(client_id=CID, contact_email="l2@x2.io", received_at=d1, first_reply_at=d1 + timedelta(minutes=30)),
        InboundLead(client_id=CID, contact_email="l3@x3.io", received_at=d1),
        InboundLead(client_id=CID, contact_email="s@x4.io", received_at=d1, first_reply_at=d1 + timedelta(minutes=500), origin="sample"),
    ])
    for i, (pillar, origin) in enumerate([("outbound", "live"), ("outbound", "live"), ("jobs", "live"), ("communities", "sample"), ("communities", "sample"), ("communities", "sample")]):
        f = FindRecord(client_id=CID, pillar=pillar, platform="apollo", external_id=f"f{i}", origin=origin, created_at=d1)
        db.add(f)
        db.flush()
        db.add(OpportunityRecord(client_id=CID, find_id=f.id, pillar=pillar, score=8, status="qualified", created_at=d1))
    db.add(InboxItemRecord(client_id=CID, pillar="content", task_key="case_studies", decision="handed_off", origin="live", created_at=d1))
    db.add(InboxItemRecord(client_id=CID, pillar="content", task_key="case_studies", decision="handed_off", origin="sample", created_at=d1))
    db.add_all([
        PartnerCommission(partner_id=_partner_id(db), deal_id=a.id, invoice_amount=500, commission_amount=100, status="Pending"),
        PartnerCommission(partner_id=_partner_id(db), deal_id=a.id, invoice_amount=250, commission_amount=50, status="Ready for Payout"),
        PartnerCommission(partner_id=_partner_id(db), deal_id=a.id, invoice_amount=150, commission_amount=30, status="Paid", paid_at=d1),
        PartnerCommission(partner_id=_partner_id(db), deal_id=s.id, invoice_amount=5000, commission_amount=999, status="Pending"),
    ])
    db.commit()
    return {"label": label, "start": start, "end": end, "a": a, "b": b, "c": c, "d": d}


def _partner_id(db: Session) -> int:
    from core.db.models import PartnerAccount

    p = db.scalars(select(PartnerAccount)).first()
    if p is None:
        p = PartnerAccount(partner_code="RPT1", agency_name="Report Agency", contact_email="r@agency.io", password_hash="x")
        db.add(p)
        db.flush()
    return p.id


def test_report_numbers_equal_database(db: Session) -> None:
    seed = _seed_week(db)
    m = compute_weekly_metrics(db, CID, seed["label"])

    assert m["week"] == seed["label"]
    assert m["new_deals"] == 2  # Apex + Cobalt (sample and other client excluded)
    assert m["wins_count"] == 1 and m["wins"][0]["company"] == "Apex Storefront"
    assert m["one_time_revenue_usd"] == 3000.0
    assert m["mrr_added_usd"] == 500.0
    assert (m["mrr_start_usd"], m["mrr_end_usd"], m["mrr_change_usd"]) == (200.0, 700.0, 500.0)
    assert m["lost_count"] == 1
    assert m["open_deals"] == 2 and m["open_pipeline_usd"] == 2100.0
    stages = {p["stage"]: p for p in m["pipeline_by_stage"]}
    assert stages["Won"]["count"] == 2 and stages["Won"]["one_time_usd"] == 4000.0 and stages["Won"]["mrr_usd"] == 700.0
    assert m["cash_tracked"] is True and m["cash_collected_usd"] == 1500.0
    assert m["ai_spend_usd"] == 0.25
    assert m["first_reply"] == {"leads": 3, "replied": 2, "average_minutes": 20.0, "median_minutes": 20.0}
    assert m["top_pillar_by_revenue"] == {"pillar": "outbound", "revenue_usd": 3500.0}
    assert m["top_pillar_by_qualified_leads"] == {"pillar": "outbound", "leads": 2}
    assert m["qualified_leads_by_pillar"] == {"outbound": 2, "jobs": 1}
    assert m["partner_payouts"] == {"pending_usd": 100.0, "ready_usd": 50.0, "due_usd": 150.0, "paid_usd": 30.0, "paid_this_week_usd": 30.0}
    assert m["amc_renewals_due_count"] == 1 and m["amc_renewals_due"][0]["deal_id"] == seed["a"].id
    # hours saved: 2 live outbound scans x 5 min + 1 job scan x 2 min + 1 live case study x 45 min (samples ignored)
    assert m["hours_saved"]["by_task"] == {"lead_list_building": 0.17, "job_scanning": 0.03, "case_studies": 0.75}
    assert m["hours_saved"]["hours"] == 0.95
    assert m["sample_only"] is False

    # Cross-check two figures with independent SQL.
    won_mrr = db.scalar(
        select(func.sum(CRMDeal.mrr)).where(CRMDeal.entity_id == CID, CRMDeal.stage == "Won", CRMDeal.origin != "sample")
    )
    assert m["mrr_end_usd"] == float(won_mrr)
    open_count = db.scalar(
        select(func.count(CRMDeal.id)).where(
            CRMDeal.entity_id == CID, CRMDeal.origin != "sample", CRMDeal.stage.in_(("Lead", "Replied", "Call Booked", "Proposal"))
        )
    )
    assert m["open_deals"] == open_count


def test_sample_only_is_labelled_and_counts_nothing(db: Session) -> None:
    label, start, _end = week_bounds(None)
    add_deal(db, stage="Won", deal_value=5000, mrr=900, origin="sample", at=start + timedelta(days=1), won_at=start + timedelta(days=1))
    res = build_weekly_report(db, CID, label)
    m = res["metrics"]
    assert m["sample_only"] is True
    assert m["wins_count"] == 0 and m["one_time_revenue_usd"] == 0 and m["mrr_end_usd"] == 0
    assert "Practice sample only" in res["text"]
    assert "\u2014" not in res["text"] and "\u2014" not in res["html"]


def test_history_one_row_per_week_and_delivery_once_per_person(db: Session) -> None:
    team(db)
    seed = _seed_week(db)
    first = send_weekly_report(db, CID, seed["label"], trigger="button")
    db.commit()
    assert {d["name"].split()[0] for d in first["delivered"]} == {"Asha", "Ravi"}  # founder + sales only
    assert all(d["delivered_via"] == "practice_log" for d in first["delivered"])
    again = send_weekly_report(db, CID, seed["label"], trigger="button")
    db.commit()
    assert again["delivered"] == []
    assert db.scalar(select(func.count(WeeklyReport.id)).where(WeeklyReport.client_id == CID)) == 1
    logs = db.scalars(select(TelegramMessageLog).where(TelegramMessageLog.kind == "weekly_report")).all()
    assert len(logs) == 2 and "Monday report" in logs[0].text_preview
    hist = list_reports(db, CID)
    assert hist[0]["week"] == seed["label"] and hist[0]["headline"]["wins"] == 1 and len(hist[0]["sent_to"]) == 2
    assert list_reports(db, OTHER) == []
