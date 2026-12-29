"""Single Inbox service backed by inbox_items + finds + opportunities + drafts + sends."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from core.connectors.factory import resolve_connector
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
) -> list[InboxItemRecord]:
    stmt = select(InboxItemRecord)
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
) -> InboxItemRecord:
    """Approve an inbox item and wire straight into the right Connector.send() or manual handoff."""
    item = db.get(InboxItemRecord, inbox_id)
    if item is None:
        raise KeyError(f"Inbox item {inbox_id} not found")

    now = _utcnow()
    if edited_text is not None and edited_text.strip():
        item.edited_text = edited_text.strip()
    if reviewer_notes:
        item.reason = reviewer_notes.strip()
    item.reviewed_by = reviewed_by
    item.decided_at = now
    final_text = (item.edited_text or "").strip() or item.draft_text

    opp = db.get(OpportunityRecord, item.opportunity_id) if item.opportunity_id else None
    plat = (item.platform or "manual").lower()

    if mark_posted:
        item.decision = "sent"
        item.send_mode = "manual"
        item.published_at = now
        if live_url.strip():
            item.source_url = live_url.strip()
        item.publish_result_json = {"mode": "manual_confirmed", "detail": "Marked as sent by operator.", "live_url": live_url}
        db.add(
            SendRecord(
                client_id=item.client_id,
                inbox_item_id=item.id,
                opportunity_id=item.opportunity_id,
                pillar=item.pillar,
                channel=plat,
                send_mode="manual",
                live_url=live_url.strip(),
            )
        )
        if opp is not None:
            opp.status = "sent"
    elif publish_now and plat not in COPY_ONLY_PLATFORMS:
        snap = get_platform_safety_snapshot(db, plat, entity_id=item.client_id)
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

            svc = _connector_for_platform(plat)
            conn = resolve_connector(db, item.client_id, svc)
            res = conn.send(
                client_id=item.client_id,
                payload={
                    "approval_id": item.id,
                    "title": item.title,
                    "text": final_text,
                    "platform": plat,
                    "channel_label": item.channel_label,
                },
            )
            if res.error:
                item.decision = "failed"
                item.send_mode = "not_sent"
                item.publish_result_json = {"mode": "error", "detail": res.error}
                db.add(
                    SendRecord(
                        client_id=item.client_id,
                        inbox_item_id=item.id,
                        opportunity_id=item.opportunity_id,
                        pillar=item.pillar,
                        channel=plat,
                        send_mode="not_sent",
                        error=res.error,
                    )
                )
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
                }
                db.add(
                    SendRecord(
                        client_id=item.client_id,
                        inbox_item_id=item.id,
                        opportunity_id=item.opportunity_id,
                        pillar=item.pillar,
                        channel=plat,
                        send_mode="api",
                        live_url=res.live_url,
                        external_message_id=res.external_id,
                    )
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
                }
                db.add(
                    SendRecord(
                        client_id=item.client_id,
                        inbox_item_id=item.id,
                        opportunity_id=item.opportunity_id,
                        pillar=item.pillar,
                        channel=plat,
                        send_mode=item.send_mode,
                        external_message_id=res.external_id,
                    )
                )
                if opp is not None:
                    opp.status = "handed_off"
    else:
        item.decision = "handed_off"
        item.send_mode = "manual"
        item.publish_result_json = {"mode": "copy_ready", "detail": "Approved for 1-click copy & manual send."}
        db.add(
            SendRecord(
                client_id=item.client_id,
                inbox_item_id=item.id,
                opportunity_id=item.opportunity_id,
                pillar=item.pillar,
                channel=plat,
                send_mode="manual",
            )
        )
        if opp is not None:
            opp.status = "handed_off"

    db.commit()
    db.refresh(item)
    return item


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
    }
