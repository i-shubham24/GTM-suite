"""Single Inbox service backed by inbox_items + finds + opportunities + drafts + sends."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from core.connectors.base import ConnectorSendResult
from core.connectors.factory import resolve_connector
from core.connectors.practice.client import PracticeConnector
from core.db.models import (
    DraftRecord,
    FindRecord,
    InboxItemRecord,
    OpportunityRecord,
    QASetting,
    SendRecord,
    SuppressionEntry,
)
from core.models.scope import require_client_id, scoped_select
from core.workflow.pillars import normalize_pillar

COPY_ONLY_PLATFORMS: frozenset[str] = frozenset({
    "quora",
    "linkedin",
    "facebook",
    "substack",
    "upwork",
    "fiverr",
    "gem",
    "gem_portal",
    "hackernews",
    "stackexchange",
    "job_board",
    "news",
    "reddit",
    "whatsapp",
})


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _connector_for_platform(platform: str) -> str:
    p = (platform or "").lower()
    if p in ("youtube", "instagram", "tiktok", "linkedin", "x", "facebook"):
        return "postiz"
    if p == "email":
        return "instantly"
    if p == "gmail":
        return "gmail"
    if p in ("telegram", "discord"):
        return "telegram"
    return p


def _ui_status_aliases(status: str | None) -> tuple[str, ...] | None:
    if not status or status == "all":
        return None
    s = status.lower()
    if s == "copy_ready":
        return ("handed_off", "approved", "copy_ready")
    if s == "published":
        return ("sent", "published")
    return (s,)


def get_platform_safety_snapshot(
    db: Session,
    platform: str,
    *,
    entity_id: str = "humble_solutions",
) -> dict[str, int]:
    """Read safety cap & cooldown scoped strictly to client entity_id."""
    cid = require_client_id(entity_id)
    now = _utcnow()
    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    cfg = db.get(QASetting, cid)
    daily_limit = int(cfg.daily_post_cap) if cfg is not None else 5
    cooldown_minutes = int(cfg.cooldown_minutes) if cfg is not None else 30

    posted_today = (
        db.scalar(
            select(func.count(SendRecord.id)).where(
                SendRecord.client_id == cid,
                SendRecord.channel == platform,
                SendRecord.send_mode == "api",
                SendRecord.sent_at >= day_start,
            )
        )
        or 0
    )
    last_sent = _ensure_utc(
        db.scalar(
            select(func.max(SendRecord.sent_at)).where(
                SendRecord.client_id == cid,
                SendRecord.channel == platform,
                SendRecord.send_mode == "api",
            )
        )
    )
    cooldown_remaining = 0
    if last_sent is not None:
        elapsed = now - last_sent
        cd = timedelta(minutes=cooldown_minutes)
        if elapsed < cd:
            cooldown_remaining = int((cd - elapsed).total_seconds() // 60) + 1

    return {
        "posted_today": int(posted_today),
        "daily_limit": daily_limit,
        "cooldown_minutes": cooldown_minutes,
        "cooldown_remaining_minutes": cooldown_remaining,
    }


def list_inbox_items(
    db: Session,
    *,
    status: str | None = None,
    pillar: str | None = None,
    entity_id: str | None = None,
    platform: str | None = None,
    min_score: int | None = None,
    limit: int = 100,
    spot_check: bool = False,
) -> list[InboxItemRecord]:
    stmt = select(InboxItemRecord)
    if spot_check:
        from core.db.models import SpotCheck

        stmt = stmt.where(
            InboxItemRecord.id.in_(select(SpotCheck.inbox_item_id).where(SpotCheck.result == "pending"))
        )
    aliases = _ui_status_aliases(status)
    if aliases:
        stmt = stmt.where(InboxItemRecord.decision.in_(aliases))
    if pillar and pillar != "all":
        stmt = stmt.where(InboxItemRecord.pillar == normalize_pillar(pillar))
    if entity_id and entity_id != "all":
        stmt = stmt.where(InboxItemRecord.client_id == require_client_id(entity_id))
    if platform and platform != "all":
        stmt = stmt.where(InboxItemRecord.platform == platform.lower())
    if min_score is not None:
        stmt = stmt.where(InboxItemRecord.intent_score >= min_score)
    stmt = stmt.order_by(InboxItemRecord.intent_score.desc(), InboxItemRecord.id.desc()).limit(limit)
    return list(db.scalars(stmt).all())


def get_inbox_counts(db: Session, entity_id: str | None = None) -> dict[str, int]:
    stmt = select(InboxItemRecord.decision, func.count(InboxItemRecord.id)).group_by(InboxItemRecord.decision)
    if entity_id and entity_id != "all":
        stmt = stmt.where(InboxItemRecord.client_id == require_client_id(entity_id))
    raw = {str(dec): int(cnt) for dec, cnt in db.execute(stmt).all()}
    return {
        "pending": raw.get("pending", 0),
        "copy_ready": raw.get("handed_off", 0) + raw.get("approved", 0),
        "published": raw.get("sent", 0),
        "rejected": raw.get("rejected", 0),
        "failed": raw.get("failed", 0),
    }


def create_manual_inbox_item(
    db: Session,
    *,
    client_id: str,
    pillar: str,
    platform: str,
    channel_label: str = "",
    title: str,
    context_preview: str = "",
    draft_text: str,
    intent_score: int = 8,
    safety_flags: list[str] | None = None,
    source_url: str = "",
) -> InboxItemRecord:
    cid = require_client_id(client_id)
    canon_pillar = normalize_pillar(pillar)
    plat = platform.lower()
    ext_id = f"manual-{abs(hash((cid, plat, title, _utcnow().isoformat()))) % 10_000_000}"
    find = FindRecord(
        client_id=cid,
        pillar=canon_pillar,
        platform=plat,
        external_id=ext_id,
        url=source_url,
        title=title[:510],
        body=context_preview or "Composed in Inbox Studio",
        origin="manual",
        raw_json={},
    )
    db.add(find)
    db.flush()

    opp = OpportunityRecord(
        client_id=cid,
        find_id=find.id,
        pillar=canon_pillar,
        score=max(1, min(10, int(intent_score))),
        reasons_json=["Manual compose entry"],
        matched_service=canon_pillar,
        status="in_inbox",
    )
    db.add(opp)
    db.flush()

    draft = DraftRecord(
        client_id=cid,
        opportunity_id=opp.id,
        pillar=canon_pillar,
        kind="reply",
        text=draft_text,
        versions_json=[draft_text],
        ai_mode="none",
        checks_passed_json={},
    )
    db.add(draft)
    db.flush()

    item = InboxItemRecord(
        client_id=cid,
        draft_id=draft.id,
        opportunity_id=opp.id,
        pillar=canon_pillar,
        source_ref=f"composer:{plat}",
        platform=plat,
        channel_label=channel_label or plat.title(),
        source_url=source_url,
        title=title[:510],
        context_preview=context_preview or "Composed in Inbox Studio",
        draft_text=draft_text,
        intent_score=opp.score,
        safety_flags_json=safety_flags or ["manual_compose"],
        origin="manual",
        ai_mode="none",
        send_mode="not_sent",
        decision="pending",
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return item


def update_inbox_draft(
    db: Session,
    inbox_id: int,
    edited_text: str,
    reviewer_notes: str | None = None,
) -> InboxItemRecord:
    item = db.get(InboxItemRecord, inbox_id)
    if item is None:
        raise KeyError(f"Inbox item {inbox_id} not found")
    clean = edited_text.strip()
    from core.workflow.accuracy import record_edit_pair

    record_edit_pair(db, item, before=item.draft_text, after=clean, editor=item.reviewed_by or "operator")
    item.edited_text = clean
    if reviewer_notes is not None:
        item.reason = reviewer_notes.strip()
    if item.draft_id:
        draft = db.get(DraftRecord, item.draft_id)
        if draft is not None:
            versions = list(draft.versions_json or [])
            if clean and (not versions or versions[-1] != clean):
                versions.append(clean)
            draft.versions_json = versions
            draft.text = clean
    db.commit()
    db.refresh(item)
    return item


def send_idempotency_key(item: InboxItemRecord, step: str = "1") -> str:
    """Unique per client + lead/item + campaign + step; enforced by a unique index on sends."""
    lead = f"opp{item.opportunity_id}" if item.opportunity_id else f"item{item.id}"
    campaign = item.workflow or item.pillar or "manual"
    return f"{item.client_id}:{lead}:{campaign}:{step}"


def _existing_send(db: Session, key: str) -> SendRecord | None:
    return db.scalars(select(SendRecord).where(SendRecord.idempotency_key == key)).first()


def _email_subject_and_thread(db: Session, item: InboxItemRecord) -> tuple[str, str]:
    """Subject for an outbound email and, for follow-ups, the Message-ID of step 1 to thread under.

    The Inbox title is for the team ("Acme - info@acme.com"); the prospect must get the sequence
    subject written with the draft. Follow-ups reuse the step-1 draft, so they go out as
    "Re: <step-1 subject>" in the same thread.
    """
    draft = db.get(DraftRecord, item.draft_id) if item.draft_id else None
    base = str(((draft.checks_passed_json if draft else {}) or {}).get("subject") or "").strip()
    is_followup = "outbound_followup" in (item.safety_flags_json or [])
    if not base:
        base = (item.title or "").split(" (")[0].strip() if is_followup else ""
    base = base or "Quick question"
    if not is_followup:
        return base, ""
    first = db.scalars(
        scoped_select(
            InboxItemRecord,
            item.client_id,
            InboxItemRecord.draft_id == item.draft_id,
            InboxItemRecord.opportunity_id.is_not(None),
            InboxItemRecord.pillar == item.pillar,
        ).order_by(InboxItemRecord.id.asc())
    ).first() if item.draft_id else None
    sent = db.scalars(
        scoped_select(SendRecord, item.client_id, SendRecord.inbox_item_id == first.id, SendRecord.send_mode == "api")
        .order_by(SendRecord.id.desc())
    ).first() if first is not None else None
    subject = base if base.lower().startswith("re:") else f"Re: {base}"
    return subject, (sent.external_message_id if sent is not None else "")


def _record_send(db: Session, item: InboxItemRecord, **fields: Any) -> SendRecord:
    row = SendRecord(
        client_id=item.client_id,
        inbox_item_id=item.id,
        opportunity_id=item.opportunity_id,
        pillar=item.pillar,
        **fields,
    )
    db.add(row)
    return row


def approve_inbox_item(
    db: Session,
    inbox_id: int,
    *,
    edited_text: str | None = None,
    reviewer_notes: str | None = None,
    publish_now: bool = False,
    mark_posted: bool = False,
    live_url: str = "",
    reviewed_by: str = "operator",
    confirm_override: bool = False,
    commit: bool = True,
) -> InboxItemRecord:
    """Approve an inbox item and wire straight into the right Connector.send() or manual handoff.

    Before any connector send: kill switches, idempotency key, hard validators + fact grounding,
    and (for a new prospect) the second-opinion check. Retries never resend.
    """
    from core.workflow.accuracy import (
        assert_send_allowed,
        evaluate_item,
        get_level,
        is_new_prospect,
        record_edit_pair,
    )

    item = db.get(InboxItemRecord, inbox_id)
    if item is None:
        raise KeyError(f"Inbox item {inbox_id} not found")

    now = _utcnow()
    if edited_text is not None and edited_text.strip():
        item.edited_text = edited_text.strip()
    if reviewer_notes:
        item.reason = reviewer_notes.strip()
    final_text = (item.edited_text or "").strip() or item.draft_text
    if not reviewed_by.startswith(("auto_l3:", "auto_approve:")):
        record_edit_pair(db, item, before=item.draft_text, after=final_text, editor=reviewed_by)

    opp = db.get(OpportunityRecord, item.opportunity_id) if item.opportunity_id else None
    plat = (item.platform or "manual").lower()
    level, _threshold = get_level(db, item.client_id, item.task_key) if item.task_key else ("L2", 0.8)
    wants_api_send = publish_now and plat not in COPY_ONLY_PLATFORMS and level != "L1"

    if wants_api_send:
        key = send_idempotency_key(item)
        prior = _existing_send(db, key)
        if prior is not None:
            # Retry or double click: never resend; report the original send.
            res = dict(item.publish_result_json or {})
            res["duplicate_blocked"] = {"idempotency_key": key, "send_id": prior.id, "at": now.isoformat()}
            item.publish_result_json = res
            if commit:
                db.commit()
                db.refresh(item)
            else:
                db.flush()
            return item
        assert_send_allowed(db, item.client_id, item.workflow)
        ev = evaluate_item(db, item, text=final_text, check_delivery=True)
        if not ev["validators"].passed:
            db.flush()
            if commit:
                db.commit()
            codes = ", ".join(sorted({x["code"] for x in ev["validators"].violations}))
            raise ValueError(f"Blocked by checks ({codes}). Fix the draft and approve again.")
        if is_new_prospect(db, item) and not ev["second_opinion"]["agree"] and not confirm_override:
            db.flush()
            if commit:
                db.commit()
            raise ValueError(
                "Second check disagrees: " + "; ".join(ev["second_opinion"]["reasons"]) + " Approve again with override to send anyway."
            )

    item.reviewed_by = reviewed_by
    item.decided_at = now

    if mark_posted:
        item.decision = "sent"
        item.send_mode = "manual"
        item.published_at = now
        if live_url.strip():
            item.source_url = live_url.strip()
        item.publish_result_json = {"mode": "manual_confirmed", "detail": "Marked as sent by operator.", "live_url": live_url}
        _record_send(db, item, channel=plat, send_mode="manual", live_url=live_url.strip())
        if opp is not None:
            opp.status = "sent"
    elif wants_api_send:
        snap = get_platform_safety_snapshot(db, plat, entity_id=item.client_id)
        if plat == "gmail":
            # One-to-one replies: the daily cap is enforced by validate_delivery; no posting cooldown.
            snap = {**snap, "daily_limit": 10_000, "cooldown_remaining_minutes": 0}
        if snap["posted_today"] >= snap["daily_limit"] or snap["cooldown_remaining_minutes"] > 0:
            item.decision = "handed_off"
            item.send_mode = "manual"
            item.publish_result_json = {"mode": "safety_downgrade", "detail": "Daily cap or cooldown reached; handed off for manual post."}
            if opp is not None:
                opp.status = "handed_off"
        else:
            # Check global email suppression before any outbound send
            if plat == "email" and item.channel_label and "@" in item.channel_label:
                sup = db.scalars(
                    scoped_select(SuppressionEntry, item.client_id, SuppressionEntry.email == item.channel_label.lower())
                ).first()
                if sup is not None:
                    raise ValueError(f"Blocked by global suppression list: {sup.email}")

            key = send_idempotency_key(item)
            svc = _connector_for_platform(plat)
            conn = resolve_connector(db, item.client_id, svc)
            send_payload: dict[str, Any] = {
                "approval_id": item.id,
                "title": item.title,
                "text": final_text,
                "platform": plat,
                "channel_label": item.channel_label,
                "idempotency_key": key,
            }
            if svc == "gmail":
                send_payload.update(_gmail_send_fields(db, item))
            if svc == "instantly" and isinstance(conn, PracticeConnector):
                from core.connectors.real.mailbox import send_via_smtp_mailbox, smtp_sending_enabled

                # SMTP sends only when SMTP_SEND_ENABLED is on: an Instantly connection left on
                # Practice must never turn into real mail just because SMTP credentials exist.
                if smtp_sending_enabled(item.client_id):
                    subject, in_reply_to = _email_subject_and_thread(db, item)
                    ok, msg_id, err = send_via_smtp_mailbox(
                        to_email=item.channel_label or "",
                        subject=subject,
                        body=final_text,
                        in_reply_to=in_reply_to,
                    )
                    res = ConnectorSendResult(
                        confirmed=ok,
                        send_mode="api" if ok else "not_sent",
                        external_id=msg_id,
                        detail="Sent via configured SMTP mailbox" if ok else err,
                        error="" if ok else err,
                    )
                else:
                    res = conn.send(client_id=item.client_id, payload=send_payload)
            else:
                res = conn.send(client_id=item.client_id, payload=send_payload)
            if res.error:
                item.decision = "failed"
                item.send_mode = "not_sent"
                item.publish_result_json = {"mode": "error", "detail": res.error}
                # Failed attempts hold no idempotency key, so a fixed retry can go out once.
                _record_send(db, item, channel=plat, send_mode="not_sent", error=res.error)
                if opp is not None:
                    opp.status = "failed"
            elif res.confirmed and res.send_mode == "api":
                item.decision = "sent"
                item.send_mode = "api"
                item.published_at = now
                if res.live_url:
                    item.source_url = res.live_url
                item.publish_result_json = {
                    "mode": "api_confirmed",
                    "detail": res.detail,
                    "external_id": res.external_id,
                    "live_url": res.live_url,
                    "idempotency_key": key,
                }
                _record_send(
                    db, item, channel=plat, send_mode="api", live_url=res.live_url,
                    external_message_id=res.external_id, idempotency_key=key,
                )
                if opp is not None:
                    opp.status = "sent"
            else:
                # Practice connector or manual platform: NEVER mark as sent/published
                item.decision = "handed_off"
                item.send_mode = res.send_mode if res.send_mode in ("practice", "manual") else "manual"
                item.publish_result_json = {
                    "mode": res.send_mode,
                    "detail": res.detail,
                    "external_id": res.external_id,
                    "idempotency_key": key,
                }
                _record_send(
                    db, item, channel=plat, send_mode=item.send_mode,
                    external_message_id=res.external_id, idempotency_key=key,
                )
                if opp is not None:
                    opp.status = "handed_off"
    else:
        item.decision = "handed_off"
        item.send_mode = "manual"
        detail = "Approved for 1-click copy & manual send."
        if publish_now and level == "L1" and plat not in COPY_ONLY_PLATFORMS:
            detail = "Task is set to L1 (assist): copy is ready, a person does the final action."
        item.publish_result_json = {"mode": "copy_ready", "detail": detail}
        _record_send(db, item, channel=plat, send_mode="manual")
        if opp is not None:
            opp.status = "handed_off"

    _after_decision(db, item)
    if commit:
        db.commit()
        db.refresh(item)
    else:
        db.flush()
    return item


def _gmail_send_fields(db: Session, item: InboxItemRecord) -> dict[str, Any]:
    """Recipient, subject and thread for a Gmail send. allow_send=True is safe here: every check above passed
    and the connector still asks the real "Stop all sending" switch right before sending."""
    raw: dict[str, Any] = {}
    if item.opportunity_id:
        opp = db.get(OpportunityRecord, item.opportunity_id)
        find = db.get(FindRecord, opp.find_id) if opp else None
        raw = dict((find.raw_json or {}) if find else {})
    to = str(raw.get("contact_email") or (item.channel_label if "@" in (item.channel_label or "") else "")).strip()
    return {
        "to": to,
        "subject": str(raw.get("reply_subject") or f"Re: {item.title[:150]}"),
        "thread_id": str(raw.get("thread_id") or ""),
        "in_reply_to": str(raw.get("message_id") or ""),
        "allow_send": True,
    }


def _after_decision(db: Session, item: InboxItemRecord) -> None:
    try:
        from core.inbound.desk import on_item_decided

        on_item_decided(db, item)
    except Exception:  # noqa: BLE001 - lead timing must never block an approval
        pass


def reject_inbox_item(
    db: Session,
    inbox_id: int,
    *,
    reason: str = "",
    reviewed_by: str = "operator",
) -> InboxItemRecord:
    item = db.get(InboxItemRecord, inbox_id)
    if item is None:
        raise KeyError(f"Inbox item {inbox_id} not found")
    item.decision = "rejected"
    item.reason = reason.strip() or item.reason or "Rejected by operator"
    item.reviewed_by = reviewed_by
    item.decided_at = _utcnow()
    if item.opportunity_id:
        opp = db.get(OpportunityRecord, item.opportunity_id)
        if opp is not None:
            opp.status = "rejected"
    db.commit()
    db.refresh(item)
    return item


def reopen_inbox_item(db: Session, inbox_id: int, reviewed_by: str = "operator") -> InboxItemRecord:
    item = db.get(InboxItemRecord, inbox_id)
    if item is None:
        raise KeyError(f"Inbox item {inbox_id} not found")
    if item.decision == "sent" and item.send_mode == "api":
        raise ValueError("Live API-confirmed sends cannot be undone once delivered.")
    item.decision = "pending"
    item.reviewed_by = reviewed_by
    item.published_at = None
    item.publish_result_json = {"mode": "reopened", "detail": "Restored to pending review."}
    if item.opportunity_id:
        opp = db.get(OpportunityRecord, item.opportunity_id)
        if opp is not None:
            opp.status = "in_inbox"
    db.commit()
    db.refresh(item)
    return item


def to_ui_item_dict(item: InboxItemRecord) -> dict[str, Any]:
    """Serialize InboxItemRecord cleanly using UI-compatible status names and truth chips."""
    ui_status = "copy_ready" if item.decision in ("handed_off", "approved") else ("published" if item.decision == "sent" else item.decision)
    return {
        "id": item.id,
        "pillar": normalize_pillar(item.pillar),
        "entity_id": item.client_id,
        "source_ref": item.source_ref,
        "opportunity_id": item.opportunity_id,
        "platform": item.platform,
        "channel_label": item.channel_label,
        "source_url": item.source_url,
        "title": item.title,
        "context_preview": item.context_preview,
        "draft_text": item.draft_text,
        "edited_text": item.edited_text,
        "matched_case_study_id": item.matched_case_study_id,
        "intent_score": item.intent_score,
        "safety_flags_json": item.safety_flags_json or [],
        "status": ui_status,
        "workflow_status": item.decision,
        "origin": item.origin,
        "ai_mode": item.ai_mode,
        "send_mode": item.send_mode,
        "reviewer_notes": item.reason,
        "reviewed_by": item.reviewed_by,
        "reviewed_at": item.decided_at.isoformat() if item.decided_at else None,
        "published_at": item.published_at.isoformat() if item.published_at else None,
        "publish_result_json": item.publish_result_json or {},
        "created_at": item.created_at.isoformat() if item.created_at else None,
        "workflow": item.workflow or "",
        "task_key": item.task_key or "",
        "confidence": float(item.confidence or 0.0),
        "automation_level": item.automation_level or "L2",
        "violations": item.violations_json or [],
        "second_opinion": item.second_opinion_json or {},
    }
