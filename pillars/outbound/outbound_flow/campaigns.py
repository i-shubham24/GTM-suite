"""Campaigns & Sequences (Sprint 5):

- First email per campaign is ALWAYS L2 (human approval + 20-sample pilot gate).
- Follow-ups (steps 2-4) are L3-eligible once the 20-sample pilot gate passes, and
  automatically stop on reply or suppression.
- Every send routes through ``core.workflow.inbox_service.approve_inbox_item`` to
  the ``instantly`` connector (InstantlyRealConnector or PracticeConnector), never raw SMTP.
"""

from __future__ import annotations

import re
from datetime import timedelta
from typing import Any

from sqlalchemy.orm import Session

from core.ai.runner import HelperRunner
from core.db.models import (
    DraftRecord,
    FindRecord,
    InboxItemRecord,
    OpportunityRecord,
    SendRecord,
    SourceRecord,
    SuppressionEntry,
)
from core.models.scope import require_client_id, scoped_select, verify_client_record
from core.workflow.accuracy import assert_send_allowed, get_level, maybe_sample_spot_check
from core.workflow.engine import WorkflowEngine
from core.workflow.inbox_service import approve_inbox_item, reject_inbox_item, update_inbox_draft
from pillars.outbound.outbound_flow.common import (
    OWNER,
    PILLAR,
    SAMPLE_SIZE,
    SRC_CAMPAIGN,
    TASK_SEQUENCE,
    WORKFLOW_FIND,
    as_utc,
    clean_copy,
    get_settings,
    iso,
    parse_iso,
    raw_update,
    utcnow,
)
from pillars.outbound.outbound_flow.leads import VERIFIED_STATUSES
from pillars.outbound.outbound_flow.sequences import FOLLOWUP_WAIT_DAYS, validate_email_step, write_sequence

_STEP_RE = re.compile(r"^campaign:(\d+):step:(\d+)$")




def counts_as_sent(item: InboxItemRecord) -> bool:
    """Whether an outbound email step really went out (or was simulated in Practice).

    A manual hand-off is copy-ready text that may never have been emailed, so it must not start
    the follow-up clock; a Practice send is a simulation of the whole sequence with no real mail.
    """
    return item.decision == "sent" or (item.decision == "handed_off" and item.send_mode == "practice")

def _campaign_step_items(db: Session, client_id: str, campaign_id: int) -> list[InboxItemRecord]:
    prefix = f"campaign:{campaign_id}:"
    return db.scalars(
        scoped_select(
            InboxItemRecord,
            client_id,
            InboxItemRecord.pillar == PILLAR,
            InboxItemRecord.source_ref.like(f"{prefix}%"),
        ).order_by(InboxItemRecord.id.asc())
    ).all()


def _campaign_dict(db: Session, row: SourceRecord) -> dict[str, Any]:
    cfg = row.config_json or {}
    items = _campaign_step_items(db, row.client_id, row.id)
    step1_items = [it for it in items if (it.source_ref or "").endswith(":step:1")]
    approved_step1 = sum(1 for it in step1_items if it.decision in ("sent", "handed_off", "approved"))
    pending_step1 = sum(1 for it in step1_items if it.decision == "pending")
    followup_sent = sum(
        1 for it in items if ":step:" in (it.source_ref or "") and not (it.source_ref or "").endswith(":step:1") and it.decision in ("sent", "handed_off")
    )
    pilot_size = int(cfg.get("pilot_sample_size", SAMPLE_SIZE))
    pilot_passed = approved_step1 >= pilot_size
    status = str(cfg.get("status") or ("active" if pilot_passed else "pilot"))
    if not row.active:
        status = "paused"
    elif status == "pilot" and pilot_passed:
        status = "active"

    return {
        "id": row.id,
        "name": cfg.get("name", row.query),
        "icp_id": cfg.get("icp_id"),
        "sending_domain": cfg.get("sending_domain", ""),
        "domain_warmed": bool(cfg.get("domain_warmed", True)),
        "instantly_campaign_id": cfg.get("instantly_campaign_id", ""),
        "daily_limit": int(cfg.get("daily_limit", 50)),
        "active": bool(row.active),
        "status": status,
        "pilot_sample_size": pilot_size,
        "pilot_approved_count": approved_step1,
        "pilot_remaining": max(0, pilot_size - approved_step1),
        "pilot_gate_passed": pilot_passed,
        "enrolled_count": len(step1_items),
        "pending_approval_count": pending_step1,
        "followup_sent_count": followup_sent,
        "created_at": iso(row.created_at),
    }


def create_campaign(
    db: Session,
    client_id: str,
    *,
    name: str,
    icp_id: int | None = None,
    sending_domain: str = "",
    domain_warmed: bool = True,
    instantly_campaign_id: str = "",
    daily_limit: int = 50,
) -> dict[str, Any]:
    cid = require_client_id(client_id)
    clean_name = (name or "").strip()
    if not clean_name:
        raise ValueError("Give the campaign a name.")
    settings = get_settings(db, cid)
    domain = (sending_domain or settings.get("default_sending_domain") or "").strip().lower()
    row = SourceRecord(
        client_id=cid,
        pillar=PILLAR,
        source_type=SRC_CAMPAIGN,
        query=clean_name[:120],
        schedule="manual",
        active=True,
        config_json={
            "name": clean_name[:120],
            "icp_id": icp_id,
            "sending_domain": domain[:120],
            "domain_warmed": bool(domain_warmed),
            "instantly_campaign_id": (instantly_campaign_id or "").strip()[:120],
            "daily_limit": max(1, min(500, int(daily_limit))),
            "status": "pilot",
            "pilot_sample_size": SAMPLE_SIZE,
        },
    )
    db.add(row)
    db.flush()
    return _campaign_dict(db, row)


def list_campaigns(db: Session, client_id: str) -> list[dict[str, Any]]:
    cid = require_client_id(client_id)
    rows = db.scalars(
        scoped_select(SourceRecord, cid, SourceRecord.pillar == PILLAR, SourceRecord.source_type == SRC_CAMPAIGN).order_by(
            SourceRecord.id.desc()
        )
    ).all()
    return [_campaign_dict(db, r) for r in rows]


def get_campaign(db: Session, client_id: str, campaign_id: int) -> dict[str, Any]:
    cid = require_client_id(client_id)
    row = verify_client_record(db, SourceRecord, campaign_id, cid)
    if row is None or row.source_type != SRC_CAMPAIGN:
        raise KeyError(f"Campaign {campaign_id} not found for this client")
    return _campaign_dict(db, row)


def update_campaign(db: Session, client_id: str, campaign_id: int, patch: dict[str, Any]) -> dict[str, Any]:
    cid = require_client_id(client_id)
    row = verify_client_record(db, SourceRecord, campaign_id, cid)
    if row is None or row.source_type != SRC_CAMPAIGN:
        raise KeyError(f"Campaign {campaign_id} not found for this client")
    cfg = dict(row.config_json or {})
    if patch.get("name"):
        cfg["name"] = str(patch["name"]).strip()[:120]
        row.query = cfg["name"]
    if "sending_domain" in patch and patch["sending_domain"] is not None:
        cfg["sending_domain"] = str(patch["sending_domain"]).strip().lower()[:120]
    if "domain_warmed" in patch and patch["domain_warmed"] is not None:
        cfg["domain_warmed"] = bool(patch["domain_warmed"])
    if "instantly_campaign_id" in patch and patch["instantly_campaign_id"] is not None:
        cfg["instantly_campaign_id"] = str(patch["instantly_campaign_id"]).strip()[:120]
    if "daily_limit" in patch and patch["daily_limit"] is not None:
        cfg["daily_limit"] = max(1, min(500, int(patch["daily_limit"])))
    if "active" in patch and patch["active"] is not None:
        row.active = bool(patch["active"])
        cfg["status"] = "active" if row.active and _campaign_dict(db, row)["pilot_gate_passed"] else ("pilot" if row.active else "paused")
    row.config_json = cfg
    db.flush()
    return _campaign_dict(db, row)


def enroll_leads_in_campaign(
    db: Session,
    client_id: str,
    campaign_id: int,
    *,
    opportunity_ids: list[int] | None = None,
    limit: int = 25,
    prefer_real_ai: bool = True,
) -> dict[str, Any]:
    """Generate 4-step sequences for qualified, verified, non-suppressed leads and queue Step 1 at L2."""
    cid = require_client_id(client_id)
    camp = get_campaign(db, cid, campaign_id)
    if not camp["active"]:
        raise ValueError("Campaign is paused. Resume it before enrolling leads.")
    if not camp["domain_warmed"]:
        raise ValueError("Sending domain is not marked warmed. Warm the domain before enrolling leads.")

    if opportunity_ids:
        opps = [
            o
            for oid in opportunity_ids
            if (o := verify_client_record(db, OpportunityRecord, oid, cid)) is not None and o.pillar == PILLAR
        ]
    else:
        opps = db.scalars(
            scoped_select(
                OpportunityRecord,
                cid,
                OpportunityRecord.pillar == PILLAR,
                OpportunityRecord.status == "qualified",
            )
            .order_by(OpportunityRecord.score.desc(), OpportunityRecord.id.asc())
            .limit(limit)
        ).all()

    engine = WorkflowEngine(db, cid)
    runner = HelperRunner(db, cid)
    enrolled: list[dict[str, Any]] = []
    blocked: list[dict[str, Any]] = []

    for opp in opps:
        find = db.get(FindRecord, opp.find_id)
        if find is None:
            continue
        raw = dict(find.raw_json or {})
        if raw.get("record_kind") == "outbound_reply":
            continue
        email = str(raw.get("contact_email") or "").strip().lower()
        email_status = str(raw.get("email_status") or "").strip().lower()
        email_verified = bool(raw.get("email_verified", False))

        # Hard rule: 0 unverified emails ever enter a sequence/campaign
        if not email or not email_verified or email_status not in VERIFIED_STATUSES:
            blocked.append({"opportunity_id": opp.id, "email": email, "reason": "unverified_email"})
            continue

        # Hard rule: 0 suppressed contacts ever enter a sequence/campaign
        sup = db.scalars(scoped_select(SuppressionEntry, cid, SuppressionEntry.email == email)).first()
        if sup is not None:
            blocked.append({"opportunity_id": opp.id, "email": email, "reason": f"suppressed:{sup.reason}"})
            continue

        gate = raw.get("gate") or {}
        if gate.get("dedup_matched"):
            blocked.append({"opportunity_id": opp.id, "email": email, "reason": "duplicate_domain"})
            continue

        if raw.get("campaign_id") and int(raw["campaign_id"]) == campaign_id:
            existing_inbox = db.scalars(
                scoped_select(InboxItemRecord, cid, InboxItemRecord.opportunity_id == opp.id)
            ).first()
            if existing_inbox is not None:
                continue

        if opp.status == "skipped":
            blocked.append({"opportunity_id": opp.id, "email": email, "reason": "skipped_lead"})
            continue

        seq = write_sequence(
            db, cid, find, opp, prefer_real=prefer_real_ai, runner=runner, include_call_brief=False
        )
        step1 = seq["steps"][0]

        if opp.status in ("found", "qualified", "rejected"):
            draft = engine.save_draft(
                opp,
                kind="email",
                text=step1["body"],
                ai_mode=seq["ai_mode"],
                checks_passed={
                    "confidence": seq["confidence"],
                    "confidence_reasons": seq["confidence_reasons"],
                    "warnings": seq["warnings"],
                    "source_text": seq["source_text"],
                    "subject": step1["subject"],
                    "step": 1,
                    "campaign_id": campaign_id,
                    "step_checks": step1["checks"],
                },
            )
        else:
            draft = db.scalars(
                scoped_select(DraftRecord, cid, DraftRecord.opportunity_id == opp.id).order_by(DraftRecord.id.desc())
            ).first()
            if draft is None:
                continue

        raw_update(
            find,
            campaign_id=campaign_id,
            sequence_steps=seq["steps"],
            call_brief=seq["call_brief"],
            sent_steps=list(raw.get("sent_steps") or []),
            sequence_stopped=False,
            stop_reason="",
        )

        human_only = not bool(gate.get("may_ai_speak", True))
        flags = ["outbound_sequence", f"campaign_{campaign_id}"]
        if human_only:
            flags.append("human_only_gate")

        # First email per campaign is ALWAYS L2 (auto_dispatch_if_earned=False)
        inbox = engine.push_to_inbox(
            opp,
            draft,
            assignee=OWNER,
            priority=max(1, min(10, opp.score)),
            channel_label=email,
            source_ref=f"campaign:{campaign_id}:step:1",
            safety_flags=flags,
            workflow_name=WORKFLOW_FIND,
            auto_dispatch_if_earned=False,
            human_only=human_only,
            task_key=TASK_SEQUENCE,
        )
        # Ensure first email stays L2 pending human approval regardless of global level
        if inbox.decision == "pending":
            inbox.automation_level = "L2"

        enrolled.append(
            {
                "opportunity_id": opp.id,
                "inbox_id": inbox.id,
                "email": email,
                "company_name": raw.get("company_name", ""),
                "subject": step1["subject"],
                "automation_level": "L2",
                "checks": step1["checks"],
            }
        )

    db.flush()
    return {
        "campaign": get_campaign(db, cid, campaign_id),
        "enrolled_count": len(enrolled),
        "blocked_count": len(blocked),
        "enrolled": enrolled,
        "blocked": blocked,
    }


def list_campaign_queue(db: Session, client_id: str, campaign_id: int) -> list[dict[str, Any]]:
    cid = require_client_id(client_id)
    get_campaign(db, cid, campaign_id)
    items = _campaign_step_items(db, cid, campaign_id)
    out: list[dict[str, Any]] = []
    for it in items:
        if not (it.source_ref or "").endswith(":step:1"):
            continue
        opp = db.get(OpportunityRecord, it.opportunity_id) if it.opportunity_id else None
        find = db.get(FindRecord, opp.find_id) if opp else None
        draft = db.get(DraftRecord, it.draft_id) if it.draft_id else None
        raw = (find.raw_json or {}) if find else {}
        checks = (draft.checks_passed_json or {}) if draft else {}
        body = (it.edited_text or "").strip() or it.draft_text
        subject = str(checks.get("subject") or it.title)
        out.append(
            {
                "inbox_id": it.id,
                "opportunity_id": it.opportunity_id,
                "find_id": find.id if find else None,
                "company_name": raw.get("company_name", it.title),
                "contact_name": raw.get("contact_name", ""),
                "contact_email": it.channel_label,
                "email_verified": bool(raw.get("email_verified", False)),
                "subject": subject,
                "body": body,
                "word_count": len(body.split()),
                "steps": list(raw.get("sequence_steps") or []),
                "sent_steps": list(raw.get("sent_steps") or []),
                "sequence_stopped": bool(raw.get("sequence_stopped", False)),
                "stop_reason": raw.get("stop_reason", ""),
                "personal_fact": (raw.get("facts") or [""])[0],
                "score": opp.score if opp else it.intent_score,
                "decision": it.decision,
                "send_mode": it.send_mode,
                "origin": it.origin,
                "ai_mode": it.ai_mode,
                "automation_level": it.automation_level,
                "violations": list(it.violations_json or []),
                "publish_result": dict(it.publish_result_json or {}),
                "created_at": iso(it.created_at),
            }
        )
    return out


def edit_sequence_draft(db: Session, client_id: str, inbox_id: int, text: str) -> dict[str, Any]:
    cid = require_client_id(client_id)
    item = verify_client_record(db, InboxItemRecord, inbox_id, cid)
    if item is None or item.pillar != PILLAR:
        raise KeyError(f"Outbound sequence item {inbox_id} not found")
    clean = clean_copy(text)
    updated = update_inbox_draft(db, item.id, clean)
    draft = db.get(DraftRecord, updated.draft_id) if updated.draft_id else None
    source_text = str(((draft.checks_passed_json if draft else {}) or {}).get("source_text") or updated.context_preview)
    subject = str(((draft.checks_passed_json if draft else {}) or {}).get("subject") or "")
    step_checks = validate_email_step(cid, clean, step=1, source_text=source_text, subject=subject)
    updated.violations_json = step_checks["violations"]
    db.flush()
    return {"inbox_id": updated.id, "body": clean, "checks": step_checks}


def redraft_sequence_draft(db: Session, client_id: str, inbox_id: int, *, note: str = "") -> dict[str, Any]:
    cid = require_client_id(client_id)
    item = verify_client_record(db, InboxItemRecord, inbox_id, cid)
    if item is None or item.pillar != PILLAR or not item.opportunity_id:
        raise KeyError(f"Outbound sequence item {inbox_id} not found")
    opp = db.get(OpportunityRecord, item.opportunity_id)
    find = db.get(FindRecord, opp.find_id) if opp else None
    if opp is None or find is None:
        raise KeyError("Opportunity not found for sequence item")
    seq = write_sequence(db, cid, find, opp, prefer_real=True, note=note)
    step1 = seq["steps"][0]
    raw_update(find, sequence_steps=seq["steps"])
    updated = update_inbox_draft(db, item.id, step1["body"], reviewer_notes=note or "Redrafted")
    updated.violations_json = step1["checks"]["violations"]
    db.flush()
    return {"inbox_id": updated.id, "subject": step1["subject"], "body": step1["body"], "checks": step1["checks"]}


def approve_campaign_email(
    db: Session,
    client_id: str,
    campaign_id: int,
    inbox_id: int,
    *,
    edited_text: str | None = None,
    reviewed_by: str = "operator",
    confirm_override: bool = False,
) -> dict[str, Any]:
    """Human L2 approval of Step 1 email; dispatches through inbox_service -> instantly connector."""
    cid = require_client_id(client_id)
    get_campaign(db, cid, campaign_id)
    item = verify_client_record(db, InboxItemRecord, inbox_id, cid)
    if item is None or item.pillar != PILLAR:
        raise KeyError(f"Inbox item {inbox_id} not found")
    if not (item.source_ref or "").startswith(f"campaign:{campaign_id}:"):
        raise ValueError("Inbox item does not belong to this campaign.")

    opp = db.get(OpportunityRecord, item.opportunity_id) if item.opportunity_id else None
    find = db.get(FindRecord, opp.find_id) if opp else None
    if find is not None:
        raw = find.raw_json or {}
        if not raw.get("email_verified"):
            raise ValueError("Blocked: contact email is not verified.")

    final_body = clean_copy(edited_text) if (edited_text and edited_text.strip()) else ((item.edited_text or "").strip() or item.draft_text)
    draft = db.get(DraftRecord, item.draft_id) if item.draft_id else None
    source_text = str(((draft.checks_passed_json if draft else {}) or {}).get("source_text") or item.context_preview)
    subject = str(((draft.checks_passed_json if draft else {}) or {}).get("subject") or "")
    step_checks = validate_email_step(cid, final_body, step=1, source_text=source_text, subject=subject)
    if not step_checks["passed"]:
        codes = ", ".join(v["code"] for v in step_checks["violations"])
        raise ValueError(f"Email failed checks ({codes}): {step_checks['violations'][0]['message']}")

    updated = approve_inbox_item(
        db,
        item.id,
        edited_text=final_body,
        publish_now=True,
        reviewed_by=reviewed_by,
        confirm_override=confirm_override,
        commit=False,
    )
    if find is not None and counts_as_sent(updated):
        raw = dict(find.raw_json or {})
        sent_steps = list(raw.get("sent_steps") or [])
        if 1 not in sent_steps:
            sent_steps.append(1)
        raw_update(find, sent_steps=sent_steps, last_step_sent_at=iso(utcnow()))

    camp = get_campaign(db, cid, campaign_id)
    db.flush()
    return {
        "inbox_id": updated.id,
        "decision": updated.decision,
        "send_mode": updated.send_mode,
        "publish_result": dict(updated.publish_result_json or {}),
        "campaign": camp,
    }


def reject_campaign_email(db: Session, client_id: str, campaign_id: int, inbox_id: int, *, reason: str = "") -> dict[str, Any]:
    cid = require_client_id(client_id)
    get_campaign(db, cid, campaign_id)
    item = verify_client_record(db, InboxItemRecord, inbox_id, cid)
    if item is None or not (item.source_ref or "").startswith(f"campaign:{campaign_id}:"):
        raise KeyError(f"Inbox item {inbox_id} not found for campaign {campaign_id}")
    updated = reject_inbox_item(db, item.id, reason=reason or "Skipped by operator")
    return {"inbox_id": updated.id, "decision": updated.decision}


def batch_approve_campaign(
    db: Session,
    client_id: str,
    campaign_id: int,
    *,
    limit: int = 20,
    reviewed_by: str = "operator",
) -> dict[str, Any]:
    """Batch-approve pending Step 1 emails ONLY AFTER the 20-sample pilot gate has passed."""
    cid = require_client_id(client_id)
    camp = get_campaign(db, cid, campaign_id)
    if not camp["pilot_gate_passed"]:
        raise ValueError(
            f"Pilot gate active: approve {camp['pilot_sample_size']} first-email samples one by one before batch approval "
            f"({camp['pilot_approved_count']}/{camp['pilot_sample_size']} approved)."
        )
    pending = [
        it
        for it in _campaign_step_items(db, cid, campaign_id)
        if (it.source_ref or "").endswith(":step:1") and it.decision == "pending"
    ][:limit]
    approved_ids: list[int] = []
    errors: list[dict[str, Any]] = []
    for it in pending:
        try:
            res = approve_campaign_email(db, cid, campaign_id, it.id, reviewed_by=reviewed_by)
            approved_ids.append(res["inbox_id"])
        except Exception as exc:  # noqa: BLE001
            errors.append({"inbox_id": it.id, "error": str(exc)})
    return {"approved_count": len(approved_ids), "approved_ids": approved_ids, "errors": errors, "campaign": get_campaign(db, cid, campaign_id)}


def run_campaign_followups(
    db: Session,
    client_id: str,
    campaign_id: int,
    *,
    force_due: bool = False,
    require_pilot_gate: bool = True,
) -> dict[str, Any]:
    """Run L3 follow-ups (steps 2-4) via inbox_service -> instantly; stop immediately on reply or suppression."""
    cid = require_client_id(client_id)
    camp = get_campaign(db, cid, campaign_id)
    if not camp["active"]:
        raise ValueError("Campaign is paused.")
    if require_pilot_gate and not camp["pilot_gate_passed"]:
        raise ValueError(
            f"Pilot gate active: approve {camp['pilot_sample_size']} first-email samples before running L3 follow-ups "
            f"({camp['pilot_approved_count']}/{camp['pilot_sample_size']} approved)."
        )

    assert_send_allowed(db, cid, WORKFLOW_FIND)
    level, _threshold = get_level(db, cid, TASK_SEQUENCE)
    if level == "L1":
        return {"sent_count": 0, "stopped_count": 0, "skipped_count": 0, "detail": "Task cold_sequences is set to L1 (assist only)."}

    now = utcnow()
    step1_items = [it for it in _campaign_step_items(db, cid, campaign_id) if (it.source_ref or "").endswith(":step:1")]

    sent_results: list[dict[str, Any]] = []
    stopped_results: list[dict[str, Any]] = []
    skipped_results: list[dict[str, Any]] = []

    for s1 in step1_items:
        if not s1.opportunity_id:
            continue
        opp = db.get(OpportunityRecord, s1.opportunity_id)
        find = db.get(FindRecord, opp.find_id) if opp else None
        if opp is None or find is None:
            continue
        raw = dict(find.raw_json or {})
        email = str(raw.get("contact_email") or s1.channel_label or "").strip().lower()
        sent_steps = [int(x) for x in (raw.get("sent_steps") or [])]

        if 1 not in sent_steps or not counts_as_sent(s1):
            skipped_results.append({"opportunity_id": opp.id, "reason": "step_1_not_sent"})
            continue

        # Stop immediately if suppressed
        sup = db.scalars(scoped_select(SuppressionEntry, cid, SuppressionEntry.email == email)).first() if email else None
        if sup is not None:
            raw_update(find, sequence_stopped=True, stop_reason=f"suppressed:{sup.reason}")
            stopped_results.append({"opportunity_id": opp.id, "email": email, "reason": f"suppressed:{sup.reason}"})
            continue

        # Stop immediately if prospect replied or sequence stopped
        if opp.status in ("replied", "won", "lost", "rejected") or raw.get("sequence_stopped") or raw.get("replied"):
            reason = str(raw.get("stop_reason") or opp.status)
            raw_update(find, sequence_stopped=True, stop_reason=reason)
            stopped_results.append({"opportunity_id": opp.id, "email": email, "reason": reason})
            continue

        steps_data = list(raw.get("sequence_steps") or [])
        next_step_obj = next((st for st in steps_data if int(st.get("step", 0)) >= 2 and int(st["step"]) not in sent_steps), None)
        if next_step_obj is None:
            skipped_results.append({"opportunity_id": opp.id, "reason": "sequence_complete"})
            continue

        next_step = int(next_step_obj["step"])
        wait_days = int(next_step_obj.get("wait_days") or FOLLOWUP_WAIT_DAYS[min(next_step - 2, len(FOLLOWUP_WAIT_DAYS) - 1)])
        last_at = parse_iso(raw.get("last_step_sent_at")) or as_utc(s1.published_at) or as_utc(s1.decided_at)
        if not force_due and last_at is not None and (now - last_at) < timedelta(days=wait_days):
            skipped_results.append({"opportunity_id": opp.id, "reason": f"waiting_{wait_days}d"})
            continue

        fu_ref = f"campaign:{campaign_id}:opp:{opp.id}:step:{next_step}"
        existing_fu = db.scalars(
            scoped_select(InboxItemRecord, cid, InboxItemRecord.source_ref == fu_ref)
        ).first()
        if existing_fu is not None and counts_as_sent(existing_fu):
            skipped_results.append({"opportunity_id": opp.id, "reason": "already_sent_idempotent"})
            continue
        if existing_fu is not None and existing_fu.decision == "handed_off":
            skipped_results.append({"opportunity_id": opp.id, "reason": "waiting_manual_send"})
            continue

        if existing_fu is None:
            fu_item = InboxItemRecord(
                client_id=cid,
                draft_id=s1.draft_id,
                opportunity_id=None,  # keeps Step 1's InboxItem uniqueness & separate idempotency key
                pillar=PILLAR,
                source_ref=fu_ref,
                platform="email",
                channel_label=email,
                source_url=find.url,
                title=f"{next_step_obj.get('subject', 'Follow-up')} ({raw.get('company_name', '')})"[:510],
                context_preview=s1.context_preview,
                draft_text=str(next_step_obj.get("body") or ""),
                intent_score=opp.score,
                safety_flags_json=["outbound_followup", f"campaign_{campaign_id}", f"step_{next_step}"],
                origin=find.origin,
                ai_mode=s1.ai_mode,
                send_mode="not_sent",
                assignee=OWNER,
                priority=opp.score,
                decision="pending",
                workflow=WORKFLOW_FIND,
                task_key=TASK_SEQUENCE,
                confidence=float(s1.confidence or 0.9),
                automation_level="L3",
            )
            db.add(fu_item)
            db.flush()
        else:
            fu_item = existing_fu

        # A savepoint per follow-up: if one fails its checks, emails already sent earlier in this
        # loop keep their SendRecord (and idempotency key) instead of being rolled back and resent.
        try:
            with db.begin_nested():
                updated = approve_inbox_item(
                    db,
                    fu_item.id,
                    publish_now=True,
                    reviewed_by="auto_l3:cold_sequences",
                    confirm_override=True,
                    commit=False,
                )
        except (ValueError, PermissionError) as exc:
            skipped_results.append({"opportunity_id": opp.id, "reason": f"blocked: {str(exc)[:120]}"})
            continue
        if counts_as_sent(updated):
            sent_steps.append(next_step)
            raw_update(find, sent_steps=sent_steps, last_step_sent_at=iso(now))
            maybe_sample_spot_check(db, updated, TASK_SEQUENCE)
            sent_results.append(
                {
                    "opportunity_id": opp.id,
                    "inbox_id": updated.id,
                    "email": email,
                    "step": next_step,
                    "send_mode": updated.send_mode,
                    "decision": updated.decision,
                }
            )
        else:
            skipped_results.append({"opportunity_id": opp.id, "reason": f"decision_{updated.decision}"})

    db.flush()
    return {
        "campaign_id": campaign_id,
        "sent_count": len(sent_results),
        "stopped_count": len(stopped_results),
        "skipped_count": len(skipped_results),
        "sent": sent_results,
        "stopped": stopped_results,
        "skipped": skipped_results,
    }
