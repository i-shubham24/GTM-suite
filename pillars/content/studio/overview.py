"""Board counts and modes for the Content workspace (Find topics -> ... -> Learn)."""

from __future__ import annotations

import os
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.connectors.factory import resolve_connector
from core.db.models import (
    AlertRecord,
    ContentCompetitor,
    ContentOutlier,
    ContentRenderJob,
    ContentScheduleItem,
    ControlFlag,
    DraftRecord,
    InboxItemRecord,
)
from core.models.scope import require_client_id, scoped_select, verify_client_record
from core.workflow.accuracy import get_controls, raise_alert
from pillars.content.studio.common import (
    COMMENT_WORKFLOW,
    NEGATIVE_COMMENT_PAUSE_THRESHOLD,
    PILLAR,
    POST_WORKFLOW,
    REJECTION_PAUSE_THRESHOLD,
    VIRAL_MULTIPLIER,
    VIRAL_REVIEW_WORKFLOW,
    iso,
    resume_content_posting,
    utcnow,
)
from pillars.content.studio.topics import list_topics, week_label

PAUSE_RULES = [
    {"trigger": "A post is rejected twice", "action": "Posting pauses and the piece is blocked until an operator reviews it."},
    {"trigger": "Fact check finds an unverified claim", "action": "No video build and no scheduling until a person edits the text."},
    {"trigger": "Negative comment alerts reach threshold (2+)", "action": "Posting pauses and suggested replies wait in the Inbox."},
    {"trigger": "Post goes viral (over 3x channel median at 48 h)", "action": "Operator review opens: reply to comments, plan a follow-up, consider boosting."},
]


def _mode(db: Session, cid: str, service: str) -> str:
    try:
        return resolve_connector(db, cid, service).health().mode
    except Exception:  # noqa: BLE001
        return "practice"


def media_modes() -> dict[str, str]:
    """Which media steps can run for real on this machine (env based; no network probes)."""
    if os.environ.get("MEDIA_FORCE_PRACTICE", "").strip() in ("1", "true", "yes"):
        return {"voice": "practice", "captions": "estimated", "broll": "practice", "render": "practice"}
    return {
        "voice": "real" if os.environ.get("ELEVENLABS_API_KEY") else ("local" if os.environ.get("PIPER_MODEL") else "practice"),
        "captions": "local or estimated",
        "broll": "real" if (os.environ.get("PEXELS_API_KEY") or os.environ.get("PIXABAY_API_KEY")) else "practice",
        "render": "render server" if os.environ.get("VIDEO_SERVICE_URL") else "practice unless the render server is running",
    }


def pause_rules_status(db: Session, client_id: str) -> dict[str, Any]:
    """Live evaluation of all four Content pause rules for this client."""
    cid = require_client_id(client_id)
    controls = get_controls(db, cid)
    flag = db.scalars(
        select(ControlFlag).where(ControlFlag.client_id == cid, ControlFlag.flag == f"pause:{POST_WORKFLOW}")
    ).first()
    paused = bool(flag and flag.active) or (POST_WORKFLOW in (controls.get("paused_workflows") or []))

    sched = db.scalars(scoped_select(ContentScheduleItem, cid)).all()
    twice_rejected = [
        s for s in sched if int((s.postiz_payload_json or {}).get("rejection_count") or 0) >= REJECTION_PAUSE_THRESHOLD
    ]
    rejected_total = [s for s in sched if s.status == "rejected"]

    drafts = db.scalars(
        scoped_select(DraftRecord, cid, DraftRecord.pillar == PILLAR, DraftRecord.kind.in_(("script", "post")))
    ).all()
    blocked_drafts = [d for d in drafts if not ((d.checks_passed_json or {}).get("fact_check") or {}).get("passed", False)]

    neg_alerts = db.scalars(
        scoped_select(AlertRecord, cid, AlertRecord.kind == "content_negative").order_by(AlertRecord.id.desc())
    ).all()
    viral_alerts = db.scalars(
        scoped_select(AlertRecord, cid, AlertRecord.kind == "content_viral").order_by(AlertRecord.id.desc())
    ).all()
    pending_comments = db.scalars(
        scoped_select(
            InboxItemRecord,
            cid,
            InboxItemRecord.pillar == PILLAR,
            InboxItemRecord.workflow == COMMENT_WORKFLOW,
            InboxItemRecord.decision == "pending",
        ).order_by(InboxItemRecord.id.desc())
    ).all()
    pending_viral = db.scalars(
        scoped_select(
            InboxItemRecord,
            cid,
            InboxItemRecord.pillar == PILLAR,
            InboxItemRecord.workflow == VIRAL_REVIEW_WORKFLOW,
            InboxItemRecord.decision == "pending",
        ).order_by(InboxItemRecord.id.desc())
    ).all()

    rules = [
        {
            "id": "rejected_twice",
            "trigger": "A post is rejected twice",
            "action": "Blocks the post and pauses Content publishing until reviewed.",
            "triggered": len(twice_rejected) > 0,
            "active_count": len(twice_rejected),
            "detail": (
                f"{len(twice_rejected)} post(s) rejected twice."
                if twice_rejected
                else (f"{len(rejected_total)} single rejection(s) logged." if rejected_total else "No repeated rejections.")
            ),
        },
        {
            "id": "unverified_claim",
            "trigger": "Fact check flags an unverified claim",
            "action": "Blocks video rendering and scheduling until edited and re-checked.",
            "triggered": len(blocked_drafts) > 0,
            "active_count": len(blocked_drafts),
            "detail": f"{len(blocked_drafts)} draft(s) blocked by fact check." if blocked_drafts else "All drafts pass fact check.",
        },
        {
            "id": "negative_comment",
            "trigger": f"Negative comment alerts reach {NEGATIVE_COMMENT_PAUSE_THRESHOLD}+",
            "action": "Pauses Content publishing and queues suggested replies in Inbox.",
            "triggered": len(neg_alerts) >= NEGATIVE_COMMENT_PAUSE_THRESHOLD or len(pending_comments) > 0,
            "active_count": len(pending_comments) or len(neg_alerts),
            "detail": (
                f"{len(neg_alerts)} negative alert(s), {len(pending_comments)} reply pending in Inbox."
                if (neg_alerts or pending_comments)
                else "No negative comment alerts."
            ),
        },
        {
            "id": "viral_outlier",
            "trigger": f"Post exceeds {VIRAL_MULTIPLIER:.0f}x channel median at 48 h",
            "action": "Opens an operator review to reply to comments and plan a follow-up.",
            "triggered": len(pending_viral) > 0,
            "active_count": len(pending_viral),
            "detail": (
                f"{len(pending_viral)} viral post(s) waiting for operator review."
                if pending_viral
                else (f"{len(viral_alerts)} viral alert(s) reviewed." if viral_alerts else "No viral outlier reviews pending.")
            ),
        },
    ]

    pending_reviews = [
        {
            "inbox_id": item.id,
            "kind": "viral_review" if item.workflow == VIRAL_REVIEW_WORKFLOW else "negative_comment",
            "platform": item.platform,
            "title": item.title,
            "summary": item.context_preview,
            "suggested_action": item.draft_text,
            "source_url": item.source_url,
            "created_at": iso(item.created_at),
        }
        for item in (pending_viral + pending_comments)
    ]

    return {
        "paused": paused,
        "stop_all_sending": bool(controls.get("stop_all_sending")),
        "pause_reason": (flag.reason if (flag and flag.active) else controls.get("stop_reason", "")),
        "thresholds": {
            "rejections": REJECTION_PAUSE_THRESHOLD,
            "negative_comments": NEGATIVE_COMMENT_PAUSE_THRESHOLD,
            "viral_multiplier": VIRAL_MULTIPLIER,
        },
        "counts": {
            "rejected_posts": len(rejected_total),
            "twice_rejected_posts": len(twice_rejected),
            "blocked_drafts": len(blocked_drafts),
            "negative_comment_alerts": len(neg_alerts),
            "viral_alerts": len(viral_alerts),
            "pending_operator_reviews": len(pending_reviews),
        },
        "rules": rules,
        "pending_reviews": pending_reviews,
    }


def resume_pause_rules(db: Session, client_id: str, *, reason: str = "", by: str = "operator") -> dict[str, Any]:
    cid = require_client_id(client_id)
    was_paused = resume_content_posting(db, cid, reason=reason or "Resumed after operator review", set_by=by)
    if was_paused:
        raise_alert(
            db,
            client_id=cid,
            kind="kill_switch",
            severity="info",
            message=f"Content posting resumed by {by}. {reason}".strip(),
        )
    return {"resumed": was_paused, "status": pause_rules_status(db, cid)}


def acknowledge_review(db: Session, client_id: str, inbox_id: int, *, by: str = "operator") -> dict[str, Any]:
    cid = require_client_id(client_id)
    item = verify_client_record(db, InboxItemRecord, inbox_id, cid)
    if item is None or item.pillar != PILLAR:
        raise KeyError("Review item not found.")
    item.decision = "approved"
    item.reviewed_by = by
    item.decided_at = utcnow()
    db.flush()
    return {"inbox_id": item.id, "decision": item.decision, "pause_rules": pause_rules_status(db, cid)}


def overview(db: Session, client_id: str) -> dict[str, Any]:
    cid = require_client_id(client_id)
    week = week_label()
    topics = list_topics(db, cid, week=week)
    comps = db.scalars(scoped_select(ContentCompetitor, cid)).all()
    outliers = db.scalars(scoped_select(ContentOutlier, cid)).all()
    drafts = db.scalars(scoped_select(DraftRecord, cid, DraftRecord.pillar == PILLAR, DraftRecord.kind.in_(("script", "post")))).all()
    blocked = [d for d in drafts if not ((d.checks_passed_json or {}).get("fact_check") or {}).get("passed", False)]
    renders = db.scalars(scoped_select(ContentRenderJob, cid)).all()
    publishable = [r for r in renders if ((r.plan_json or {}).get("result") or {}).get("publishable")]
    sched = db.scalars(scoped_select(ContentScheduleItem, cid)).all()
    by_status: dict[str, int] = {}
    for s in sched:
        by_status[s.status] = by_status.get(s.status, 0) + 1
    comment_items = db.scalars(scoped_select(InboxItemRecord, cid, InboxItemRecord.pillar == PILLAR, InboxItemRecord.workflow == COMMENT_WORKFLOW, InboxItemRecord.decision == "pending")).all()
    viral_items = db.scalars(scoped_select(InboxItemRecord, cid, InboxItemRecord.pillar == PILLAR, InboxItemRecord.workflow == VIRAL_REVIEW_WORKFLOW, InboxItemRecord.decision == "pending")).all()
    measured = [s for s in sched if (s.postiz_payload_json or {}).get("checkpoints_done")]
    alerts = sum(len((s.postiz_payload_json or {}).get("alerts") or []) for s in sched)
    controls = get_controls(db, cid)
    pr_status = pause_rules_status(db, cid)
    return {
        "client_id": cid,
        "week": week,
        "board": {
            "find": {"label": "Find topics", "count": len(topics), "picked": sum(1 for t in topics if t["status"] in ("picked", "used"))},
            "watch": {"label": "Watch competitors", "count": len(outliers), "channels": len(comps)},
            "write": {"label": "Write", "count": len(drafts) - len(blocked), "blocked": len(blocked)},
            "video": {"label": "Make video", "count": len(renders), "publishable": len(publishable)},
            "approve": {"label": "Approve", "count": by_status.get("awaiting_approval", 0), "drafts": by_status.get("draft", 0)},
            "post": {"label": "Post", "count": by_status.get("sent", 0), "scheduled": by_status.get("scheduled", 0), "handed_off": by_status.get("handed_off", 0), "failed": by_status.get("failed", 0) + by_status.get("partly_failed", 0), "held": by_status.get("held", 0)},
            "learn": {"label": "Learn", "count": len(measured), "alerts": alerts, "comment_replies": len(comment_items), "viral_reviews": len(viral_items)},
        },
        "statuses": by_status,
        "modes": {"youtube": _mode(db, cid, "youtube"), "postiz": _mode(db, cid, "postiz"), "telegram": _mode(db, cid, "telegram"), "keywords": "practice estimate", "media": media_modes()},
        "controls": {"stop_all_sending": bool(controls.get("stop_all_sending")), "stop_reason": controls.get("stop_reason", ""), "paused": pr_status["paused"], "pause_reason": pr_status["pause_reason"], "posting": "after approval only"},
        "pause_rules": PAUSE_RULES,
        "pause_rules_status": pr_status,
    }
