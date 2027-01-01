"""Sprint 1 accuracy system (Section D items 2-11).

- Automation levels per client and task (L1 assist, L2 one-tap approve, L3 auto + spot-check)
- Confidence routing: L3 only when level == L3, confidence >= threshold, validators pass,
  the second-opinion check agrees and no human-only trigger fires. Everything else waits in the Inbox.
- Kill switches (global "stop all sending" and per-workflow pause), checked before every send
- Spot-check queue with automatic demotion (> 2% errors over the last 50 checks)
- Edit capture (before/after pairs), monitoring alerts, daily AI cost cap, and the accuracy view
"""

from __future__ import annotations

import random
import re
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from core.db.models import (
    AICallRecord,
    AlertRecord,
    AutoApproveRule,
    AutomationLevel,
    ControlFlag,
    DraftRecord,
    EditPair,
    EntityRecord,
    EvalResult,
    FindRecord,
    InboxItemRecord,
    OpportunityRecord,
    SendRecord,
    SpotCheck,
)
from core.models.scope import require_client_id, scoped_select
from core.workflow.tasks import (
    HELPER_TASK,
    SCAN_TASK_PILLAR,
    TASKS,
    TASKS_BY_KEY,
    VALID_LEVELS,
    default_level,
    default_threshold,
    owner_label,
    task_for_workflow,
)
from core.workflow.validators import ValidationResult, validate_draft

GLOBAL_SCOPE = "*"
STOP_ALL_FLAG = "stop_all_sending"
SPOT_CHECK_RATE = 0.10
DEMOTION_ERROR_RATE = 0.02
DEMOTION_WINDOW = 50

# Injected in tests for deterministic sampling.
_rng = random.Random()


class SendingStopped(ValueError):
    """Raised when a kill switch blocks a send."""


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _week_label(dt: datetime | None = None) -> str:
    d = dt or _utcnow()
    iso = d.isocalendar()
    return f"{iso[0]}-W{iso[1]:02d}"


def _week_start() -> datetime:
    now = _utcnow()
    return (now - timedelta(days=now.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)


# ---------------------------------------------------------------- monitoring alerts


def raise_alert(db: Session, *, client_id: str, kind: str, message: str, severity: str = "warning") -> AlertRecord:
    """Log an alert and push it to Telegram (practice connector just logs it)."""
    delivered = "practice_log"
    if client_id and client_id != GLOBAL_SCOPE:
        try:
            from core.connectors.factory import resolve_connector

            res = resolve_connector(db, client_id, "telegram").send(
                client_id=client_id, payload={"text": f"[{severity.upper()}] {message}"}
            )
            if res.error:
                delivered = "failed"
            elif res.send_mode == "api" and res.confirmed:
                delivered = "telegram"
        except Exception:  # noqa: BLE001
            delivered = "failed"
    row = AlertRecord(client_id=client_id or GLOBAL_SCOPE, kind=kind, severity=severity, message=message[:2000], delivered_via=delivered)
    db.add(row)
    db.flush()
    return row


def list_alerts(db: Session, client_id: str, limit: int = 30) -> list[dict[str, Any]]:
    cid = require_client_id(client_id)
    rows = db.scalars(
        select(AlertRecord)
        .where(AlertRecord.client_id.in_((cid, GLOBAL_SCOPE)))
        .order_by(desc(AlertRecord.id))
        .limit(limit)
    ).all()
    return [
        {
            "id": a.id,
            "client_id": a.client_id,
            "kind": a.kind,
            "severity": a.severity,
            "message": a.message,
            "delivered_via": a.delivered_via,
            "created_at": a.created_at.isoformat() if a.created_at else None,
        }
        for a in rows
    ]


# ---------------------------------------------------------------- kill switches


def _flag(db: Session, client_id: str, flag: str) -> ControlFlag | None:
    return db.scalars(select(ControlFlag).where(ControlFlag.client_id == client_id, ControlFlag.flag == flag)).first()


def _set_flag(db: Session, client_id: str, flag: str, active: bool, reason: str, set_by: str) -> ControlFlag:
    row = _flag(db, client_id, flag)
    if row is None:
        row = ControlFlag(client_id=client_id, flag=flag)
        db.add(row)
    row.active = bool(active)
    row.reason = reason.strip()
    row.set_by = set_by or "operator"
    row.updated_at = _utcnow()
    db.flush()
    return row


def is_sending_stopped(db: Session) -> bool:
    row = _flag(db, GLOBAL_SCOPE, STOP_ALL_FLAG)
    return bool(row and row.active)


def is_workflow_paused(db: Session, client_id: str, workflow: str) -> bool:
    if not workflow:
        return False
    row = _flag(db, require_client_id(client_id), f"pause:{workflow}")
    return bool(row and row.active)


def set_stop_all_sending(db: Session, *, active: bool, reason: str = "", set_by: str = "operator") -> dict[str, Any]:
    _set_flag(db, GLOBAL_SCOPE, STOP_ALL_FLAG, active, reason, set_by)
    raise_alert(
        db,
        client_id=GLOBAL_SCOPE,
        kind="kill_switch",
        severity="critical" if active else "info",
        message=("All sending STOPPED" if active else "Sending resumed") + f" by {set_by}. {reason}".rstrip(),
    )
    db.commit()
    return {"stop_all_sending": bool(active), "reason": reason, "set_by": set_by}


def set_workflow_pause(db: Session, *, client_id: str, workflow: str, paused: bool, reason: str = "", set_by: str = "operator") -> dict[str, Any]:
    from core.jobs.runner import WORKFLOW_PILLARS

    cid = require_client_id(client_id)
    if workflow not in WORKFLOW_PILLARS:
        raise ValueError(f"Unknown workflow '{workflow}'")
    _set_flag(db, cid, f"pause:{workflow}", paused, reason, set_by)
    raise_alert(
        db,
        client_id=cid,
        kind="kill_switch",
        severity="warning" if paused else "info",
        message=f"Workflow '{workflow}' {'paused' if paused else 'resumed'} by {set_by}. {reason}".rstrip(),
    )
    db.commit()
    return {"client_id": cid, "workflow": workflow, "paused": bool(paused)}


def ensure_first_boot_stop(db: Session) -> bool:
    """First production boot: turn "Stop all sending" on if the switch has never been set.

    Returns True when it switched sending off. Later boots never touch it, so a person's
    decision (on or off) always stands.
    """
    if _flag(db, GLOBAL_SCOPE, STOP_ALL_FLAG) is not None:
        return False
    set_stop_all_sending(
        db,
        active=True,
        reason="First boot: turn sending on in Settings once each connected service passes its live check.",
        set_by="system",
    )
    return True


def get_controls(db: Session, client_id: str) -> dict[str, Any]:
    from core.jobs.runner import WORKFLOW_PILLARS

    cid = require_client_id(client_id)
    stop = _flag(db, GLOBAL_SCOPE, STOP_ALL_FLAG)
    paused = [
        r.flag.split(":", 1)[1]
        for r in db.scalars(select(ControlFlag).where(ControlFlag.client_id == cid, ControlFlag.active.is_(True))).all()
        if r.flag.startswith("pause:")
    ]
    return {
        "client_id": cid,
        "stop_all_sending": bool(stop and stop.active),
        "stop_reason": stop.reason if stop else "",
        "stop_set_by": stop.set_by if stop else "",
        "paused_workflows": sorted(paused),
        "workflows": sorted(WORKFLOW_PILLARS.keys()),
    }


def assert_send_allowed(db: Session, client_id: str, workflow: str = "") -> None:
    """Checked before EVERY send. Raises SendingStopped when a kill switch is on."""
    if is_sending_stopped(db):
        raise SendingStopped("Sending is stopped for everyone (Stop all sending is on).")
    if workflow and is_workflow_paused(db, client_id, workflow):
        raise SendingStopped(f"Workflow '{workflow}' is paused; nothing from it can be sent.")


# ---------------------------------------------------------------- automation levels


def get_level(db: Session, client_id: str, task_key: str) -> tuple[str, float]:
    cid = require_client_id(client_id)
    if not task_key:
        return "L2", 0.8
    row = db.scalars(scoped_select(AutomationLevel, cid, AutomationLevel.task_key == task_key)).first()
    if row is None:
        return default_level(task_key), default_threshold(task_key)
    return row.level, float(row.confidence_threshold)


def set_level(
    db: Session,
    *,
    client_id: str,
    task_key: str,
    level: str,
    threshold: float | None = None,
    note: str = "",
    updated_by: str = "operator",
) -> AutomationLevel:
    cid = require_client_id(client_id)
    if task_key not in TASKS_BY_KEY:
        raise ValueError(f"Unknown task '{task_key}'")
    if level not in VALID_LEVELS:
        raise ValueError("Level must be L1, L2 or L3")
    if threshold is not None and not 0.0 <= float(threshold) <= 1.0:
        raise ValueError("Confidence threshold must be between 0 and 1")
    row = db.scalars(scoped_select(AutomationLevel, cid, AutomationLevel.task_key == task_key)).first()
    if row is None:
        row = AutomationLevel(client_id=cid, task_key=task_key, level=default_level(task_key), confidence_threshold=default_threshold(task_key))
        db.add(row)
    row.level = level
    if threshold is not None:
        row.confidence_threshold = float(threshold)
    if note:
        row.note = note
    row.updated_by = updated_by
    row.updated_at = _utcnow()
    db.flush()
    return row


def list_levels(db: Session, client_id: str) -> list[dict[str, Any]]:
    cid = require_client_id(client_id)
    rows = {r.task_key: r for r in db.scalars(scoped_select(AutomationLevel, cid)).all()}
    out = []
    for t in TASKS:
        r = rows.get(t["key"])
        out.append({
            "task_key": t["key"],
            "label": t["label"],
            "owner": owner_label(t["owner"]),
            "owner_role_number": t["owner"],
            "level": r.level if r else t["default_level"],
            "default_level": t["default_level"],
            "target_level": t["target_level"],
            "confidence_threshold": float(r.confidence_threshold) if r else t["threshold"],
            "accuracy_bar": t["bar"],
            "note": r.note if r else "",
            "updated_by": r.updated_by if r else "default",
        })
    return out


def _earned_auto_rule(db: Session, client_id: str, workflow: str) -> bool:
    """Phase 4 auto-approve rule enabled AND earned counts as an L3 promotion for that workflow."""
    if not workflow:
        return False
    rule = db.scalars(scoped_select(AutoApproveRule, client_id, AutoApproveRule.workflow == workflow)).first()
    return bool(
        rule is not None
        and rule.enabled
        and rule.sample_size >= rule.min_sample_size
        and rule.measured_approval_rate >= rule.min_approval_rate
    )


# ---------------------------------------------------------------- second opinion

HARD_SELL = ("buy now", "act now", "limited time", "don't miss", "dont miss", "last chance", "dm me asap", "click here")
HUMAN_TOPICS = ("price", "pricing", "quote", "discount", "refund", "contract", "legal", "nda", "complaint")


def second_opinion(*, text: str, kind: str, pillar: str, source_text: str, validators: ValidationResult | None = None) -> dict[str, Any]:
    """Cheap reviewer pass (practice: plain rules) comparing the draft with the writing rules.

    Returns ``{"agree": bool, "reasons": [...], "reviewer": ...}``; any disagreement sends the item to a person.
    """
    low = (text or "").lower()
    src = (source_text or "").lower()
    reasons: list[str] = []
    if validators is not None and not validators.passed:
        reasons.append("Hard validators failed.")
    for phrase in HARD_SELL:
        if phrase in low:
            reasons.append(f"Hard-sell wording ('{phrase}').")
    src_words = {w for w in re.findall(r"[a-z][a-z0-9.+-]{3,}", src)}
    draft_words = set(re.findall(r"[a-z][a-z0-9.+-]{3,}", low))
    if src_words and len(src_words & draft_words) == 0:
        reasons.append("Draft does not mention anything from the original message (may be off topic).")
    k = (kind or "").lower()
    if k in ("bid", "email") and low.count("?") == 0:
        reasons.append("Outreach should end with one question.")
    if k == "email" and low.count("?") > 2:
        reasons.append("Too many questions for a cold email.")
    if (pillar or "").lower() == "inbound":
        if any(t in src for t in HUMAN_TOPICS) and "person" not in low and "teammate" not in low and "founder" not in low:
            reasons.append("Message raises a human-only topic but the reply does not hand off to a person.")
    return {"agree": not reasons, "reasons": reasons, "reviewer": "rules-v1"}


# ---------------------------------------------------------------- routing


def _recipient(item: InboxItemRecord, db: Session) -> str:
    if item.channel_label and "@" in item.channel_label:
        return item.channel_label.strip().lower()
    if item.opportunity_id:
        opp = db.get(OpportunityRecord, item.opportunity_id)
        find = db.get(FindRecord, opp.find_id) if opp else None
        raw = (find.raw_json or {}) if find else {}
        return str(raw.get("contact_email") or "").strip().lower()
    return ""


def _source_text(item: InboxItemRecord, db: Session, draft: DraftRecord | None) -> str:
    stored = str(((draft.checks_passed_json if draft else {}) or {}).get("source_text") or "")
    if stored:
        return stored
    parts = [item.title or "", item.context_preview or ""]
    if item.opportunity_id:
        opp = db.get(OpportunityRecord, item.opportunity_id)
        find = db.get(FindRecord, opp.find_id) if opp else None
        if find is not None:
            parts = [find.title or "", find.body or ""]
            raw = find.raw_json or {}
            parts += [str(v) for k, v in raw.items() if isinstance(v, (str, int, float)) and k not in ("expected_score",)]
    return "\n".join(parts)


def is_new_prospect(db: Session, item: InboxItemRecord) -> bool:
    """True when nothing was ever sent to this opportunity/recipient before."""
    if item.opportunity_id:
        prior = db.scalars(
            select(SendRecord.id).where(
                SendRecord.opportunity_id == item.opportunity_id,
                SendRecord.send_mode.in_(("api", "practice")),
                SendRecord.error == "",
            )
        ).first()
        if prior is not None:
            return False
    return True


def run_fact_check(db: Session, client_id: str, text: str, source_text: str) -> dict[str, Any]:
    """Fact grounding via the fact_checker helper (practice: rule-based number + claim grounding)."""
    from core.ai.runner import HelperRunner
    from core.knowledge_base import KnowledgeBase

    try:
        facts = KnowledgeBase().grounding_text(client_id)
    except KeyError:
        facts = ""
    out, ai_mode = HelperRunner(db, client_id).run(
        "fact_checker",
        {"script_text": text, "profile_facts": facts[:6000], "source_text": (source_text or "")[:4000]},
        prefer_real=False,
    )
    return {"passed": bool(out.get("passed", True)), "unverified_claims": list(out.get("unverified_claims", [])), "ai_mode": ai_mode}


def evaluate_item(db: Session, item: InboxItemRecord, *, text: str | None = None, check_delivery: bool = True) -> dict[str, Any]:
    """Run validators + fact grounding + second opinion for one Inbox item (does not commit)."""
    draft = db.get(DraftRecord, item.draft_id) if item.draft_id else None
    final_text = text if text is not None else ((item.edited_text or "").strip() or item.draft_text or "")
    kind = draft.kind if draft else "reply"
    source = _source_text(item, db, draft)
    res = validate_draft(
        db,
        client_id=item.client_id,
        text=final_text,
        kind=kind,
        pillar=item.pillar,
        channel=item.platform,
        source_text=source,
        recipient_email=_recipient(item, db),
        inbox_item_id=item.id,
        check_delivery=check_delivery,
    )
    violations = list(res.violations)
    if not final_text.strip().startswith("[HUMAN HANDOFF REQUIRED]"):
        fc = run_fact_check(db, item.client_id, final_text, source)
        if not fc["passed"]:
            for claim in fc["unverified_claims"]:
                violations.append({"code": "fact_check", "message": f"Fact Checker: {claim}"})
    res = ValidationResult(passed=not violations, violations=violations, checked=res.checked + ["fact_check"])
    opinion = second_opinion(text=final_text, kind=kind, pillar=item.pillar, source_text=source, validators=res)
    item.violations_json = violations
    item.second_opinion_json = opinion
    return {"validators": res, "second_opinion": opinion, "text": final_text, "kind": kind}


def route_new_item(
    db: Session,
    item: InboxItemRecord,
    *,
    workflow: str = "",
    human_only: bool = False,
    allow_auto: bool = True,
) -> InboxItemRecord:
    """Confidence routing for a fresh Inbox item: L3 auto-send only when every condition holds."""
    draft = db.get(DraftRecord, item.draft_id) if item.draft_id else None
    checks = dict((draft.checks_passed_json if draft else {}) or {})
    task_key = item.task_key or task_for_workflow(workflow)
    level, threshold = get_level(db, item.client_id, task_key)
    earned = _earned_auto_rule(db, item.client_id, workflow)
    confidence = float(checks.get("confidence", 0.0) or 0.0)
    flags = set(item.safety_flags_json or [])
    human = human_only or bool(flags & {"human_only_gate", "human_only", "tier_1"})

    item.workflow = workflow or item.workflow
    item.task_key = task_key
    item.confidence = round(confidence, 3)
    ev = evaluate_item(db, item, check_delivery=True)

    reasons: list[str] = []
    effective_l3 = level == "L3" or earned
    if not effective_l3:
        reasons.append(f"Task level is {level}")
    if confidence < threshold:
        reasons.append(f"Confidence {confidence:.2f} below {threshold:.2f}")
    if not ev["validators"].passed:
        reasons.append("Validators failed")
    if human:
        reasons.append("Human-only trigger")
    if not ev["second_opinion"]["agree"]:
        reasons.append("Second check disagrees")
    if (checks.get("warnings") or []):
        reasons.append("AI warning on this draft")
    if is_sending_stopped(db) or is_workflow_paused(db, item.client_id, workflow):
        reasons.append("Sending is stopped or the workflow is paused")

    item.automation_level = "L1" if level == "L1" and not earned else "L2"
    result = dict(item.publish_result_json or {})
    result["routing"] = {"level": level, "earned_auto_rule": earned, "threshold": threshold, "confidence": confidence, "held_because": reasons}
    item.publish_result_json = result
    db.flush()

    if allow_auto and not reasons:
        from core.workflow.inbox_service import approve_inbox_item

        item.automation_level = "L3"
        db.flush()
        reviewer = f"auto_approve:{workflow}" if earned and level != "L3" else f"auto_l3:{task_key}"
        try:
            item = approve_inbox_item(db, item.id, publish_now=True, reviewed_by=reviewer, commit=False)
        except ValueError as exc:
            item.automation_level = "L2"
            item.decision = "pending"
            res = dict(item.publish_result_json or {})
            res["routing"] = {**res.get("routing", {}), "held_because": [f"Auto send blocked: {exc}"]}
            item.publish_result_json = res
            db.flush()
            _notify_owner(db, item)
            return item
        maybe_sample_spot_check(db, item, task_key)
    _notify_owner(db, item)
    return item


def _notify_owner(db: Session, item: InboxItemRecord) -> None:
    """Sprint 2: every item left waiting for approval (L2) goes to its owner's Telegram chat."""
    if item.decision != "pending":
        return
    try:
        from core.team.telegram import notify_owner_of_item

        with db.begin_nested():
            notify_owner_of_item(db, item)
    except Exception:  # noqa: BLE001 - an alert problem must never block the workflow
        pass


# ---------------------------------------------------------------- spot checks


def maybe_sample_spot_check(db: Session, item: InboxItemRecord, task_key: str, rate: float = SPOT_CHECK_RATE) -> SpotCheck | None:
    if _rng.random() >= rate:
        return None
    row = SpotCheck(client_id=item.client_id, task_key=task_key or item.task_key or "", inbox_item_id=item.id, week_label=_week_label())
    db.add(row)
    db.flush()
    return row


def list_spot_checks(db: Session, client_id: str, *, status: str = "pending", limit: int = 100) -> list[dict[str, Any]]:
    cid = require_client_id(client_id)
    stmt = scoped_select(SpotCheck, cid).order_by(desc(SpotCheck.id)).limit(limit)
    if status and status != "all":
        stmt = stmt.where(SpotCheck.result == status)
    out = []
    for r in db.scalars(stmt).all():
        item = db.get(InboxItemRecord, r.inbox_item_id) if r.inbox_item_id else None
        out.append({
            "id": r.id,
            "task_key": r.task_key,
            "task_label": TASKS_BY_KEY.get(r.task_key, {}).get("label", r.task_key),
            "inbox_item_id": r.inbox_item_id,
            "title": item.title if item else "",
            "text": ((item.edited_text or item.draft_text) if item else ""),
            "week_label": r.week_label,
            "result": r.result,
            "note": r.note,
            "checked_by": r.checked_by,
        })
    return out


def spot_check_error_rate(db: Session, client_id: str, task_key: str, window: int = DEMOTION_WINDOW) -> tuple[float, int]:
    rows = db.scalars(
        scoped_select(SpotCheck, client_id, SpotCheck.task_key == task_key, SpotCheck.result.in_(("ok", "error")))
        .order_by(desc(SpotCheck.checked_at), desc(SpotCheck.id))
        .limit(window)
    ).all()
    if not rows:
        return 0.0, 0
    errors = sum(1 for r in rows if r.result == "error")
    return errors / len(rows), len(rows)


def record_spot_check(db: Session, *, client_id: str, check_id: int, result: str, note: str = "", checked_by: str = "operator") -> dict[str, Any]:
    cid = require_client_id(client_id)
    if result not in ("ok", "error"):
        raise ValueError("Result must be 'ok' or 'error'")
    row = db.scalars(scoped_select(SpotCheck, cid, SpotCheck.id == check_id)).first()
    if row is None:
        raise KeyError(f"Spot check {check_id} not found")
    row.result = result
    row.note = note.strip()
    row.checked_by = checked_by
    row.checked_at = _utcnow()
    db.flush()
    rate, n = spot_check_error_rate(db, cid, row.task_key)
    demoted = False
    level, _ = get_level(db, cid, row.task_key)
    if rate > DEMOTION_ERROR_RATE and level == "L3":
        set_level(db, client_id=cid, task_key=row.task_key, level="L2", note=f"Auto-demoted: {rate:.1%} errors over last {n} spot-checks", updated_by="auto_demotion")
        # An earned Phase 4 auto-approve rule is also switched off so nothing keeps auto-sending.
        for wf, tk in _workflows_for_task(row.task_key):
            rule = db.scalars(scoped_select(AutoApproveRule, cid, AutoApproveRule.workflow == wf)).first()
            if rule is not None and rule.enabled:
                rule.enabled = False
        raise_alert(
            db,
            client_id=cid,
            kind="demotion",
            severity="critical",
            message=f"Task '{row.task_key}' dropped to L2: {rate:.1%} errors over the last {n} spot-checks (limit 2%).",
        )
        demoted = True
    db.commit()
    return {"id": row.id, "result": row.result, "task_key": row.task_key, "error_rate": round(rate, 4), "checked": n, "demoted": demoted}


def _workflows_for_task(task_key: str) -> list[tuple[str, str]]:
    from core.workflow.tasks import WORKFLOW_TASK

    return [(wf, tk) for wf, tk in WORKFLOW_TASK.items() if tk == task_key]


# ---------------------------------------------------------------- edit capture


def record_edit_pair(db: Session, item: InboxItemRecord, *, before: str, after: str, editor: str = "operator") -> EditPair | None:
    b, a = (before or "").strip(), (after or "").strip()
    if not a or a == b:
        return None
    draft = db.get(DraftRecord, item.draft_id) if item.draft_id else None
    existing = db.scalars(scoped_select(EditPair, item.client_id, EditPair.inbox_item_id == item.id)).first()
    if existing is not None:
        existing.after_text = a
        existing.editor = editor
        db.flush()
        return existing
    row = EditPair(
        client_id=item.client_id,
        inbox_item_id=item.id,
        draft_id=item.draft_id,
        task_key=item.task_key or "",
        kind=draft.kind if draft else "reply",
        before_text=b,
        after_text=a,
        editor=editor,
    )
    db.add(row)
    db.flush()
    return row


def list_edit_pairs(db: Session, client_id: str, limit: int = 50) -> list[dict[str, Any]]:
    cid = require_client_id(client_id)
    rows = db.scalars(scoped_select(EditPair, cid).order_by(desc(EditPair.id)).limit(limit)).all()
    return [
        {"id": r.id, "inbox_item_id": r.inbox_item_id, "task_key": r.task_key, "kind": r.kind, "before_text": r.before_text, "after_text": r.after_text, "editor": r.editor, "created_at": r.created_at.isoformat() if r.created_at else None}
        for r in rows
    ]


# ---------------------------------------------------------------- daily AI cost cap


def daily_cost_status(db: Session, client_id: str) -> tuple[bool, float, float]:
    """Return (within_cap, spent_today_usd, cap_usd)."""
    cid = require_client_id(client_id)
    ent = db.get(EntityRecord, cid)
    cap = float(ent.daily_ai_budget_usd if ent and ent.daily_ai_budget_usd is not None else 5.0)
    day_start = _utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    spent = float(
        db.scalar(
            select(func.coalesce(func.sum(AICallRecord.cost_usd), 0.0)).where(
                AICallRecord.client_id == cid, AICallRecord.created_at >= day_start
            )
        )
        or 0.0
    )
    if cap <= 0:
        return True, spent, cap
    return spent < cap, spent, cap


# ---------------------------------------------------------------- accuracy view


def accuracy_dashboard(db: Session, client_id: str) -> dict[str, Any]:
    """Per helper: hold-out accuracy, approve-without-edit, spot-check errors, level, hours saved this week."""
    cid = require_client_id(client_id)
    week_start = _week_start()
    helpers_out: list[dict[str, Any]] = []
    total_minutes = 0.0
    task_minutes: dict[str, float] = {}

    for t in TASKS:
        key = t["key"]
        if key in SCAN_TASK_PILLAR:
            actions = int(
                db.scalar(
                    select(func.count(OpportunityRecord.id)).where(
                        OpportunityRecord.client_id == cid,
                        OpportunityRecord.pillar == SCAN_TASK_PILLAR[key],
                        OpportunityRecord.created_at >= week_start,
                    )
                )
                or 0
            )
        else:
            actions = 0
        actions += int(
            db.scalar(
                select(func.count(InboxItemRecord.id)).where(
                    InboxItemRecord.client_id == cid,
                    InboxItemRecord.task_key == key,
                    InboxItemRecord.decision.in_(("approved", "handed_off", "sent")),
                    InboxItemRecord.created_at >= week_start,
                )
            )
            or 0
        )
        task_minutes[key] = actions * float(t["minutes_saved_per_action"])
        total_minutes += task_minutes[key]

    for helper, key in HELPER_TASK.items():
        last = db.scalars(
            scoped_select(EvalResult, cid, EvalResult.helper_name == helper).order_by(desc(EvalResult.id)).limit(1)
        ).first()
        decided = db.scalars(
            scoped_select(
                InboxItemRecord,
                cid,
                InboxItemRecord.task_key == key,
                InboxItemRecord.decision.in_(("approved", "handed_off", "sent", "rejected")),
            )
        ).all()
        approved = [i for i in decided if i.decision != "rejected"]
        no_edit = [i for i in approved if not (i.edited_text or "").strip() or (i.edited_text or "").strip() == (i.draft_text or "").strip()]
        rate, n = spot_check_error_rate(db, cid, key)
        level, threshold = get_level(db, cid, key)
        helpers_out.append({
            "helper": helper,
            "task_key": key,
            "task_label": TASKS_BY_KEY[key]["label"],
            "holdout_accuracy": round(last.accuracy, 4) if last else None,
            "holdout_count": last.count if last else 0,
            "eval_set": f"{last.evaluated_set}:{last.label_source}" if last else "not evaluated",
            "eval_ai_mode": last.ai_mode if last else "",
            "approve_without_edit_rate": round(len(no_edit) / len(decided), 4) if decided else None,
            "decided_count": len(decided),
            "spot_check_error_rate": round(rate, 4) if n else None,
            "spot_checks": n,
            "level": level,
            "confidence_threshold": threshold,
            "hours_saved_this_week": round(task_minutes.get(key, 0.0) / 60.0, 2),
        })

    return {
        "client_id": cid,
        "week": _week_label(),
        "hours_saved_this_week": round(total_minutes / 60.0, 2),
        "hours_saved_by_task": {k: round(v / 60.0, 2) for k, v in task_minutes.items()},
        "helpers": helpers_out,
    }


def store_eval_results(db: Session, client_id: str, report: dict[str, Any]) -> int:
    cid = require_client_id(client_id)
    n = 0
    for h in report.get("helpers", []):
        if not h.get("count"):
            continue
        db.add(
            EvalResult(
                client_id=cid,
                helper_name=h["helper"],
                evaluated_set=str(h.get("evaluated_set", "holdout")),
                label_source=str(h.get("label_source", "author_written")),
                ai_mode=str(h.get("ai_mode", "practice")),
                count=int(h["count"]),
                passed=int(h.get("passed", 0)),
                accuracy=float(h.get("accuracy", 0.0)),
            )
        )
        n += 1
    db.commit()
    return n
