"""Bid / Skip (L2, Ops), bid pack, manual submission on GeM (L1), results and pricing intelligence."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from core.db.models import DraftRecord, FindRecord, InboxItemRecord, OpportunityRecord, OutcomeRecord, SendRecord
from core.models.scope import require_client_id, scoped_select, verify_client_record
from core.workflow.engine import WorkflowEngine, validate_transition
from pillar4_outbound.tender_pdf import _doc_matches
from pillar4_outbound.tenders_flow.common import (
    OWNER_ROLE,
    PILLAR,
    RAW_MARK,
    TASK,
    WORKFLOW,
    as_utc,
    clean_copy,
    inr,
    iso,
    platform_label,
    require_active,
    utcnow,
)
from pillar4_outbound.tenders_flow.reader import FIELD_LABELS, SUGGESTION_LABELS, build_vault

SKIP_REASONS = (
    "Not eligible (turnover / experience)",
    "Missing documents we cannot get in time",
    "Outside our services",
    "Value too low",
    "Deadline too close",
    "EMD too high",
    "Other",
)
RESULT_STATUSES = ("won", "lost", "cancelled")
OPEN_STATUSES = ("qualified", "drafted", "in_inbox", "approved", "handed_off")


# ---------------------------------------------------------------- lookups


def bid_parts(db: Session, client_id: str, find_id: int) -> tuple[FindRecord, OpportunityRecord | None, InboxItemRecord | None]:
    find = verify_client_record(db, FindRecord, find_id, client_id)
    if find is None or not (find.raw_json or {}).get(RAW_MARK):
        raise KeyError(f"Bid {find_id} not found for this client")
    opp = db.scalars(scoped_select(OpportunityRecord, client_id, OpportunityRecord.find_id == find.id)).first()
    item = db.scalars(scoped_select(InboxItemRecord, client_id, InboxItemRecord.opportunity_id == opp.id)).first() if opp else None
    return find, opp, item


def _need_item(db: Session, cid: str, find_id: int) -> tuple[FindRecord, OpportunityRecord, InboxItemRecord]:
    find, opp, item = bid_parts(db, cid, find_id)
    if opp is None or item is None:
        raise ValueError("This bid is not waiting for a decision. Use 'Bid anyway' to queue it first.")
    return find, opp, item


def bid_pack_draft(db: Session, cid: str, opp_id: int) -> DraftRecord | None:
    return db.scalars(
        scoped_select(DraftRecord, cid, DraftRecord.opportunity_id == opp_id, DraftRecord.kind == "bid_pack").order_by(DraftRecord.id.desc())
    ).first()


def result_row(db: Session, cid: str, opp_id: int) -> OutcomeRecord | None:
    rows = db.scalars(scoped_select(OutcomeRecord, cid, OutcomeRecord.opportunity_id == opp_id).order_by(OutcomeRecord.id.desc())).all()
    return next((r for r in rows if (r.metadata_json or {}).get("kind") == "tender_result"), None)


# ---------------------------------------------------------------- bid anyway


def bid_anyway(db: Session, client_id: str, find_id: int, *, by: str = "operator") -> dict[str, Any]:
    """A skipped (low score) bid that a person wants to look at: queue it for Bid / Skip."""
    from pillar4_outbound.tenders_flow.reader import _source_text

    cid = require_active(db, client_id)
    find, opp, item = bid_parts(db, cid, find_id)
    if item is not None:
        return {"find_id": find.id, "inbox_id": item.id, "status": opp.status if opp else "in_inbox"}
    if opp is None:
        raise ValueError("This bid has not been read yet.")
    if opp.status != "skipped":
        raise ValueError(f"This bid is {opp.status}; nothing to queue.")
    raw = find.raw_json or {}
    engine = WorkflowEngine(db, cid)
    validate_transition("skipped", "qualified")
    opp.status = "qualified"
    opp.reasons_json = [*list(opp.reasons_json or []), f"{by} chose to look at this bid anyway."]
    text = clean_copy(f"Bid {find.external_id}. Suggestion: {SUGGESTION_LABELS.get(raw.get('suggestion', 'check'), 'Check first')} "
                      f"(score {opp.score}/10). A person asked to review it. Submit on GeM by hand only.")
    draft = engine.save_draft(opp, kind="checklist", text=text, ai_mode="none", checks_passed={"confidence": 0.0, "source_text": _source_text(find)})
    item = engine.push_to_inbox(
        opp, draft, assignee=OWNER_ROLE, priority=5, channel_label=f"{platform_label(find.platform)} bid",
        workflow_name=WORKFLOW, auto_dispatch_if_earned=False, human_only=True, task_key=TASK,
    )
    item.automation_level = "L2"
    db.flush()
    return {"find_id": find.id, "inbox_id": item.id, "status": opp.status}


# ---------------------------------------------------------------- bid pack


def build_bid_pack(db: Session, client_id: str, find: FindRecord) -> dict[str, Any]:
    """Checklist, mapped vault documents, missing documents, technical outline, price sheet template."""
    raw = find.raw_json or {}
    fields = raw.get("fields") or {}
    listing = raw.get("listing") or {}
    vault, docs = build_vault(db, client_id)
    vault_labels = [f"{d['label']} ({d['doc_type']})" for d in docs if d["verified"]]
    required = list((fields.get("documents_required") or {}).get("value") or [])
    mapped: list[dict[str, Any]] = []
    missing: list[str] = []
    for req in required:
        if re.search(r"requested in atc|as per atc|additional doc", req, re.I):
            mapped.append({"required": req, "status": "check", "vault": [], "note": "Listed in the bid's ATC; read it and add the document."})
            continue
        hits = [lab for lab in vault_labels if _doc_matches(req, [lab])]
        mapped.append({"required": req, "status": "have" if hits else "missing", "vault": hits, "note": ""})
        if not hits:
            missing.append(req)
    rules = (raw.get("vault_match") or {}).get("rules", [])
    exemption = []
    if (fields.get("mse_exemption") or {}).get("value") and vault.is_mse:
        exemption.append("MSE / Udyam certificate (to claim the experience and turnover exemption)")
    if (fields.get("startup_exemption") or {}).get("value") and vault.is_startup:
        exemption.append("DPIIT Startup certificate (to claim the exemption)")
    emd = (fields.get("emd_amount_inr") or {}).get("value")
    checklist: list[dict[str, Any]] = [
        {"item": "GeM seller profile active in the right category", "status": "check"},
        {"item": "DSC (digital signature) ready for the person submitting", "status": "check"},
    ]
    checklist += [{"item": f"Upload: {m['required']}", "status": m["status"]} for m in mapped]
    checklist += [{"item": f"Upload: {e}", "status": "have"} for e in exemption]
    if emd:
        checklist.append({"item": f"EMD of {inr(emd)} (or exemption proof)", "status": "check"})
    if (fields.get("oem_authorization_required") or {}).get("value"):
        oem_ok = any("oem" in lab.lower() for lab in vault_labels)
        checklist.append({"item": "OEM authorisation certificate", "status": "have" if oem_ok else "missing"})
        if not oem_ok:
            missing.append("OEM authorisation certificate")
    if (fields.get("pre_bid_datetime") or {}).get("value"):
        checklist.append({"item": f"Pre-bid meeting on {fields['pre_bid_datetime']['value'].replace('T', ' ')} (send questions before it)", "status": "check"})
    checklist += [
        {"item": "Technical compliance sheet filled against the scope", "status": "todo"},
        {"item": "Price sheet filled and checked by the founder", "status": "todo"},
        {"item": "Submit on GeM by hand, then log the bid reference here", "status": "todo"},
    ]
    scope = listing.get("title") or find.title
    outline = [
        f"1. Understanding of the requirement: {scope}.",
        "2. Our approach and plan: phases, milestones and weekly reporting.",
        "3. Team: named project lead, developers, QA and support contact.",
        "4. Relevant experience: similar government or enterprise projects from the vault (work orders, completion certificates).",
        "5. Timeline: delivery schedule that meets the bid's delivery period.",
        "6. Support and AMC: response times, uptime, security updates and backups.",
        "7. Compliance matrix: each bid clause, our response, and the page in our documents.",
    ]
    price_rows = [
        {"line": "Design and development (one time)", "qty": 1, "unit_price_inr": None, "gst_pct": 18},
        {"line": "Hosting and security (per year)", "qty": 1, "unit_price_inr": None, "gst_pct": 18},
        {"line": "Annual maintenance / AMC (per year)", "qty": 1, "unit_price_inr": None, "gst_pct": 18},
    ]
    gaps = [r for r in rules if r.get("status") in ("fail", "unknown") and r.get("rule") != "deadline"]
    return {
        "bid_number": find.external_id, "checklist": checklist, "mapped_documents": mapped, "missing_documents": missing,
        "technical_outline": outline, "price_sheet": price_rows, "eligibility_gaps": gaps,
        "submission": "L1: a person submits on GeM with a DSC, then logs the bid reference here. The tool never submits.",
        "price_note": "Prices are left blank on purpose. Fill them from the founder's pricing; the tool never invents a price.",
    }


def bid_pack_text(pack: dict[str, Any]) -> str:
    lines = [f"Bid pack for {pack['bid_number']}", "", "Checklist:"]
    lines += [f"[{c['status']}] {c['item']}" for c in pack["checklist"]]
    if pack["missing_documents"]:
        lines += ["", "Missing documents:"] + [f"- {m}" for m in pack["missing_documents"]]
    lines += ["", "Technical response outline:"] + pack["technical_outline"]
    lines += ["", "Price sheet (fill by hand):", "Line, Qty, Unit price (Rs), GST %, Total"]
    lines += [f"{r['line']}, {r['qty']}, , {r['gst_pct']}, " for r in pack["price_sheet"]]
    lines += ["", pack["submission"]]
    return clean_copy("\n".join(lines))


# ---------------------------------------------------------------- decisions


def decide_bid(db: Session, client_id: str, find_id: int, *, by: str = "operator", note: str = "") -> dict[str, Any]:
    """Ops chose Bid: approve the item and build the bid pack. Nothing is submitted."""
    cid = require_active(db, client_id)
    find, opp, item = _need_item(db, cid, find_id)
    if opp.status in ("sent", "won", "lost"):
        raise ValueError("This bid is already submitted.")
    if opp.status != "approved":
        if opp.status == "rejected":
            validate_transition("rejected", "in_inbox")
            opp.status = "in_inbox"
        validate_transition(opp.status, "approved")
        opp.status = "approved"
    item.decision = "approved"
    item.reviewed_by = by
    item.decided_at = utcnow()
    item.reason = note[:500]
    pack = build_bid_pack(db, cid, find)
    text = bid_pack_text(pack)
    draft = bid_pack_draft(db, cid, opp.id)
    if draft is None:
        draft = DraftRecord(client_id=cid, opportunity_id=opp.id, pillar=PILLAR, kind="bid_pack", text=text, versions_json=[text], ai_mode="none", checks_passed_json=pack)
        db.add(draft)
    else:
        draft.text, draft.checks_passed_json = text, pack
        draft.versions_json = [*list(draft.versions_json or []), text][-10:]
    db.flush()
    return {"find_id": find.id, "inbox_id": item.id, "status": opp.status, "bid_pack": pack, "bid_pack_text": text}


def skip_bid(db: Session, client_id: str, find_id: int, reason: str, *, by: str = "operator") -> dict[str, Any]:
    cid = require_active(db, client_id)
    reason = (reason or "").strip()
    if not reason:
        raise ValueError("Pick a reason for skipping (it trains the bid score).")
    find, opp, item = _need_item(db, cid, find_id)
    if opp.status in ("sent", "won", "lost"):
        raise ValueError("Already submitted; it cannot be skipped.")
    validate_transition(opp.status, "rejected")
    opp.status = "rejected"
    item.decision = "rejected"
    item.reason = reason[:500]
    item.reviewed_by = by
    item.decided_at = utcnow()
    db.flush()
    return {"find_id": find.id, "inbox_id": item.id, "status": opp.status, "reason": item.reason}


def mark_submitted(db: Session, client_id: str, find_id: int, bid_reference: str, *, by: str = "operator", our_price_inr: float | None = None) -> dict[str, Any]:
    """A person submitted on GeM: record a manual Send with the bid reference. Never automated."""
    cid = require_active(db, client_id)
    ref = (bid_reference or "").strip()
    if not 3 <= len(ref) <= 128:
        raise ValueError("Paste the bid reference GeM showed after you submitted (3 to 128 characters).")
    find, opp, item = _need_item(db, cid, find_id)
    prior = db.scalars(scoped_select(SendRecord, cid, SendRecord.inbox_item_id == item.id, SendRecord.send_mode == "manual")).first()
    if prior is not None:
        if prior.external_message_id == ref:
            return {"send_id": prior.id, "status": opp.status, "send_mode": "manual", "duplicate": True}
        raise ValueError("This bid is already marked as submitted with a different reference.")
    if opp.status != "approved":
        raise ValueError("Choose Bid first, then mark it submitted after you submit on GeM.")
    engine = WorkflowEngine(db, cid)
    send = engine.record_send(opp, channel=find.platform, send_mode="manual", inbox_item=item, external_message_id=ref)
    send.idempotency_key = f"tenders:{item.id}:manual"
    # A person confirmed the submission with GeM's own reference: that is the platform confirmation.
    validate_transition(opp.status, "sent")
    opp.status = "sent"
    item.decision = "sent"
    item.send_mode = "manual"
    item.published_at = utcnow()
    res = dict(item.publish_result_json or {})
    res.update({"bid_reference": ref, "submitted_by": by, "submitted_at": iso(utcnow()), "our_price_inr": our_price_inr})
    item.publish_result_json = res
    db.flush()
    return {"send_id": send.id, "status": opp.status, "send_mode": "manual", "duplicate": False, "bid_reference": ref}


def record_result(
    db: Session,
    client_id: str,
    find_id: int,
    *,
    result: str,
    l1_price_inr: float | None = None,
    winner: str = "",
    our_price_inr: float | None = None,
    our_rank: int | None = None,
    note: str = "",
    by: str = "operator",
) -> dict[str, Any]:
    cid = require_active(db, client_id)
    result = (result or "").strip().lower()
    if result not in RESULT_STATUSES:
        raise ValueError("Result must be won, lost or cancelled.")
    if our_rank is not None and our_rank < 1:
        raise ValueError("Our rank starts at 1 (L1).")
    for v in (l1_price_inr, our_price_inr):
        if v is not None and v < 0:
            raise ValueError("Prices cannot be negative.")
    find, opp, item = _need_item(db, cid, find_id)
    if opp.status not in ("sent", "replied", "won", "lost"):
        raise ValueError("Mark the bid as submitted before entering the result.")
    if our_price_inr is None:
        our_price_inr = (item.publish_result_json or {}).get("our_price_inr")
    target = "won" if result == "won" else "lost"
    if opp.status != target:
        validate_transition(opp.status, target)
        opp.status = target
    send = db.scalars(scoped_select(SendRecord, cid, SendRecord.inbox_item_id == item.id).order_by(SendRecord.id.desc())).first()
    gap = None
    if l1_price_inr and our_price_inr:
        gap = round((float(our_price_inr) - float(l1_price_inr)) / float(l1_price_inr) * 100, 2)
    meta = {
        "kind": "tender_result", "result": result, "l1_price_inr": l1_price_inr, "winner": winner.strip()[:200], "our_price_inr": our_price_inr,
        "our_rank": our_rank, "gap_pct": gap, "category": opp.matched_service or "Uncategorised", "bid_number": find.external_id,
        "note": note[:300], "by": by, "at": iso(utcnow()),
    }
    row = result_row(db, cid, opp.id)
    if row is None:
        row = OutcomeRecord(client_id=cid, send_id=send.id if send else None, opportunity_id=opp.id, metadata_json=meta)
        db.add(row)
    else:
        row.metadata_json = meta
    row.won_value = float(our_price_inr or 0) if result == "won" else 0.0
    row.replied = True
    db.flush()
    return {"find_id": find.id, "status": opp.status, "result": meta}


def pricing_intel(db: Session, client_id: str) -> dict[str, Any]:
    """Our price gap vs L1 by category (positive gap = we were more expensive)."""
    cid = require_client_id(client_id)
    rows = db.scalars(scoped_select(OutcomeRecord, cid)).all()
    by_cat: dict[str, dict[str, Any]] = {}
    total = {"results": 0, "won": 0, "lost": 0, "cancelled": 0, "gaps": []}
    for r in rows:
        m = r.metadata_json or {}
        if m.get("kind") != "tender_result":
            continue
        cat = str(m.get("category") or "Uncategorised")
        b = by_cat.setdefault(cat, {"category": cat, "results": 0, "won": 0, "lost": 0, "cancelled": 0, "gaps": []})
        for bucket in (b, total):
            bucket["results"] += 1
            bucket[m.get("result", "lost")] = bucket.get(m.get("result", "lost"), 0) + 1
            if m.get("gap_pct") is not None:
                bucket["gaps"].append(float(m["gap_pct"]))

    def finish(b: dict[str, Any]) -> dict[str, Any]:
        gaps = b.pop("gaps")
        decided = b["won"] + b["lost"]
        b["avg_gap_pct"] = round(sum(gaps) / len(gaps), 2) if gaps else None
        b["priced_results"] = len(gaps)
        b["win_rate_pct"] = round(b["won"] / decided * 100, 1) if decided else None
        return b

    cats = sorted((finish(b) for b in by_cat.values()), key=lambda x: (-x["results"], x["category"]))
    return {"by_category": cats, "total": finish(total)}


# ---------------------------------------------------------------- listing


def bid_dict(db: Session, find: FindRecord, opp: OpportunityRecord | None, item: InboxItemRecord | None, *, now: datetime | None = None) -> dict[str, Any]:
    from pillar4_outbound.tenders_flow.reminders import deadline_state

    raw = find.raw_json or {}
    listing = raw.get("listing") or {}
    fields = raw.get("fields") or {}
    state = deadline_state(find, opp, now=now)
    pack = bid_pack_draft(db, find.client_id, opp.id) if opp else None
    res = result_row(db, find.client_id, opp.id) if opp else None
    pub = (item.publish_result_json or {}) if item else {}
    return {
        "find_id": find.id, "opportunity_id": opp.id if opp else None, "inbox_id": item.id if item else None,
        "bid_number": find.external_id, "platform": find.platform, "platform_label": platform_label(find.platform),
        "title": find.title, "url": find.url, "organisation": listing.get("organisation") or listing.get("department") or "",
        "ministry": listing.get("ministry", ""), "state": listing.get("state", ""), "category": (fields.get("item_category") or {}).get("value") or listing.get("category", ""),
        "estimated_value_inr": (fields.get("estimated_value_inr") or {}).get("value") or listing.get("estimated_value_inr"),
        "emd_inr": (fields.get("emd_amount_inr") or {}).get("value"),
        "deadline_ist": raw.get("deadline_ist"), "days_left": state["days_left"], "overdue": state["overdue"], "closed": state["closed"],
        "reminders_sent": state["reminders_sent"],
        "score": opp.score if opp else None, "suggestion": raw.get("suggestion"), "suggestion_label": SUGGESTION_LABELS.get(raw.get("suggestion", ""), ""),
        "reasons": list(raw.get("reasons") or []), "status": opp.status if opp else "found", "decision": item.decision if item else None,
        "skip_reason": item.reason if item and item.decision == "rejected" else "",
        "vault_overall": (raw.get("vault_match") or {}).get("overall"), "rules": (raw.get("vault_match") or {}).get("rules", []),
        "fields": [{"name": n, "label": FIELD_LABELS.get(n, n), **d} for n, d in fields.items()],
        "missing_fields": [FIELD_LABELS.get(n, n) for n in raw.get("missing_fields") or []],
        "read_status": raw.get("read_status", "listing_only"), "read_warnings": raw.get("read_warnings", []),
        "field_confidence": raw.get("field_confidence"),
        "origin": find.origin, "ai_mode": raw.get("ai_mode") or "none", "send_mode": item.send_mode if item else "not_sent",
        "has_bid_pack": pack is not None, "bid_pack": pack.checks_passed_json if pack else None,
        "bid_reference": pub.get("bid_reference", ""), "submitted_at": pub.get("submitted_at"), "submitted_by": pub.get("submitted_by", ""),
        "result": (res.metadata_json if res else None), "found_at": iso(find.created_at),
    }


def list_bids(db: Session, client_id: str, *, view: str = "all", now: datetime | None = None) -> list[dict[str, Any]]:
    cid = require_client_id(client_id)
    finds = db.scalars(scoped_select(FindRecord, cid, FindRecord.pillar == PILLAR).order_by(FindRecord.id.desc())).all()
    out: list[dict[str, Any]] = []
    for f in finds:
        if not (f.raw_json or {}).get(RAW_MARK):
            continue
        opp = db.scalars(scoped_select(OpportunityRecord, cid, OpportunityRecord.find_id == f.id)).first()
        item = db.scalars(scoped_select(InboxItemRecord, cid, InboxItemRecord.opportunity_id == opp.id)).first() if opp else None
        status = opp.status if opp else "found"
        if view == "decide" and status != "in_inbox":
            continue
        if view == "skipped" and status not in ("skipped", "rejected"):
            continue
        if view == "preparing" and status not in ("approved", "handed_off"):
            continue
        if view == "submitted" and status not in ("sent", "replied", "won", "lost"):
            continue
        if view == "open" and status not in OPEN_STATUSES:
            continue
        out.append(bid_dict(db, f, opp, item, now=now))
    if view in ("open", "decide", "preparing"):
        out.sort(key=lambda b: (b["days_left"] is None, b["days_left"] if b["days_left"] is not None else 0))
    return out


def board_counts(db: Session, client_id: str, *, now: datetime | None = None) -> dict[str, Any]:
    bids = list_bids(db, client_id, now=now)
    statuses: dict[str, int] = {}
    for b in bids:
        statuses[b["status"]] = statuses.get(b["status"], 0) + 1
    cur = as_utc(now) or utcnow()
    today = [b for b in bids if b["found_at"] and b["found_at"][:10] == cur.date().isoformat()]
    return {
        "find": len(bids), "found_today": len(today),
        "read": sum(1 for b in bids if b["read_status"] == "read"),
        "check": sum(1 for b in bids if b["vault_overall"] in ("fail", "unknown") and b["status"] in OPEN_STATUSES),
        "decide": statuses.get("in_inbox", 0),
        "prepare": statuses.get("approved", 0) + statuses.get("handed_off", 0),
        "submit": sum(statuses.get(s, 0) for s in ("sent", "replied", "won", "lost")),
        "track_won": statuses.get("won", 0), "track_lost": statuses.get("lost", 0),
        "overdue": sum(1 for b in bids if b["overdue"]),
        "due_soon": sum(1 for b in bids if b["status"] in OPEN_STATUSES and b["days_left"] is not None and 0 < b["days_left"] <= 3),
        "skipped": statuses.get("skipped", 0) + statuses.get("rejected", 0),
        "statuses": statuses,
    }
