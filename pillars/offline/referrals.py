"""Referrals: a code + link per referrer, referred leads (by ?ref= or utm_campaign), and a reward ledger.

Storage (no new tables):
* referral code  -> SourceRecord(pillar="offline", source_type="referral_code", query=<CODE>, config_json={...})
* referred lead  -> OutcomeRecord(metadata_json.kind="referral_lead")
* reward         -> OutcomeRecord(metadata_json.kind="referral_reward", status pending / approved / paid / rejected)

Rewards are never paid by the tool: a person approves, then marks it paid after paying outside the tool.
"""

from __future__ import annotations

import re
import secrets
import string
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.db.models import CRMDeal, InboundLead, OutcomeRecord, SourceRecord
from core.models.scope import require_client_id, scoped_select, verify_client_record
from pillars.offline.common import (
    PILLAR,
    SRC_REFERRAL,
    as_utc,
    clean_copy,
    get_settings,
    iso,
    require_active,
    utcnow,
    valid_http_url,
    with_params,
)

REWARD_FLOW = {"pending": ("approved", "rejected"), "approved": ("paid", "rejected"), "paid": (), "rejected": ()}
REFERRER_KINDS = ("client", "partner", "friend", "team")
CODE_ALPHABET = string.ascii_uppercase + string.digits


def _new_code(db: Session, hint: str) -> str:
    base = re.sub(r"[^A-Z0-9]", "", (hint or "").upper())[:6] or "REF"
    for _ in range(20):
        code = f"{base}{''.join(secrets.choice(CODE_ALPHABET) for _ in range(4))}"
        if db.scalars(select(SourceRecord.id).where(SourceRecord.source_type == SRC_REFERRAL, SourceRecord.query == code)).first() is None:
            return code
    raise RuntimeError("Could not create a unique referral code; try again.")


def _code_row(db: Session, cid: str, code_id: int) -> SourceRecord:
    row = verify_client_record(db, SourceRecord, code_id, cid)
    if row is None or row.source_type != SRC_REFERRAL:
        raise KeyError(f"Referral code {code_id} not found for this client")
    return row


def code_by_text(db: Session, cid: str, code: str) -> SourceRecord | None:
    return db.scalars(scoped_select(SourceRecord, cid, SourceRecord.source_type == SRC_REFERRAL, SourceRecord.query == (code or "").strip().upper())).first()


def create_code(db: Session, client_id: str, data: dict[str, Any], *, by: str = "operator") -> SourceRecord:
    cid = require_active(db, client_id)
    referrer = str(data.get("referrer_name") or "").strip()
    if not referrer:
        raise ValueError("Enter who is referring (a client, partner or friend).")
    kind = str(data.get("referrer_kind") or "client")
    if kind not in REFERRER_KINDS:
        raise ValueError("Referrer type must be client, partner, friend or team.")
    settings = get_settings(db, cid)
    landing = str(data.get("landing_url") or settings.get("landing_url") or "").strip()
    if not valid_http_url(landing):
        raise ValueError("Add a landing page link that starts with https:// (Settings or this form).")
    reward = float(data["reward_inr"]) if data.get("reward_inr") not in (None, "") else float(settings.get("reward_inr") or 0)
    if reward < 0:
        raise ValueError("Reward cannot be negative.")
    code = _new_code(db, str(data.get("code_hint") or referrer))
    link = with_params(landing, {"ref": code, "utm_source": "referral", "utm_medium": "offline", "utm_campaign": f"ref-{code.lower()}"})
    cfg = {"referrer_name": referrer[:120], "referrer_kind": kind, "referrer_contact": str(data.get("referrer_contact") or "")[:160],
           "reward_inr": reward, "landing_url": landing, "link": link, "created_by": by}
    row = SourceRecord(client_id=cid, pillar=PILLAR, source_type=SRC_REFERRAL, query=code, schedule="manual", active=True, config_json=cfg)
    db.add(row)
    db.flush()
    return row


def _outcomes(db: Session, cid: str, kind: str) -> list[OutcomeRecord]:
    return [r for r in db.scalars(scoped_select(OutcomeRecord, cid).order_by(OutcomeRecord.id)).all() if (r.metadata_json or {}).get("kind") == kind]


def add_referred_lead(db: Session, client_id: str, code: str, data: dict[str, Any], *, by: str = "operator", now: datetime | None = None,
                      source: str = "manual", inbound_lead_id: int | None = None) -> OutcomeRecord:
    cid = require_active(db, client_id)
    row = code_by_text(db, cid, code)
    if row is None:
        raise KeyError(f"Referral code {code} not found for this client")
    name = str(data.get("name") or "").strip()
    company = str(data.get("company") or "").strip()
    if not name and not company:
        raise ValueError("Enter the referred person or company.")
    if inbound_lead_id is not None:
        for r in _outcomes(db, cid, "referral_lead"):
            if (r.metadata_json or {}).get("inbound_lead_id") == inbound_lead_id:
                return r
    cur = as_utc(now) or utcnow()
    out = OutcomeRecord(client_id=cid, recorded_at=cur, metadata_json={
        "kind": "referral_lead", "code_id": row.id, "code": row.query, "name": name[:160], "company": company[:200],
        "phone": str(data.get("phone") or "")[:48], "email": str(data.get("email") or "")[:200], "source": source,
        "inbound_lead_id": inbound_lead_id, "deal_id": data.get("deal_id"), "status": "new", "by": by, "at": iso(cur),
    })
    db.add(out)
    db.flush()
    return out


def sync_inbound(db: Session, client_id: str, *, now: datetime | None = None) -> int:
    """Link inbound leads that arrived with ?ref=CODE or utm_campaign=ref-code. Idempotent."""
    cid = require_client_id(client_id)
    codes = {r.query: r for r in db.scalars(scoped_select(SourceRecord, cid, SourceRecord.source_type == SRC_REFERRAL)).all()}
    if not codes:
        return 0
    n = 0
    known = {(r.metadata_json or {}).get("inbound_lead_id") for r in _outcomes(db, cid, "referral_lead")}
    for lead in db.scalars(scoped_select(InboundLead, cid)).all():
        if lead.id in known:
            continue
        meta = {str(k).lower(): str(v) for k, v in (lead.metadata_json or {}).items() if isinstance(v, (str, int, float))}
        code = meta.get("ref", "").upper()
        if not code and meta.get("utm_campaign", "").lower().startswith("ref-"):
            code = meta["utm_campaign"][4:].upper()
        if code not in codes:
            continue
        add_referred_lead(db, cid, code, {"name": lead.contact_name or lead.contact_email, "company": lead.company, "phone": lead.phone,
                                          "email": lead.contact_email, "deal_id": lead.deal_id}, by="inbound", now=now, source="inbound",
                          inbound_lead_id=lead.id)
        n += 1
    return n


def _lead(db: Session, cid: str, lead_id: int) -> OutcomeRecord:
    row = verify_client_record(db, OutcomeRecord, lead_id, cid)
    if row is None or (row.metadata_json or {}).get("kind") != "referral_lead":
        raise KeyError(f"Referred lead {lead_id} not found for this client")
    return row


def mark_lead_won(db: Session, client_id: str, lead_id: int, *, deal_value: float = 0.0, by: str = "operator", now: datetime | None = None) -> dict[str, Any]:
    """The referred lead became a client: create one pending reward (a person still approves and pays it)."""
    cid = require_active(db, client_id)
    lead = _lead(db, cid, lead_id)
    meta = dict(lead.metadata_json or {})
    for r in _outcomes(db, cid, "referral_reward"):
        if (r.metadata_json or {}).get("lead_id") == lead.id:
            return {"lead_id": lead.id, "reward_id": r.id, "duplicate": True}
    code = _code_row(db, cid, int(meta["code_id"]))
    cur = as_utc(now) or utcnow()
    meta.update({"status": "won", "won_at": iso(cur)})
    lead.metadata_json = meta
    lead.won_value = max(0.0, float(deal_value))
    amount = float((code.config_json or {}).get("reward_inr") or 0)
    reward = OutcomeRecord(client_id=cid, recorded_at=cur, metadata_json={
        "kind": "referral_reward", "code_id": code.id, "code": code.query, "lead_id": lead.id,
        "referrer_name": (code.config_json or {}).get("referrer_name"), "amount_inr": amount, "status": "pending",
        "history": [{"status": "pending", "by": by, "at": iso(cur)}],
    })
    db.add(reward)
    db.flush()
    return {"lead_id": lead.id, "reward_id": reward.id, "duplicate": False, "amount_inr": amount}


def set_reward_status(db: Session, client_id: str, reward_id: int, status: str, *, by: str = "operator", note: str = "",
                      paid_reference: str = "", now: datetime | None = None) -> dict[str, Any]:
    cid = require_active(db, client_id)
    row = verify_client_record(db, OutcomeRecord, reward_id, cid)
    if row is None or (row.metadata_json or {}).get("kind") != "referral_reward":
        raise KeyError(f"Reward {reward_id} not found for this client")
    meta = dict(row.metadata_json or {})
    cur_status = meta.get("status", "pending")
    if status not in REWARD_FLOW.get(cur_status, ()):
        raise ValueError(f"A {cur_status} reward cannot move to {status}.")
    if status == "paid" and not paid_reference.strip():
        raise ValueError("Enter the payment reference (UPI or bank) after you pay the reward.")
    meta["status"] = status
    if paid_reference:
        meta["paid_reference"] = paid_reference.strip()[:120]
    meta["history"] = [*list(meta.get("history") or []), {"status": status, "by": by, "at": iso(as_utc(now) or utcnow()), "note": clean_copy(note)[:200]}]
    row.metadata_json = meta
    db.flush()
    return reward_dict(row)


def reward_dict(row: OutcomeRecord) -> dict[str, Any]:
    m = row.metadata_json or {}
    return {"id": row.id, "code": m.get("code"), "referrer_name": m.get("referrer_name"), "lead_id": m.get("lead_id"),
            "amount_inr": m.get("amount_inr"), "status": m.get("status"), "paid_reference": m.get("paid_reference", ""),
            "history": m.get("history", []), "created_at": iso(row.recorded_at)}


def lead_dict(db: Session, row: OutcomeRecord) -> dict[str, Any]:
    m = row.metadata_json or {}
    deal = db.get(CRMDeal, int(m["deal_id"])) if m.get("deal_id") else None
    return {"id": row.id, "code": m.get("code"), "name": m.get("name"), "company": m.get("company"), "phone": m.get("phone"),
            "email": m.get("email"), "source": m.get("source"), "status": m.get("status"), "deal_id": m.get("deal_id"),
            "deal_stage": deal.stage if deal and deal.entity_id == row.client_id else None, "created_at": iso(row.recorded_at)}


def referrals_overview(db: Session, client_id: str) -> dict[str, Any]:
    cid = require_client_id(client_id)
    codes = db.scalars(scoped_select(SourceRecord, cid, SourceRecord.source_type == SRC_REFERRAL).order_by(SourceRecord.id.desc())).all()
    leads = _outcomes(db, cid, "referral_lead")
    rewards = _outcomes(db, cid, "referral_reward")
    out_codes = []
    for c in codes:
        cfg = c.config_json or {}
        mine = [r for r in leads if (r.metadata_json or {}).get("code_id") == c.id]
        out_codes.append({"id": c.id, "code": c.query, "active": c.active, "referrer_name": cfg.get("referrer_name"), "referrer_kind": cfg.get("referrer_kind"),
                          "reward_inr": cfg.get("reward_inr"), "link": cfg.get("link"), "leads": len(mine),
                          "won": sum(1 for r in mine if (r.metadata_json or {}).get("status") == "won"), "created_at": iso(c.created_at)})
    totals = {s: 0.0 for s in REWARD_FLOW}
    for r in rewards:
        m = r.metadata_json or {}
        totals[m.get("status", "pending")] = totals.get(m.get("status", "pending"), 0.0) + float(m.get("amount_inr") or 0)
    return {"codes": out_codes, "leads": [lead_dict(db, r) for r in reversed(leads)], "rewards": [reward_dict(r) for r in reversed(rewards)],
            "ledger_totals": totals}
