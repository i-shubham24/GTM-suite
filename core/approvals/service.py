"""Unified approval queue workflow with safety caps and publish delegation."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from core.config import get_settings
from core.db.models import ApprovalItem, QAOpportunity, QASetting

PublisherFn = Callable[[ApprovalItem, str], dict]


def _ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def list_approvals(
    db: Session,
    status: str | None = None,
    pillar: str | None = None,
    entity_id: str | None = None,
    platform: str | None = None,
    min_score: int | None = None,
    limit: int = 100,
) -> list[ApprovalItem]:
    """Query approval items ordered by recency and intent score."""
    stmt = select(ApprovalItem)
    if status and status != "all":
        stmt = stmt.where(ApprovalItem.status == status)
    if pillar and pillar != "all":
        stmt = stmt.where(ApprovalItem.pillar == pillar)
    if entity_id and entity_id != "all":
        stmt = stmt.where(ApprovalItem.entity_id == entity_id)
    if platform and platform != "all":
        stmt = stmt.where(ApprovalItem.platform == platform)
    if min_score is not None:
        stmt = stmt.where(ApprovalItem.intent_score >= min_score)
    stmt = stmt.order_by(ApprovalItem.intent_score.desc(), ApprovalItem.created_at.desc()).limit(limit)
    return list(db.scalars(stmt).all())


def get_effective_text(item: ApprovalItem) -> str:
    """Return edited reply text if present, otherwise the original AI draft."""
    return (item.edited_text or "").strip() or item.draft_text


def update_draft(
    db: Session,
    approval_id: int,
    edited_text: str,
    reviewer_notes: str | None = None,
) -> ApprovalItem:
    item = db.get(ApprovalItem, approval_id)
    if item is None:
        raise KeyError(f"Approval item {approval_id} not found")
    item.edited_text = edited_text.strip()
    if reviewer_notes is not None:
        item.reviewer_notes = reviewer_notes.strip()
    db.commit()
    db.refresh(item)
    return item


def reject_item(
    db: Session,
    approval_id: int,
    reason: str = "",
    reviewed_by: str = "operator",
) -> ApprovalItem:
    item = db.get(ApprovalItem, approval_id)
    if item is None:
        raise KeyError(f"Approval item {approval_id} not found")
    now = datetime.now(timezone.utc)
    item.status = "rejected"
    item.reviewer_notes = reason.strip() or item.reviewer_notes
    item.reviewed_by = reviewed_by
    item.reviewed_at = now
    if item.opportunity_id:
        opp = db.get(QAOpportunity, item.opportunity_id)
        if opp is not None:
            opp.status = "rejected"
    db.commit()
    db.refresh(item)
    return item


def get_platform_safety_snapshot(
    db: Session,
    platform: str,
    entity_id: str = "humble_solutions",
) -> dict[str, int]:
    """Return daily post usage, dynamic safety caps, and remaining cooldown minutes scoped per client."""
    settings = get_settings()
    qa_cfg = db.get(QASetting, entity_id)
    daily_limit = qa_cfg.daily_post_cap if qa_cfg is not None else settings.pillar3_daily_auto_post_limit
    cooldown_minutes = qa_cfg.cooldown_minutes if qa_cfg is not None else settings.pillar3_cooldown_minutes

    now = datetime.now(timezone.utc)
    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)

    posted_today = (
        db.scalar(
            select(func.count(ApprovalItem.id)).where(
                ApprovalItem.entity_id == entity_id,
                ApprovalItem.platform == platform,
                ApprovalItem.status == "published",
                ApprovalItem.published_at >= day_start,
            )
        )
        or 0
    )

    last_published_at = _ensure_utc(
        db.scalar(
            select(func.max(ApprovalItem.published_at)).where(
                ApprovalItem.entity_id == entity_id,
                ApprovalItem.platform == platform,
                ApprovalItem.status == "published",
            )
        )
    )
    cooldown_remaining_minutes = 0
    if last_published_at is not None:
        elapsed = now - last_published_at
        cooldown = timedelta(minutes=cooldown_minutes)
        if elapsed < cooldown:
            cooldown_remaining_minutes = int((cooldown - elapsed).total_seconds() // 60) + 1

    return {
        "posted_today": int(posted_today),
        "daily_limit": int(daily_limit),
        "cooldown_minutes": int(cooldown_minutes),
        "cooldown_remaining_minutes": cooldown_remaining_minutes,
    }


def _check_publish_safety(db: Session, platform: str, entity_id: str = "humble_solutions") -> str | None:
    """Enforce daily auto-post cap and per-platform cooldown before live API posting."""
    snap = get_platform_safety_snapshot(db, platform, entity_id=entity_id)
    if snap["posted_today"] >= snap["daily_limit"]:
        return (
            f"Daily auto-post limit reached for {platform} "
            f"({snap['posted_today']}/{snap['daily_limit']}). Saved as copy_ready instead."
        )
    if snap["cooldown_remaining_minutes"] > 0:
        return (
            f"Cooldown active for {platform} (~{snap['cooldown_remaining_minutes']}m left). "
            "Saved as copy_ready for safe manual posting."
        )
    return None


def approve_item(
    db: Session,
    approval_id: int,
    edited_text: str | None = None,
    reviewer_notes: str | None = None,
    publish_now: bool = False,
    mark_posted: bool = False,
    reviewed_by: str = "operator",
    publisher_fn: PublisherFn | None = None,
) -> ApprovalItem:
    """Approve an item and optionally publish via API or mark copy-ready/posted."""
    item = db.get(ApprovalItem, approval_id)
    if item is None:
        raise KeyError(f"Approval item {approval_id} not found")

    now = datetime.now(timezone.utc)
    if edited_text is not None:
        item.edited_text = edited_text.strip()
    if reviewer_notes is not None:
        item.reviewer_notes = reviewer_notes.strip()

    item.reviewed_by = reviewed_by
    item.reviewed_at = now
    final_text = get_effective_text(item)

    if mark_posted:
        item.status = "published"
        item.send_mode = "manual"
        item.published_at = now
        item.publish_result_json = {"mode": "manual_confirmed", "detail": "Marked as posted manually by operator."}
    elif publish_now and publisher_fn is not None:
        safety_block = _check_publish_safety(db, item.platform, entity_id=item.entity_id)
        if safety_block:
            item.status = "copy_ready"
            item.send_mode = "manual"
            item.publish_result_json = {"mode": "safety_downgrade", "detail": safety_block}
        else:
            result = publisher_fn(item, final_text)
            if result.get("published"):
                item.status = "published"
                item.send_mode = "api"
                item.published_at = now
            elif result.get("copy_ready"):
                item.status = "copy_ready"
                item.send_mode = "manual"
            else:
                item.status = "failed"
                item.send_mode = "not_sent"
            item.publish_result_json = result
    else:
        item.status = "copy_ready"
        item.send_mode = "manual"
        item.publish_result_json = {
            "mode": "copy_ready",
            "detail": "Approved for 1-click copy and manual posting.",
        }

    if item.opportunity_id:
        opp = db.get(QAOpportunity, item.opportunity_id)
        if opp is not None:
            if item.status == "published":
                opp.status = "posted"
            elif item.status in ("approved", "copy_ready"):
                opp.status = "approved"
            else:
                opp.status = "drafted"

    db.commit()
    db.refresh(item)
    return item


def reopen_item(
    db: Session,
    approval_id: int,
    reviewed_by: str = "operator",
) -> ApprovalItem:
    """Undo a copy_ready or rejected decision back to pending (live published posts stay locked)."""
    item = db.get(ApprovalItem, approval_id)
    if item is None:
        raise KeyError(f"Approval item {approval_id} not found")
    if item.status == "published" and (item.publish_result_json or {}).get("mode") in (
        "reddit_oauth",
        "discord_bot",
    ):
        raise ValueError("Published external replies cannot be undone automatically once delivered.")

    item.status = "pending"
    item.reviewed_by = reviewed_by
    item.published_at = None
    item.publish_result_json = {"mode": "reopened", "detail": "Restored to pending review."}
    if item.opportunity_id:
        opp = db.get(QAOpportunity, item.opportunity_id)
        if opp is not None:
            opp.status = "drafted"
    db.commit()
    db.refresh(item)
    return item
