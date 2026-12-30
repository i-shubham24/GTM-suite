"""Board counts and modes for the Content workspace (Find topics -> ... -> Learn)."""

from __future__ import annotations

import os
from typing import Any

from sqlalchemy.orm import Session

from core.connectors.factory import resolve_connector
from core.db.models import (
    ContentCompetitor,
    ContentOutlier,
    ContentRenderJob,
    ContentScheduleItem,
    DraftRecord,
    InboxItemRecord,
)
from core.models.scope import require_client_id, scoped_select
from core.workflow.accuracy import get_controls
from pillar2_content.studio.common import COMMENT_WORKFLOW, PILLAR, POST_WORKFLOW
from pillar2_content.studio.topics import list_topics, week_label

PAUSE_RULES = [
    {"trigger": "A person rejects a piece", "action": "That piece stops, the reason is saved and the topic learns from it."},
    {"trigger": "Fact check finds an unverified claim", "action": "No video build and no scheduling until a person edits the text."},
    {"trigger": "Negative comment", "action": "Alert plus a suggested reply in the Inbox. Nothing is posted automatically."},
    {"trigger": "Post goes viral (over 3x channel median at 48 h)", "action": "Alert: reply to comments, plan a follow-up, consider boosting."},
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
    measured = [s for s in sched if (s.postiz_payload_json or {}).get("checkpoints_done")]
    alerts = sum(len((s.postiz_payload_json or {}).get("alerts") or []) for s in sched)
    controls = get_controls(db, cid)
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
            "learn": {"label": "Learn", "count": len(measured), "alerts": alerts, "comment_replies": len(comment_items)},
        },
        "statuses": by_status,
        "modes": {"youtube": _mode(db, cid, "youtube"), "postiz": _mode(db, cid, "postiz"), "telegram": _mode(db, cid, "telegram"), "keywords": "practice estimate", "media": media_modes()},
        "controls": {"stop_all_sending": bool(controls.get("stop_all_sending")), "stop_reason": controls.get("stop_reason", ""), "paused": POST_WORKFLOW in (controls.get("paused_workflows") or []), "posting": "after approval only"},
        "pause_rules": PAUSE_RULES,
    }
