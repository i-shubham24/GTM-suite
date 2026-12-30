"""Calls (Sprint 3): pre-call brief on every booking (L3) and call summary + follow-up draft (L2).

Pre-call brief: website facts (Website Reader; practice fixtures), deal history (activity timeline) and
talking points from the ``call_prep`` helper. Facts keep their source links. Attached to the deal as an
activity row and sent to the owner on Telegram (practice: logged). Idempotent per booking / event.

Call summary: transcript text -> ``call_summary`` helper -> summary, next steps and a follow-up email
draft that lands in the Inbox at L2 (one-tap approve). Never sent on its own.
"""

from __future__ import annotations

import html
import json
from typing import Any

from sqlalchemy.orm import Session

from core.ai.runner import HelperRunner
from core.connectors.factory import resolve_connector
from core.connectors.practice.client import FIXTURES_DIR, PracticeConnector
from core.crm.activity import deal_timeline, log_activity
from core.db.models import CRMDeal, InboxItemRecord
from core.models.scope import require_client_id, scoped_select
from core.team.service import list_teammates, teammate_for_role
from core.team.telegram import send_text
from core.workflow.engine import WorkflowEngine
from core.workflow.gates import extract_company_domain


def _clean_punctuation(text: str) -> str:
    return (text or "").replace("\u2014", ", ").replace("\u2013", "-").replace("--", ", ")


def _deal(db: Session, cid: str, deal_id: int) -> CRMDeal:
    deal = db.scalars(scoped_select(CRMDeal, cid, CRMDeal.id == deal_id)).first()
    if deal is None:
        raise KeyError(f"Deal {deal_id} not found")
    return deal


def website_facts(db: Session, client_id: str, domain: str) -> tuple[list[dict[str, str]], str]:
    """(facts, origin). Real Website Reader when connected; practice fixtures otherwise."""
    cid = require_client_id(client_id)
    if not domain:
        return [], "none"
    conn = resolve_connector(db, cid, "crawl4ai")
    if not isinstance(conn, PracticeConnector):
        res = conn.fetch(client_id=cid, params={"url": f"https://{domain}"})
        facts = []
        for it in res.items[:3]:
            title = str(it.get("title") or "").strip()
            excerpt = str(it.get("excerpt") or "").strip()[:200]
            if title:
                facts.append({"fact": f"Site title: {title}", "source_url": str(it.get("url", ""))})
            if excerpt:
                facts.append({"fact": excerpt, "source_url": str(it.get("url", ""))})
        return facts, "live"
    path = FIXTURES_DIR / "website_facts.jsonl"
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            if row.get("domain") == domain and row.get("target_client") in (cid, "both", None):
                return list(row.get("facts", [])), "sample"
    return [], "sample"


def _owner_for_deal(db: Session, cid: str, deal: CRMDeal):
    owner_key = (deal.account_owner or "").strip().lower()
    for u in list_teammates(db, cid):
        if owner_key and owner_key in (u.email.lower(), (u.name or "").lower(), u.team_role):
            return u
    return teammate_for_role(db, cid, "sales") or teammate_for_role(db, cid, "founder")


def make_pre_call_brief(
    db: Session,
    client_id: str,
    deal_id: int,
    *,
    ref: str,
    meeting_title: str = "",
    meeting_start: str = "",
    lead_message: str = "",
    notify: bool = True,
) -> dict[str, Any]:
    """Build (once per ``ref``) and attach a pre-call brief. Returns the brief and whether it was new."""
    cid = require_client_id(client_id)
    deal = _deal(db, cid, deal_id)
    from core.db.models import DealActivity

    existing = db.scalars(
        scoped_select(DealActivity, cid, DealActivity.source == "brief", DealActivity.external_id == f"brief:{ref}")
    ).first()
    if existing is not None:
        return {"created": False, "deal_id": deal.id, "brief": existing.summary, "activity_id": existing.id}

    domain = extract_company_domain(email=deal.contact_email or "", website_url=deal.domain or "")
    facts, facts_origin = website_facts(db, cid, domain)
    history = [f"{a['occurred_at'][:10] if a['occurred_at'] else ''} {a['kind']}: {a['subject']}".strip() for a in deal_timeline(db, cid, deal.id, limit=8)]
    out, ai_mode = HelperRunner(db, cid).run(
        "call_prep",
        {
            "title": f"{deal.company_name} call",
            "company_name": deal.company_name,
            "contact_name": deal.contact_name,
            "website_facts": facts,
            "deal_history": history,
            "lead_message": lead_message,
            "meeting_title": meeting_title,
        },
        prefer_real=True,
    )
    sections = {str(i.get("section")): i.get("points", []) for i in out.get("items", []) if isinstance(i, dict)}
    talking = sections.get("questions_to_ask") or []
    lines = [f"Pre-call brief: {deal.company_name}" + (f" ({meeting_start})" if meeting_start else ""), "", str(out.get("summary", ""))]
    if facts:
        lines += ["", "Website facts:"] + [f"- {f['fact']} ({f.get('source_url', '')})" for f in facts[:5]]
    else:
        lines += ["", "Website facts: none found."]
    lines += ["", "Deal history:"] + ([f"- {h}" for h in history[:5]] or ["- No earlier activity."])
    if talking:
        lines += ["", "Talking points:"] + [f"- {t}" for t in talking[:5]]
    brief = _clean_punctuation("\n".join(lines).strip())
    row, _ = log_activity(
        db, client_id=cid, deal=deal, kind="brief", source="brief", external_id=f"brief:{ref}",
        subject=f"Pre-call brief{': ' + meeting_title if meeting_title else ''}", summary=brief, actor="auto_l3:pre_call_research",
        metadata={"facts": facts, "facts_origin": facts_origin, "ai_mode": ai_mode, "meeting_start": meeting_start},
    )
    if not (deal.pre_call_brief or "").strip():
        deal.pre_call_brief = brief[:8000]
    if notify:
        owner = _owner_for_deal(db, cid, deal)
        send_text(db, client_id=cid, user=owner, kind="brief", text=html.escape(brief)[:3900], item_ref=f"brief.{deal.id}")
    db.flush()
    return {"created": True, "deal_id": deal.id, "brief": brief, "activity_id": row.id, "facts_origin": facts_origin}


def summarize_call(db: Session, client_id: str, deal_id: int, transcript: str, *, source: str = "transcript") -> dict[str, Any]:
    """Transcript -> summary + next steps + follow-up email draft in the Inbox (L2)."""
    cid = require_client_id(client_id)
    text = (transcript or "").strip()
    if len(text) < 20:
        raise ValueError("Paste the call transcript or notes (at least a few sentences).")
    deal = _deal(db, cid, deal_id)
    out, ai_mode = HelperRunner(db, cid).run(
        "call_summary",
        {"title": f"{deal.company_name} call", "transcript": text[:20000], "company_name": deal.company_name, "contact_name": deal.contact_name},
        prefer_real=True,
    )
    items = [i for i in out.get("items", []) if isinstance(i, dict)]
    steps = [i for i in items if i.get("type") == "next_step"]
    email = next((i for i in items if i.get("type") == "follow_up_email"), None) or {}
    body = _clean_punctuation(str(email.get("body") or "").strip())
    subject = _clean_punctuation(str(email.get("subject") or f"Notes from our call ({deal.company_name})"))
    summary = _clean_punctuation(str(out.get("summary") or ""))

    import hashlib

    digest = hashlib.sha1(text.encode("utf-8")).hexdigest()[:12]
    item_id = None
    if body and deal.contact_email:
        engine = WorkflowEngine(db, cid)
        find, created = engine.ingest_find(
            pillar="outbound", platform="gmail", external_id=f"call-followup-{deal.id}-{digest}",
            title=f"Follow-up after call: {deal.company_name}", body=summary, origin="manual",
            raw_json={"contact_email": deal.contact_email, "reply_subject": subject, "company_name": deal.company_name, "deal_id": deal.id},
        )
        existing = db.scalars(scoped_select(InboxItemRecord, cid, InboxItemRecord.source_ref == f"call:{deal.id}:{digest}")).first()
        if existing is not None:
            item_id = existing.id
        else:
            opp = engine.score_find(find, score=8, reasons=["Follow-up after a call"], matched_service="", tier=2, assigned_owner="sales")
            draft = engine.save_draft(opp, kind="email", text=body, ai_mode=ai_mode, checks_passed={
                "confidence": float(out.get("confidence", 0.5) or 0.5),
                "source_text": text[:4000],
            })
            item = engine.push_to_inbox(
                opp, draft, assignee="sales", priority=7, channel_label=deal.contact_email,
                source_ref=f"call:{deal.id}:{digest}", safety_flags=["call_follow_up"],
                workflow_name="", task_key="call_followups", auto_dispatch_if_earned=False,
            )
            item_id = item.id
    log_activity(
        db, client_id=cid, deal=deal, kind="call_summary", source="call_summary", external_id=f"call:{deal.id}:{digest}",
        subject="Call summary", summary=summary + ("\nNext steps:\n" + "\n".join(f"- {s.get('text', '')}" for s in steps) if steps else ""),
        actor=source, metadata={
            "ai_mode": ai_mode,
            "next_steps": steps,
            "decisions": [i for i in items if i.get("type") == "decision"],
            "follow_up_subject": subject,
            "follow_up_body": body,
            "inbox_item_id": item_id,
        },
    )
    db.flush()
    return {
        "deal_id": deal.id,
        "summary": summary,
        "next_steps": steps,
        "follow_up_subject": subject,
        "follow_up_body": body,
        "inbox_item_id": item_id,
        "ai_mode": ai_mode,
    }


def on_calcom_booking(db: Session, deal: CRMDeal, payload: dict[str, Any]) -> dict[str, Any]:
    """Cal.com booking -> Inbound Desk lead (booked) + pre-call brief to the owner. Idempotent per booking uid."""
    from core.db.models import InboundLead
    from core.inbound.desk import capture_lead, mark_booked

    cid = deal.entity_id
    data = payload.get("payload") if isinstance(payload.get("payload"), dict) else payload
    uid = str(data.get("uid") or data.get("bookingId") or f"deal-{deal.id}")
    responses = data.get("responses") if isinstance(data.get("responses"), dict) else {}
    notes = responses.get("notes") or data.get("description") or ""
    if isinstance(notes, dict):
        notes = notes.get("value", "")
    lead = None
    if deal.contact_email:
        lead = db.scalars(
            scoped_select(InboundLead, cid, InboundLead.contact_email == deal.contact_email.lower()).order_by(InboundLead.id.desc())
        ).first()
    if lead is not None:
        mark_booked(db, cid, lead.id)
    else:
        lead = capture_lead(
            db, cid, source="calcom", name=deal.contact_name, email=deal.contact_email, company=deal.company_name,
            service="", inquiry_type="book_a_call", message=str(notes or f"Booked a call: {data.get('title') or ''}").strip() or "Booked a call.",
            origin="live", external_ref=uid, commit=False,
        )
    if lead.deal_id is None:
        lead.deal_id = deal.id
    brief = make_pre_call_brief(
        db, cid, deal.id, ref=f"calcom:{uid}", meeting_title=str(data.get("title") or ""),
        meeting_start=str(data.get("startTime") or ""), lead_message=lead.message,
    )
    db.commit()
    return {"lead_id": lead.id, "brief_created": brief.get("created", False)}


def list_calls_and_briefs(db: Session, client_id: str, *, limit: int = 50) -> dict[str, Any]:
    """List deals plus recent pre-call briefs and call summaries for the Calls & Briefs studio."""
    from sqlalchemy import desc

    from core.db.models import DealActivity

    cid = require_client_id(client_id)
    deals = db.scalars(
        scoped_select(CRMDeal, cid).order_by(desc(CRMDeal.updated_at), desc(CRMDeal.id)).limit(limit)
    ).all()
    deal_map = {d.id: d for d in deals}

    acts = db.scalars(
        scoped_select(DealActivity, cid, DealActivity.kind.in_(("brief", "call_summary")))
        .order_by(desc(DealActivity.occurred_at), desc(DealActivity.id))
        .limit(limit * 2)
    ).all()

    briefs: list[dict[str, Any]] = []
    call_summaries: list[dict[str, Any]] = []
    for a in acts:
        d = deal_map.get(a.deal_id) or db.get(CRMDeal, a.deal_id)
        meta = a.metadata_json or {}
        base = {
            "activity_id": a.id,
            "deal_id": a.deal_id,
            "company_name": d.company_name if d else "",
            "contact_name": d.contact_name if d else "",
            "contact_email": d.contact_email if d else "",
            "subject": a.subject,
            "summary": a.summary,
            "occurred_at": a.occurred_at.isoformat() if a.occurred_at else None,
        }
        if a.kind == "brief":
            briefs.append({
                **base,
                "facts": list(meta.get("facts") or []),
                "facts_origin": str(meta.get("facts_origin") or "sample"),
                "ai_mode": str(meta.get("ai_mode") or "practice"),
                "meeting_start": str(meta.get("meeting_start") or ""),
            })
        else:
            iid = meta.get("inbox_item_id")
            item = db.get(InboxItemRecord, int(iid)) if iid else None
            call_summaries.append({
                **base,
                "next_steps": list(meta.get("next_steps") or []),
                "decisions": list(meta.get("decisions") or []),
                "ai_mode": str(meta.get("ai_mode") or "practice"),
                "follow_up_subject": str(meta.get("follow_up_subject") or ""),
                "follow_up_body": str(meta.get("follow_up_body") or ""),
                "inbox_item_id": int(iid) if iid else None,
                "inbox_status": item.decision if item else "",
            })

    return {
        "entity_id": cid,
        "deals": [
            {
                "id": d.id,
                "company_name": d.company_name,
                "contact_name": d.contact_name,
                "contact_email": d.contact_email,
                "domain": d.domain,
                "stage": d.stage,
                "pre_call_brief": d.pre_call_brief,
                "cal_booking_uid": d.cal_booking_uid,
            }
            for d in deals
        ],
        "briefs": briefs,
        "call_summaries": call_summaries,
    }
