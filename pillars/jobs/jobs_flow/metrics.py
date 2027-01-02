"""Live counts for the Jobs workflow board (Find -> Check -> Write -> Approve -> Submit -> Track -> Learn)."""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from core.db.models import FindRecord, InboxItemRecord, OpportunityRecord
from core.models.scope import require_client_id
from pillars.jobs.jobs_flow.common import (
    PILLAR,
    TASK_PROPOSAL,
    TASK_SCAN,
    WORKFLOW,
    get_settings,
    utcnow,
)


def overview(db: Session, client_id: str) -> dict[str, Any]:
    from pillars.jobs.jobs_flow.proposals import win_rates
    from pillars.jobs.jobs_flow.sources import latest_runs, resolve_freelancer
    from pillars.jobs.jobs_flow.team_tasks import list_tasks

    cid = require_client_id(client_id)
    day = utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    statuses = {
        str(s): int(n)
        for s, n in db.execute(
            select(OpportunityRecord.status, func.count(OpportunityRecord.id)).where(OpportunityRecord.client_id == cid, OpportunityRecord.pillar == PILLAR).group_by(OpportunityRecord.status)
        ).all()
    }
    found_today = int(db.scalar(select(func.count(FindRecord.id)).where(FindRecord.client_id == cid, FindRecord.pillar == PILLAR, FindRecord.created_at >= day)) or 0)
    by_platform = {
        str(p): int(n)
        for p, n in db.execute(select(FindRecord.platform, func.count(FindRecord.id)).where(FindRecord.client_id == cid, FindRecord.pillar == PILLAR).group_by(FindRecord.platform)).all()
    }
    traps = 0
    for raw in db.scalars(select(FindRecord.raw_json).where(FindRecord.client_id == cid, FindRecord.pillar == PILLAR)).all():
        if ((raw or {}).get("score") or {}).get("trap"):
            traps += 1
    edits = int(db.scalar(select(func.count(InboxItemRecord.id)).where(InboxItemRecord.client_id == cid, InboxItemRecord.pillar == PILLAR, InboxItemRecord.edited_text != "")) or 0)
    wr = win_rates(db, cid)["total"]
    tasks = list_tasks(db, cid, pillar=PILLAR)
    level, threshold = "L2", 0.8
    stop, paused = False, False
    try:
        from core.workflow.accuracy import (
            get_level,
            is_sending_stopped,
            is_workflow_paused,
        )

        level, threshold = get_level(db, cid, TASK_PROPOSAL)
        stop = is_sending_stopped(db)
        paused = is_workflow_paused(db, cid, WORKFLOW)
        scan_level, _ = get_level(db, cid, TASK_SCAN)
    except Exception:  # noqa: BLE001
        scan_level = "L2"
    fl = resolve_freelancer(db, cid)
    from pillars.jobs.email_alerts import EMAIL_PLATFORMS
    from pillars.jobs.jobs_flow.sources import connector_if_real

    boards_real = connector_if_real(db, cid, "job_boards", "JobBoardsRealConnector") is not None
    upwork_api_real = connector_if_real(db, cid, "upwork_api", "UpworkApiRealConnector") is not None
    alert_names = ", ".join(spec.label for spec in EMAIL_PLATFORMS.values())
    runs = latest_runs(db, cid, limit=5)
    last_alert = next((r for r in runs if r["kind"] == "alerts"), None)
    settings = get_settings(db, cid)
    return {
        "client_id": cid,
        "board": {
            "find": {"count": found_today, "label": "Jobs found today", "by_platform": by_platform},
            "check": {"count": statuses.get("qualified", 0), "label": "Good fits waiting for a draft", "skipped": statuses.get("skipped", 0), "traps": traps},
            "write": {"count": statuses.get("in_inbox", 0) + statuses.get("drafted", 0), "label": "Proposals drafted"},
            "approve": {"count": statuses.get("in_inbox", 0), "label": "Proposals to review", "approved": statuses.get("approved", 0)},
            "send": {"count": statuses.get("sent", 0) + statuses.get("replied", 0) + statuses.get("won", 0) + statuses.get("lost", 0), "label": "Submitted by hand"},
            "track": {"count": wr["open"], "label": "Waiting for client", "replied": wr["replied"], "hired": wr["hired"]},
            "learn": {"count": edits, "label": "Proposals edited by a person", "win_rate": wr["win_rate"], "reply_rate": wr["reply_rate"]},
            "statuses": statuses,
        },
        "sources": {
            "freelancer": {"mode": fl.mode, "detail": fl.detail},
            "upwork_fiverr_alerts": {"mode": "gmail", "detail": f"Read from {alert_names} alert emails by the Gmail ingest job.", "last_run": last_alert},
            "job_boards": (
                {"mode": "real", "detail": "Live Remotive and HN Who is hiring jobs, labelled 'Job board'."} if boards_real
                else {"mode": "practice", "detail": "Practice samples, labelled 'Job board'. Switch 'Public job boards' to Real in Connections."}
            ),
            "upwork_api": (
                {"mode": "real", "detail": "Upwork API job search (approved key)."} if upwork_api_real
                else {"mode": "off", "detail": "Needs an approved Upwork API key; Upwork jobs come from alert emails until then."}
            ),
        },
        "settings": settings,
        "open_tasks": len(tasks),
        "controls": {"stop_all_sending": stop, "paused": paused, "level": level, "threshold": threshold, "scan_level": scan_level, "submitting": "manual"},
        "last_run": runs[0] if runs else None,
    }


def win_rate_metrics(db: Session, client_id: str) -> dict[str, Any]:
    """Win rates by service line, budget band, and platform plus funnel and filter counts."""
    from pillars.jobs.jobs_flow.proposals import win_rates

    cid = require_client_id(client_id)
    wr = win_rates(db, cid)
    statuses = {
        str(s): int(n)
        for s, n in db.execute(
            select(OpportunityRecord.status, func.count(OpportunityRecord.id)).where(
                OpportunityRecord.client_id == cid, OpportunityRecord.pillar == PILLAR
            ).group_by(OpportunityRecord.status)
        ).all()
    }
    total_found = int(db.scalar(select(func.count(FindRecord.id)).where(FindRecord.client_id == cid, FindRecord.pillar == PILLAR)) or 0)
    traps = 0
    for raw in db.scalars(select(FindRecord.raw_json).where(FindRecord.client_id == cid, FindRecord.pillar == PILLAR)).all():
        if ((raw or {}).get("score") or {}).get("trap"):
            traps += 1
    total_items = int(db.scalar(select(func.count(InboxItemRecord.id)).where(InboxItemRecord.client_id == cid, InboxItemRecord.pillar == PILLAR)) or 0)
    edited_items = int(
        db.scalar(
            select(func.count(InboxItemRecord.id)).where(
                InboxItemRecord.client_id == cid, InboxItemRecord.pillar == PILLAR, InboxItemRecord.edited_text != ""
            )
        )
        or 0
    )
    skipped = statuses.get("skipped", 0)
    return {
        "client_id": cid,
        "win_rates": wr,
        "funnel": {
            "found": total_found,
            "skipped": skipped,
            "traps": traps,
            "bad_fit_rejected_rate": round(skipped / total_found, 3) if total_found else 0.0,
            "qualified": total_found - skipped,
            "drafted": total_items,
            "edited_by_person": edited_items,
            "light_or_no_edit_rate": round((total_items - edited_items) / total_items, 3) if total_items else 0.0,
            **wr["total"],
        },
    }
