"""Plain-language activity feed for one client, read-only.

Sources: runs, ai_calls, alerts and sends. Every number in a line comes from the row it describes.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import desc, or_, select
from sqlalchemy.orm import Session

from core.models.scope import require_client_id

# workflow -> (helper name shown on the avatar, plural noun for what it checks)
HELPERS: dict[str, tuple[str, str]] = {
    "jobs_find_check": ("Job Finder", "jobs"),
    "jobs_scan": ("Job Finder", "jobs"),
    "jobs_alert_ingest": ("Job Finder", "job alerts"),
    "communities_find_check": ("Community Finder", "threads"),
    "communities_finder": ("Community Finder", "threads"),
    "communities_tracker": ("Reply Tracker", "posted replies"),
    "content_competitor_watch": ("Competitor Watcher", "competitor videos"),
    "content_results_reader": ("Results Reader", "posts"),
    "content_topic_finder": ("Topic Finder", "topic ideas"),
    "outbound_lead_find": ("Lead Finder", "leads"),
    "outbound_pipeline": ("Lead Finder", "leads"),
    "outbound_reply_sorter": ("Reply Sorter", "replies"),
    "outbound_reply_run": ("Reply Sorter", "replies"),
    "outbound_call_log": ("Call Logger", "calls"),
    "tenders_find_read": ("Tender Reader", "tenders"),
    "tenders_pull": ("Tender Reader", "tenders"),
    "tenders_reminders": ("Tender Reader", "deadlines"),
    "offline_shop_scan": ("Shop Finder", "shops"),
    "offline_shop_find": ("Shop Finder", "shops"),
    "offline_agency_find": ("Agency Finder", "agencies"),
    "inbound_desk": ("Inbound Desk", "leads"),
    "daily_planner": ("Daily Planner", "tasks"),
    "gmail_ingest": ("Gmail Reader", "emails"),
    "calendar_sync": ("Calendar Sync", "events"),
    "money_weekly_report": ("Money Reporter", "deals"),
    "money_followups": ("Follow-up Watcher", "deals"),
    "money_commissions": ("Commission Tracker", "deals"),
    "money_case_studies": ("Case Study Writer", "won deals"),
}

HELPER_AI_NAMES: dict[str, str] = {
    "lead_checker_jobs": "Job Checker",
    "lead_checker_threads": "Thread Checker",
    "lead_checker_companies": "Company Checker",
    "bid_writer": "Proposal Writer",
    "reply_writer": "Reply Writer",
    "email_writer": "Email Writer",
    "reply_sorter": "Reply Sorter",
    "inbound_replier": "Inbound Replier",
    "topic_finder": "Topic Finder",
    "script_writer": "Script Writer",
    "fact_checker": "Fact Checker",
    "assistant": "Assistant",
}

PILLAR_NAMES: dict[str, str] = {
    "jobs": "Jobs", "communities": "Communities", "content": "Content", "outbound": "Outbound",
    "tenders": "Tenders", "offline": "Offline", "inbound": "Inbound", "shared": "Shared",
}


def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _num(counts: dict[str, Any], *keys: str) -> int | None:
    for k in keys:
        v = counts.get(k)
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            return int(v)
    return None


def _helper_for(workflow: str) -> tuple[str, str]:
    return HELPERS.get(workflow, (workflow.replace("_", " ").title(), "items"))


def run_line(workflow: str, status: str, counts: dict[str, Any], summary: str) -> str:
    helper, noun = _helper_for(workflow)
    if status in ("skipped", "paused"):
        return f"{helper} was {status}" + (f": {summary}" if summary else ".")
    if status == "failed":
        return f"{helper} failed" + (f": {summary}" if summary else ".")
    if status == "running":
        return f"{helper} is running."
    checked = _num(counts, "found", "new_finds", "checked", "results")
    good = _num(counts, "qualified")
    drafted = _num(counts, "drafted")
    if checked is None:
        return f"{helper}: {summary}" if summary else f"{helper} finished."
    parts = [f"{helper} checked {checked} {noun}"]
    if good is not None:
        parts.append(f"{good} good {'fit' if good == 1 else 'fits'}")
    if drafted:
        parts.append(f"{drafted} {'draft' if drafted == 1 else 'drafts'} written")
    return ", ".join(parts)


def send_line(pillar: str, channel: str, mode: str, error: str, live_url: str) -> tuple[str, str]:
    where = channel or "manual"
    name = PILLAR_NAMES.get(pillar, pillar.title())
    if error:
        return f"{name}: send on {where} failed ({error[:80]})", "danger"
    if mode == "api":
        return f"{name}: sent on {where}, confirmed by the platform", "done"
    if mode == "manual":
        return (f"{name}: posted on {where} by a person" if live_url else f"{name}: handed to a person to post on {where}"), "waiting"
    if mode == "practice":
        return f"{name}: practice send on {where}, nothing went out", "neutral"
    return f"{name}: not sent on {where}", "neutral"


def activity_feed(db: Session, client_id: str, *, limit: int = 40) -> dict[str, Any]:
    """Newest first. Each event: id, kind, helper, text, at, tone, chips."""
    from core.db.models import AICallRecord, AlertRecord, RunRecord, SendRecord

    cid = require_client_id(client_id)
    limit = max(1, min(int(limit or 40), 200))
    events: list[dict[str, Any]] = []

    runs = db.scalars(select(RunRecord).where(RunRecord.client_id == cid).order_by(desc(RunRecord.started_at), desc(RunRecord.id)).limit(limit)).all()
    run_ids = [r.id for r in runs]
    ai_by_run: dict[int, dict[str, int]] = {}
    if run_ids:
        for c in db.scalars(select(AICallRecord).where(AICallRecord.client_id == cid, AICallRecord.run_id.in_(run_ids))).all():
            slot = ai_by_run.setdefault(int(c.run_id), {"real": 0, "practice": 0})
            slot["real" if c.ai_mode == "real" else "practice"] += 1
    for r in runs:
        counts = dict(r.counts_json or {})
        ai = ai_by_run.get(r.id, {})
        chips: list[str] = [f"trigger: {r.trigger}"]
        if ai.get("real"):
            chips.append(f"AI real x{ai['real']}")
        if ai.get("practice"):
            chips.append(f"AI practice x{ai['practice']}")
        mode = counts.get("mode") or counts.get("freelancer_mode")
        if isinstance(mode, str) and mode:
            chips.append(f"source: {mode}")
        tone = {"completed": "done", "failed": "danger", "skipped": "neutral", "paused": "waiting", "running": "waiting"}.get(r.status, "neutral")
        events.append({
            "id": f"run-{r.id}",
            "kind": "run",
            "helper": _helper_for(r.workflow)[0],
            "workflow": r.workflow,
            "text": run_line(r.workflow, r.status, counts, r.summary or ""),
            "at": _aware(r.started_at),
            "tone": tone,
            "status": r.status,
            "chips": chips,
            "counts": {k: v for k, v in counts.items() if isinstance(v, (int, float)) and not isinstance(v, bool)},
        })

    # AI calls outside a run (assistant turns, single drafts): grouped per helper, AI mode and hour.
    loose = db.scalars(
        select(AICallRecord).where(AICallRecord.client_id == cid, AICallRecord.run_id.is_(None)).order_by(desc(AICallRecord.created_at), desc(AICallRecord.id)).limit(limit * 10)
    ).all()
    groups: dict[tuple[str, str, str], dict[str, Any]] = {}
    for c in loose:
        at = _aware(c.created_at)
        bucket = at.strftime("%Y-%m-%dT%H") if at else ""
        key = (c.helper_name, c.ai_mode, bucket)
        g = groups.get(key)
        if g is None:
            g = groups[key] = {"first": c, "at": at, "n": 0, "errors": 0, "cost": 0.0}
        g["n"] += 1
        g["errors"] += 1 if c.error else 0
        g["cost"] += float(c.cost_usd or 0.0)
    for (helper_name, ai_mode, _bucket), g in groups.items():
        name = HELPER_AI_NAMES.get(helper_name, helper_name.replace("_", " ").title())
        n = g["n"]
        text = f"{name} made {n} AI {'call' if n == 1 else 'calls'} ({ai_mode})"
        if g["errors"]:
            text += f", {g['errors']} with an error"
        if g["cost"]:
            text += f", cost ${g['cost']:.4f}"
        events.append({
            "id": f"ai-{g['first'].id}", "kind": "ai_call", "helper": name, "workflow": "", "text": text,
            "at": g["at"], "tone": "danger" if g["errors"] else ("done" if ai_mode == "real" else "neutral"),
            "status": "error" if g["errors"] else "ok", "chips": [f"AI {ai_mode}"], "counts": {"calls": n},
        })

    alerts = db.scalars(
        select(AlertRecord).where(or_(AlertRecord.client_id == cid, AlertRecord.client_id == "*")).order_by(desc(AlertRecord.created_at), desc(AlertRecord.id)).limit(limit)
    ).all()
    for a in alerts:
        events.append({
            "id": f"alert-{a.id}", "kind": "alert", "helper": "Safety Monitor", "workflow": "",
            "text": a.message or a.kind.replace("_", " "), "at": _aware(a.created_at),
            "tone": "danger" if a.severity == "critical" else ("waiting" if a.severity == "warning" else "neutral"),
            "status": a.severity, "chips": [a.kind.replace("_", " "), f"via {a.delivered_via}"], "counts": {},
        })

    sends = db.scalars(select(SendRecord).where(SendRecord.client_id == cid).order_by(desc(SendRecord.sent_at), desc(SendRecord.id)).limit(limit)).all()
    for s in sends:
        text, tone = send_line(s.pillar, s.channel, s.send_mode, s.error, s.live_url)
        events.append({
            "id": f"send-{s.id}", "kind": "send", "helper": "Sender", "workflow": "", "text": text,
            "at": _aware(s.sent_at), "tone": tone, "status": s.send_mode,
            "chips": [f"send: {s.send_mode}"] + (["live link"] if s.live_url else []), "counts": {},
        })

    epoch = datetime(1970, 1, 1, tzinfo=timezone.utc)
    events.sort(key=lambda e: (e["at"] or epoch, e["id"]), reverse=True)
    events = events[:limit]
    totals = {"runs": len(runs), "ai_calls": len(loose) + sum(sum(v.values()) for v in ai_by_run.values()), "alerts": len(alerts), "sends": len(sends)}
    for e in events:
        e["at"] = e["at"].isoformat() if e["at"] else None
    return {"client_id": cid, "events": events, "totals": totals, "limit": limit}
