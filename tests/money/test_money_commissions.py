"""20% partner commission ledger: created once on win, monthly rows, status moves, scoping, payout reminder."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from money_helpers import CID, OTHER, add_deal, partner, team
from sqlalchemy import select
from sqlalchemy.orm import Session

from core.crm.service import update_deal_stage
from core.db.models import PartnerCommission, TelegramMessageLog
from core.money.commissions import (
    commission_ledger,
    mark_commission_cash_received,
    run_monthly_commissions,
    send_payout_reminders,
    set_commission_status,
)
from core.money.common import month_label, utcnow
from core.partners.service import get_scoped_partner_dashboard


def _rows(db: Session, deal_id: int) -> list[PartnerCommission]:
    return list(db.scalars(select(PartnerCommission).where(PartnerCommission.deal_id == deal_id).order_by(PartnerCommission.id)).all())


def test_commission_created_once_at_20_percent_for_won_partner_deal(db: Session) -> None:
    p = partner(db)
    deal = add_deal(db, company_name="Partner Win", stage="Proposal", deal_value=4000, mrr=600, partner_id=p.id)
    update_deal_stage(db, deal.id, stage="Won")
    rows = _rows(db, deal.id)
    assert [(r.invoice_type, r.period, r.invoice_amount, r.commission_amount, r.status) for r in rows] == [
        ("One-Time", "one-time", 4000.0, 800.0, "Pending"),
        ("Monthly AMC", month_label(utcnow()), 600.0, 120.0, "Pending"),
    ]
    assert all(r.commission_rate == pytest.approx(0.20) for r in rows)
    # Re-running (win hook again, daily sweep) never doubles.
    update_deal_stage(db, deal.id, stage="Won")
    run_monthly_commissions(db, CID)
    db.commit()
    assert len(_rows(db, deal.id)) == 2


def test_monthly_rows_each_period_once_and_custom_rate(db: Session) -> None:
    p = partner(db, code="AGENCY15", email="b@agency15.io", rate=0.15)
    won = datetime(2026, 10, 5, tzinfo=timezone.utc)
    deal = add_deal(db, company_name="Monthly Only", stage="Won", mrr=1000, partner_id=p.id, at=won, won_at=won)
    no_partner = add_deal(db, company_name="Direct Win", contact_email="x@direct.io", stage="Won", deal_value=900, mrr=90, at=won, won_at=won)
    for when in (datetime(2026, 11, 2, tzinfo=timezone.utc), datetime(2026, 12, 1, tzinfo=timezone.utc), datetime(2026, 12, 20, tzinfo=timezone.utc)):
        run_monthly_commissions(db, CID, now=when)
    db.commit()
    periods = [(r.period, r.commission_amount) for r in _rows(db, deal.id)]
    assert periods == [("2026-10", 150.0), ("2026-11", 150.0), ("2026-12", 150.0)]
    assert _rows(db, no_partner.id) == []


def test_status_transitions_cash_then_paid(db: Session) -> None:
    p = partner(db)
    deal = add_deal(db, stage="Proposal", deal_value=1000, partner_id=p.id)
    update_deal_stage(db, deal.id, stage="Won")
    row = _rows(db, deal.id)[0]
    with pytest.raises(ValueError, match="cash"):
        set_commission_status(db, CID, row.id, "Paid")
    res = mark_commission_cash_received(db, CID, row.id)
    assert res["commission"]["status"] == "Ready for Payout" and res["amount_usd"] == 1000.0
    with pytest.raises(ValueError):
        mark_commission_cash_received(db, CID, row.id)
    paid = set_commission_status(db, CID, row.id, "Paid")
    assert paid["status"] == "Paid" and paid["paid_at"]
    with pytest.raises(ValueError):
        set_commission_status(db, CID, row.id, "Pending")
    # Another client cannot touch it.
    with pytest.raises(KeyError):
        set_commission_status(db, OTHER, row.id, "Paid")
    ledger = commission_ledger(db, CID)
    assert ledger["totals"] == {"pending_usd": 0.0, "ready_usd": 0.0, "due_usd": 0.0, "paid_usd": 200.0}
    assert commission_ledger(db, OTHER)["rows"] == []


def test_partner_portal_shows_only_own_rows(db: Session) -> None:
    p1 = partner(db, code="ONE", email="one@agency.io")
    p2 = partner(db, code="TWO", email="two@agency.io")
    d1 = add_deal(db, company_name="P1 Deal", stage="Proposal", deal_value=1000, partner_id=p1.id)
    d2 = add_deal(db, company_name="P2 Deal", contact_email="z@p2deal.io", stage="Proposal", deal_value=2000, partner_id=p2.id)
    update_deal_stage(db, d1.id, stage="Won")
    update_deal_stage(db, d2.id, stage="Won")
    view = get_scoped_partner_dashboard(db, p1)
    assert {c["deal_id"] for c in view["commissions"]} == {d1.id}
    assert view["commissions"][0]["period"] == "one-time"
    assert view["totals"]["pending_usd"] == 200.0


def test_payout_reminder_to_ops_once_per_month(db: Session) -> None:
    team(db)
    p = partner(db)
    deal = add_deal(db, stage="Proposal", deal_value=1000, partner_id=p.id)
    update_deal_stage(db, deal.id, stage="Won")
    mark_commission_cash_received(db, CID, _rows(db, deal.id)[0].id)
    sent = send_payout_reminders(db, CID, "2027-01")
    assert len(sent) == 1 and sent[0].delivered_via == "practice_log"
    assert "Ready to pay: $200.00" in sent[0].text_preview and "Agency AGENCY1" in sent[0].text_preview
    assert send_payout_reminders(db, CID, "2027-01") == []
    users = db.scalars(select(TelegramMessageLog).where(TelegramMessageLog.kind == "payout_reminder")).all()
    assert len(users) == 1
