"""20% partner commission ledger (Sprint 9, L3 with a person marking cash and payouts).

- When a partner deal is marked won: one row for the one-time value and one row for the first month of
  the monthly value, at the partner's rate (default 20%). Every later month adds one monthly row.
- Idempotent: one row per deal + invoice type + period ("one-time" or "YYYY-MM"). Re-running never doubles.
- Status: Pending -> Ready for Payout (when the cash is marked received) -> Paid.
- Ops gets a payout reminder on the 1st of the month (per-person Telegram; practice: logged in Activity).
- Partners see only their own rows in the Partner Portal (``core.partners.service.get_scoped_partner_dashboard``).
"""

from __future__ import annotations

import html
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.crm.activity import log_activity
from core.db.models import CRMDeal, DealActivity, PartnerAccount, PartnerCommission, TelegramMessageLog
from core.models.scope import require_client_id, scoped_select, verify_client_record
from core.money.common import (
    aware,
    client_deals,
    get_rules,
    iso,
    money,
    month_label,
    recipients_for_roles,
    utcnow,
    won_time,
)

ONE_TIME = "One-Time"
MONTHLY = "Monthly AMC"
STATUSES: tuple[str, ...] = ("Pending", "Ready for Payout", "Paid")
ALLOWED_MOVES: dict[str, set[str]] = {
    "Pending": {"Ready for Payout"},
    "Ready for Payout": {"Paid", "Pending"},
    "Paid": set(),
}


def commission_rate_for(db: Session, deal: CRMDeal) -> float:
    if float(deal.commission_rate or 0) > 0:
        return float(deal.commission_rate)
    partner = db.get(PartnerAccount, deal.partner_id) if deal.partner_id else None
    if partner is not None and float(partner.commission_rate or 0) > 0:
        return float(partner.commission_rate)
    return float(get_rules(db, deal.entity_id)["default_commission_rate"])


def _existing(db: Session, deal_id: int, invoice_type: str, period: str) -> PartnerCommission | None:
    return db.scalars(
        select(PartnerCommission).where(
            PartnerCommission.deal_id == deal_id,
            PartnerCommission.invoice_type == invoice_type,
            PartnerCommission.period == period,
        )
    ).first()


def _add_row(db: Session, deal: CRMDeal, invoice_type: str, period: str, amount: float, rate: float, note: str) -> PartnerCommission:
    row = PartnerCommission(
        partner_id=int(deal.partner_id),
        deal_id=deal.id,
        invoice_type=invoice_type,
        invoice_amount=money(amount),
        commission_rate=rate,
        commission_amount=money(float(amount) * rate),
        status="Pending",
        period=period,
        notes=note,
    )
    db.add(row)
    db.flush()
    return row


def ensure_commissions_for_deal(db: Session, client_id: str, deal: CRMDeal, *, period: str | None = None) -> list[PartnerCommission]:
    """Create the missing commission rows for a won partner deal. Returns only the rows created now."""
    cid = require_client_id(client_id)
    if deal.entity_id != cid or deal.stage != "Won" or not deal.partner_id:
        return []
    rate = commission_rate_for(db, deal)
    pct = f"{round(rate * 100, 2):g}%"
    created: list[PartnerCommission] = []
    if float(deal.deal_value or 0) > 0 and _existing(db, deal.id, ONE_TIME, "one-time") is None:
        created.append(_add_row(db, deal, ONE_TIME, "one-time", deal.deal_value, rate, f"Auto: {pct} of the one-time value when the deal was won."))
    if float(deal.mrr or 0) > 0:
        won_month = month_label(won_time(deal) or utcnow())
        want = period or won_month
        if want >= won_month and _existing(db, deal.id, MONTHLY, want) is None:
            created.append(_add_row(db, deal, MONTHLY, want, deal.mrr, rate, f"Auto: {pct} of the monthly value for {want}."))
    return created


def run_monthly_commissions(db: Session, client_id: str, *, now: datetime | None = None) -> dict[str, Any]:
    """Add this month's row for every won partner deal with a monthly value (plus any missing win rows)."""
    cid = require_client_id(client_id)
    cur = aware(now) or utcnow()
    period = month_label(cur)
    created: list[PartnerCommission] = []
    for deal in client_deals(db, cid, include_sample=True):
        if deal.stage != "Won" or not deal.partner_id:
            continue
        created += ensure_commissions_for_deal(db, cid, deal)
        if float(deal.mrr or 0) > 0:
            created += ensure_commissions_for_deal(db, cid, deal, period=period)
    db.flush()
    return {"entity_id": cid, "period": period, "created": len(created), "ids": [c.id for c in created]}


# ---------------------------------------------------------------- cash and status


def _client_commission(db: Session, cid: str, commission_id: int) -> tuple[PartnerCommission, CRMDeal | None]:
    row = db.get(PartnerCommission, commission_id)
    if row is None or row.deal_id is None:
        raise KeyError(f"Commission {commission_id} not found")
    deal = verify_client_record(db, CRMDeal, int(row.deal_id), cid)
    if deal is None:
        raise KeyError(f"Commission {commission_id} not found for this client")
    return row, deal


def record_cash_received(
    db: Session,
    client_id: str,
    deal_id: int,
    *,
    amount: float,
    kind: str = "one_time",
    period: str | None = None,
    note: str = "",
    by: str = "operator",
    received_at: datetime | None = None,
) -> dict[str, Any]:
    """Log money received on a deal (idempotent per deal + kind + period) and free its matching commissions."""
    cid = require_client_id(client_id)
    deal = verify_client_record(db, CRMDeal, deal_id, cid)
    if deal is None:
        raise KeyError(f"Deal {deal_id} not found")
    if kind not in ("one_time", "monthly"):
        raise ValueError("kind must be one_time or monthly")
    if float(amount) <= 0:
        raise ValueError("Amount received must be more than 0.")
    per = "one-time" if kind == "one_time" else (period or month_label(utcnow()))
    row, created = log_activity(
        db, client_id=cid, deal=deal, kind="payment", source="money", external_id=f"cash:{deal.id}:{kind}:{per}",
        subject=f"Cash received ({'one-time' if kind == 'one_time' else 'monthly ' + per})",
        summary=note or f"Marked as received by {by}.", actor=by, occurred_at=aware(received_at),
        metadata={"amount_usd": money(amount), "kind": kind, "period": per},
    )
    invoice_type = ONE_TIME if kind == "one_time" else MONTHLY
    freed: list[int] = []
    for c in db.scalars(
        select(PartnerCommission).where(
            PartnerCommission.deal_id == deal.id,
            PartnerCommission.invoice_type == invoice_type,
            PartnerCommission.period == per,
            PartnerCommission.status == "Pending",
        )
    ).all():
        c.status = "Ready for Payout"
        c.cleared_at = utcnow()
        freed.append(c.id)
    db.flush()
    return {
        "deal_id": deal.id,
        "activity_id": row.id,
        "created": created,
        "amount_usd": money((row.metadata_json or {}).get("amount_usd", amount)),
        "period": per,
        "commissions_ready": freed,
    }


def mark_commission_cash_received(db: Session, client_id: str, commission_id: int, *, by: str = "operator") -> dict[str, Any]:
    cid = require_client_id(client_id)
    row, deal = _client_commission(db, cid, commission_id)
    if row.status != "Pending":
        raise ValueError(f"This commission is already '{row.status}'.")
    kind = "one_time" if row.invoice_type == ONE_TIME else "monthly"
    period = row.period or ("one-time" if kind == "one_time" else month_label(row.created_at or utcnow()))
    res = record_cash_received(db, cid, deal.id, amount=row.invoice_amount, kind=kind, period=period, by=by)
    if row.status == "Pending":  # legacy row without a period: free it directly
        row.status = "Ready for Payout"
        row.cleared_at = utcnow()
        db.flush()
    return {**res, "commission": commission_dict(db, row)}


def set_commission_status(db: Session, client_id: str, commission_id: int, status: str, *, by: str = "operator") -> dict[str, Any]:
    cid = require_client_id(client_id)
    if status not in STATUSES:
        raise ValueError(f"Status must be one of: {', '.join(STATUSES)}")
    row, _deal = _client_commission(db, cid, commission_id)
    if status == row.status:
        return commission_dict(db, row)
    if status not in ALLOWED_MOVES.get(row.status, set()):
        if row.status == "Pending" and status == "Paid":
            raise ValueError("Mark the cash as received first (Ready for Payout), then mark it paid.")
        raise ValueError(f"Cannot move a commission from '{row.status}' to '{status}'.")
    now = utcnow()
    row.status = status
    if status == "Ready for Payout":
        row.cleared_at = row.cleared_at or now
    if status == "Paid":
        row.paid_at = now
        row.notes = (row.notes + f"\nPaid, marked by {by}.").strip()
    if status == "Pending":
        row.cleared_at = None
    db.flush()
    return commission_dict(db, row)


# ---------------------------------------------------------------- ledger


def commission_dict(db: Session, c: PartnerCommission, deal: CRMDeal | None = None, partner: PartnerAccount | None = None) -> dict[str, Any]:
    deal = deal or (db.get(CRMDeal, c.deal_id) if c.deal_id else None)
    partner = partner or db.get(PartnerAccount, c.partner_id)
    return {
        "id": c.id,
        "partner_id": c.partner_id,
        "partner_name": partner.agency_name if partner else "",
        "deal_id": c.deal_id,
        "deal_name": (deal.company_name or deal.contact_name) if deal else "",
        "origin": deal.origin if deal else "manual",
        "invoice_type": c.invoice_type,
        "period": c.period or "",
        "invoice_amount": money(c.invoice_amount),
        "commission_rate": float(c.commission_rate or 0),
        "commission_amount": money(c.commission_amount),
        "status": c.status,
        "notes": c.notes,
        "created_at": iso(c.created_at),
        "cleared_at": iso(c.cleared_at),
        "paid_at": iso(c.paid_at),
    }


def client_commissions(db: Session, client_id: str, *, include_sample: bool = True) -> list[tuple[PartnerCommission, CRMDeal]]:
    cid = require_client_id(client_id)
    deals = {d.id: d for d in client_deals(db, cid, include_sample=include_sample)}
    if not deals:
        return []
    rows = db.scalars(
        select(PartnerCommission).where(PartnerCommission.deal_id.in_(list(deals))).order_by(PartnerCommission.id.desc())
    ).all()
    return [(r, deals[int(r.deal_id)]) for r in rows if r.deal_id in deals]


def payout_totals(pairs: list[tuple[PartnerCommission, CRMDeal]]) -> dict[str, float]:
    live = [c for c, d in pairs if d.origin != "sample"]
    pending = money(sum(c.commission_amount for c in live if c.status == "Pending"))
    ready = money(sum(c.commission_amount for c in live if c.status == "Ready for Payout"))
    paid = money(sum(c.commission_amount for c in live if c.status == "Paid"))
    return {"pending_usd": pending, "ready_usd": ready, "due_usd": money(pending + ready), "paid_usd": paid}


def commission_ledger(db: Session, client_id: str, *, status: str | None = None, partner_id: int | None = None) -> dict[str, Any]:
    cid = require_client_id(client_id)
    pairs = client_commissions(db, cid)
    partners = {p.id: p for p in db.scalars(select(PartnerAccount)).all()}
    rows = []
    for c, d in pairs:
        if status and status != "all" and c.status != status:
            continue
        if partner_id is not None and c.partner_id != partner_id:
            continue
        rows.append(commission_dict(db, c, d, partners.get(c.partner_id)))
    return {
        "entity_id": cid,
        "rows": rows,
        "totals": payout_totals(pairs),
        "sample_rows": sum(1 for _c, d in pairs if d.origin == "sample"),
        "default_rate": float(get_rules(db, cid)["default_commission_rate"]),
    }


# ---------------------------------------------------------------- payout reminder (1st of the month)


def payout_reminder_text(db: Session, client_id: str, month: str) -> tuple[str, dict[str, Any]]:
    pairs = client_commissions(db, client_id, include_sample=False)
    ready = [(c, d) for c, d in pairs if c.status == "Ready for Payout"]
    pending = [(c, d) for c, d in pairs if c.status == "Pending"]
    partners = {p.id: p.agency_name for p in db.scalars(select(PartnerAccount)).all()}
    by_partner: dict[str, float] = {}
    for c, _d in ready:
        name = partners.get(c.partner_id, f"Partner {c.partner_id}")
        by_partner[name] = money(by_partner.get(name, 0.0) + c.commission_amount)
    lines = [f"<b>Partner payouts for {html.escape(month)}</b>"]
    if ready:
        lines.append(f"Ready to pay: ${money(sum(c.commission_amount for c, _ in ready)):,.2f} across {len(ready)} row(s).")
        for name, amt in sorted(by_partner.items()):
            lines.append(f"- {html.escape(name)}: ${amt:,.2f}")
    else:
        lines.append("Nothing is ready to pay yet.")
    if pending:
        lines.append(f"Waiting for client cash: ${money(sum(c.commission_amount for c, _ in pending)):,.2f} across {len(pending)} row(s).")
    lines.append("Mark each one Paid in Money -> Commissions after the transfer.")
    data = {"ready_count": len(ready), "ready_usd": money(sum(c.commission_amount for c, _ in ready)), "pending_count": len(pending), "by_partner": by_partner}
    return "\n".join(lines), data


def send_payout_reminders(db: Session, client_id: str, month: str, *, users: list | None = None) -> list[TelegramMessageLog]:
    """Send the payout reminder to Ops (once per person per month)."""
    from core.team.telegram import send_text

    cid = require_client_id(client_id)
    ref = f"payout:{cid}:{month}"
    text, _data = payout_reminder_text(db, cid, month)
    out: list[TelegramMessageLog] = []
    for user in users if users is not None else recipients_for_roles(db, cid, ("ops_inbound",)):
        already = db.scalars(
            select(TelegramMessageLog.id).where(
                TelegramMessageLog.user_id == user.id, TelegramMessageLog.kind == "payout_reminder", TelegramMessageLog.item_ref == ref
            )
        ).first()
        if already is not None:
            continue
        out.append(send_text(db, client_id=cid, user=user, kind="payout_reminder", text=text, item_ref=ref))
    db.flush()
    return out


def cash_activities(db: Session, client_id: str, *, include_sample: bool = False) -> list[tuple[DealActivity, CRMDeal]]:
    cid = require_client_id(client_id)
    deals = {d.id: d for d in client_deals(db, cid, include_sample=include_sample)}
    if not deals:
        return []
    rows = db.scalars(scoped_select(DealActivity, cid, DealActivity.kind == "payment", DealActivity.deal_id.in_(list(deals)))).all()
    return [(r, deals[r.deal_id]) for r in rows]
