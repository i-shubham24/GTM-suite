"""Results reader: 48 h and 7 day checks -> topic and hook scores, viral and negative-comment alerts.

Stats sources:
* YouTube posts with a healthy YouTube key: real view / like / comment counts (``live``).
* Other platforms: Postiz analytics is not wired in the connector yet, so a real post with no stats
  source is skipped with a plain note (never invented).
* Practice (handed-off practice sends): recorded sample numbers and sample comments (``sample``).

Pause-the-loop rules here:
* views at 48 h > 3x our channel median -> "viral" alert (reply to comments, follow-up, consider boosting)
* negative comment -> alert + suggested reply in the Inbox (never posted automatically)
"""

from __future__ import annotations

import hashlib
import json
import statistics
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from core.connectors.factory import resolve_connector
from core.connectors.real.delivery_media import YouTubeRealConnector
from core.db.models import (
    AlertRecord,
    ContentScheduleItem,
    ContentTrend,
    DraftRecord,
    InboxItemRecord,
    OutcomeRecord,
    SendRecord,
)
from core.models.scope import require_client_id, scoped_select
from core.workflow.accuracy import raise_alert
from pillars.content.studio import youtube_client as yt
from pillars.content.studio.common import (
    COMMENT_WORKFLOW,
    NEGATIVE_COMMENT_PAUSE_THRESHOLD,
    PILLAR,
    RESULTS_RUN,
    TASK_KEY,
    VIRAL_MULTIPLIER,
    VIRAL_REVIEW_WORKFLOW,
    as_utc,
    clean_copy,
    finish_run,
    iso,
    parse_iso,
    pause_content_posting,
    platform_label,
    start_run,
    utcnow,
)
from pillars.content.studio.scripts import record_hook_result
from pillars.content.studio.topics import note_on_topic

FIXTURES = Path(__file__).parent / "fixtures"
CHECKPOINTS = (("48h", timedelta(hours=48)), ("7d", timedelta(days=7)))
NEGATIVE_WORDS = ("scam", "waste", "terrible", "awful", "useless", "hate", "worst", "garbage", "liar", "fake", "rip off", "ripoff", "spam", "trash", "angry", "disappointed")
PRACTICE_BASELINE = 400  # sample channel median used only for practice items
MIN_MEDIAN_SAMPLES = 3

StatsProvider = Callable[[ContentScheduleItem, str, dict[str, Any], str], dict[str, Any] | None]


def is_negative(text: str) -> bool:
    t = (text or "").lower()
    return any(w in t for w in NEGATIVE_WORDS)


def suggested_reply(comment: str) -> str:
    return clean_copy(
        "Thanks for saying this openly. Fair point that a post cannot show everything. "
        "The steps in the video work without hiring anyone, and if something did not work for you, tell us what you tried and we will help you fix it."
    )


def _practice_comments() -> list[dict[str, Any]]:
    return json.loads((FIXTURES / "practice_comments.json").read_text(encoding="utf-8"))


def practice_stats(row: ContentScheduleItem, account_id: str, result: dict[str, Any], checkpoint: str) -> dict[str, Any]:
    """Deterministic sample numbers so the loop is visible in Practice Mode."""
    h = int(hashlib.sha256(f"{row.id}:{account_id}".encode()).hexdigest(), 16)
    views48 = 150 + h % 900
    views = views48 if checkpoint == "48h" else int(views48 * 1.6)
    return {
        "views": views,
        "clicks": max(1, views // 40),
        "leads": (h // 7) % 3 if checkpoint == "7d" else 0,
        "comments": _practice_comments() if checkpoint == "48h" else [],
        "origin": "sample",
    }


def default_stats(db: Session, cid: str) -> StatsProvider:
    conn = resolve_connector(db, cid, "youtube")
    key = conn.api_key if isinstance(conn, YouTubeRealConnector) else ""

    def provider(row: ContentScheduleItem, account_id: str, result: dict[str, Any], checkpoint: str) -> dict[str, Any] | None:
        if result.get("send_mode") == "practice":
            return practice_stats(row, account_id, result, checkpoint)
        url = str(result.get("live_url") or "")
        if result.get("platform") == "youtube" and key and url:
            vid = yt.video_id_from_url(url)
            stats = yt.fetch_video_stats_api(key, [vid]).get(vid)
            if stats:
                return {"views": stats["views"], "clicks": 0, "leads": 0, "comments": [], "origin": "live", "comment_count": stats["comments"]}
        return None  # no honest stats source for this post yet

    return provider


def channel_median(db: Session, cid: str, platform: str, *, exclude_id: int) -> tuple[float, str]:
    """Median 48 h views of our own earlier posts on this platform (needs 3+), else unknown."""
    vals: list[int] = []
    for r in db.scalars(scoped_select(ContentScheduleItem, cid)).all():
        if r.id == exclude_id:
            continue
        res = (r.postiz_payload_json or {}).get("results", {})
        for acct in res.values():
            m = (acct.get("48h") or {}) if isinstance(acct, dict) else {}
            if acct.get("platform") == platform and m.get("views") is not None and m.get("origin") != "sample":
                vals.append(int(m["views"]))
    if len(vals) >= MIN_MEDIAN_SAMPLES:
        return float(statistics.median(vals)), "measured"
    return 0.0, "not enough posts"


def due_checkpoints(row: ContentScheduleItem, now) -> list[str]:
    p = row.postiz_payload_json or {}
    start = parse_iso(p.get("sent_at") or p.get("handed_off_at"))
    if start is None:
        return []
    done = set(p.get("checkpoints_done") or [])
    return [name for name, delta in CHECKPOINTS if name not in done and now >= start + delta]


def _first_send(db: Session, cid: str, row: ContentScheduleItem) -> SendRecord | None:
    if not row.approval_id:
        return None
    return db.scalars(scoped_select(SendRecord, cid, SendRecord.inbox_item_id == row.approval_id).order_by(SendRecord.id)).first()


def _alert(db: Session, cid: str, row: ContentScheduleItem, p: dict[str, Any], kind: str, message: str, severity: str = "warning", extra: dict[str, Any] | None = None) -> None:
    raise_alert(db, client_id=cid, kind=kind, message=message, severity=severity)
    p.setdefault("alerts", []).append({"kind": kind, "message": message, "at": iso(utcnow()), **(extra or {})})


def read_one(db: Session, cid: str, row: ContentScheduleItem, checkpoint: str, provider: StatsProvider) -> dict[str, Any]:
    p = dict(row.postiz_payload_json or {})
    results = dict(p.get("results") or {})
    accounts = p.get("accounts_result") or {}
    measured = 0
    skipped: list[str] = []
    seen_comments = set(p.get("comments_seen") or [])
    seen_viral = set(p.get("viral_reviews_created") or [])
    src = (p.get("compose") or {}).get("source_draft_id")
    total_views = total_clicks = total_leads = 0
    for aid, res in accounts.items():
        if res.get("status") not in ("sent", "handed_off"):
            continue
        stats = provider(row, aid, res, checkpoint)
        entry = dict(results.get(aid) or {"platform": res.get("platform"), "label": res.get("label")})
        if stats is None:
            skipped.append(f"{platform_label(res.get('platform', ''))}: no stats source yet (Postiz analytics not connected).")
            entry[checkpoint] = {"views": None, "origin": "none", "note": "No stats source yet"}
            results[aid] = entry
            continue
        measured += 1
        entry[checkpoint] = {"views": int(stats.get("views") or 0), "clicks": int(stats.get("clicks") or 0), "leads": int(stats.get("leads") or 0), "origin": stats.get("origin", "sample"), "at": iso(utcnow())}
        results[aid] = entry
        total_views += int(stats.get("views") or 0)
        total_clicks += int(stats.get("clicks") or 0)
        total_leads += int(stats.get("leads") or 0)
        if checkpoint == "48h":
            if stats.get("origin") == "sample":
                median, basis = float(stats.get("channel_median") or PRACTICE_BASELINE), "practice baseline"
            elif stats.get("channel_median"):
                median, basis = float(stats["channel_median"]), "provided"
            else:
                median, basis = channel_median(db, cid, res.get("platform", ""), exclude_id=row.id)
            entry["channel_median"] = {"value": median, "basis": basis}
            if median > 0 and entry[checkpoint]["views"] > VIRAL_MULTIPLIER * median:
                ratio = round(entry[checkpoint]["views"] / median, 1)
                viral_key = f"{aid}:{checkpoint}"
                viral_inbox_id: int | None = None
                if viral_key not in seen_viral:
                    seen_viral.add(viral_key)
                    review_item = InboxItemRecord(
                        client_id=cid,
                        pillar=PILLAR,
                        workflow=VIRAL_REVIEW_WORKFLOW,
                        task_key=TASK_KEY,
                        platform=str(res.get("platform", ""))[:32],
                        channel_label=str(res.get("label") or platform_label(res.get("platform", "")))[:160],
                        source_url=str(res.get("live_url") or ""),
                        title=f"Viral post review: {row.title[:120]}",
                        context_preview=(
                            f"{platform_label(res.get('platform', ''))} post reached {entry[checkpoint]['views']} views at 48 h "
                            f"({ratio}x the channel median). Reply to comments, plan a follow-up, and consider boosting."
                        )[:2000],
                        draft_text="Plan a follow-up post and reply to top comments while momentum is high.",
                        origin=stats.get("origin", "sample"),
                        ai_mode="none",
                        send_mode="not_sent",
                        decision="pending",
                        automation_level="L2",
                        source_ref=f"content_schedule:{row.id}:viral:{aid}",
                    )
                    db.add(review_item)
                    db.flush()
                    viral_inbox_id = review_item.id
                    p["viral_review_pending"] = True
                _alert(db, cid, row, p, "content_viral",
                       f"{platform_label(res.get('platform', ''))} post '{row.title[:80]}' has {entry[checkpoint]['views']} views at 48 h, {ratio}x the channel median ({basis}). Reply to comments, plan a follow-up, consider boosting.",
                       severity="info", extra={"account_id": aid, "ratio": ratio, "inbox_id": viral_inbox_id})
            record_hook_result(db, cid, int(src) if src else None, entry[checkpoint]["views"], median)
            _learn_topic(db, cid, src, entry[checkpoint]["views"], median)
            for cm in stats.get("comments") or []:
                cm_id = f"{aid}:{cm.get('id')}"
                if cm_id in seen_comments:
                    continue
                seen_comments.add(cm_id)
                if is_negative(str(cm.get("text", ""))):
                    reply = suggested_reply(str(cm.get("text", "")))
                    item = InboxItemRecord(
                        client_id=cid, pillar=PILLAR, workflow=COMMENT_WORKFLOW, task_key=TASK_KEY, platform=str(res.get("platform", ""))[:32],
                        channel_label=f"Comment by {cm.get('author', 'someone')}"[:160], source_url=str(res.get("live_url") or ""),
                        title=f"Negative comment on: {row.title[:120]}", context_preview=str(cm.get("text", ""))[:2000], draft_text=reply,
                        origin=stats.get("origin", "sample"), ai_mode="practice", send_mode="not_sent", decision="pending", automation_level="L2",
                        source_ref=f"content_schedule:{row.id}:comment:{cm.get('id')}",
                    )
                    db.add(item)
                    db.flush()
                    _alert(db, cid, row, p, "content_negative", f"Negative comment on '{row.title[:80]}' ({platform_label(res.get('platform', ''))}): \"{str(cm.get('text', ''))[:160]}\". A suggested reply is in the Inbox.",
                           extra={"account_id": aid, "inbox_id": item.id, "comment": str(cm.get("text", ""))[:300], "suggested_reply": reply})
                    neg_count = db.query(AlertRecord).filter_by(client_id=cid, kind="content_negative").count()
                    if neg_count >= NEGATIVE_COMMENT_PAUSE_THRESHOLD:
                        pause_reason = f"Content paused: {neg_count} negative comment alerts reached the threshold ({NEGATIVE_COMMENT_PAUSE_THRESHOLD}). Review replies in Inbox."
                        if pause_content_posting(db, cid, pause_reason, set_by="pause_rule"):
                            _alert(db, cid, row, p, "content_negative_pause", pause_reason, extra={"negative_alerts": neg_count})
    if measured:
        if checkpoint == "48h":
            row.views_48h, row.clicks_48h = total_views, total_clicks
        else:
            row.leads_7d = total_leads
        send = _first_send(db, cid, row)
        db.add(OutcomeRecord(client_id=cid, send_id=send.id if send else None, views=total_views, clicks=total_clicks, metadata_json={"checkpoint": checkpoint, "schedule_id": row.id, "leads": total_leads}))
    p["results"] = results
    p["comments_seen"] = sorted(seen_comments)
    p["viral_reviews_created"] = sorted(seen_viral)
    p["checkpoints_done"] = sorted(set(p.get("checkpoints_done") or []) | {checkpoint})
    row.postiz_payload_json = p
    db.flush()
    return {"schedule_id": row.id, "checkpoint": checkpoint, "measured": measured, "skipped": skipped}


def _learn_topic(db: Session, cid: str, src: Any, views: int, median: float) -> None:
    d = db.get(DraftRecord, int(src)) if src else None
    if d is None or d.client_id != cid:
        return
    tid = (d.checks_passed_json or {}).get("topic_id")
    t = db.get(ContentTrend, tid) if tid else None
    if t is None or t.entity_id != cid:
        return
    note_on_topic(t, "performance", {"views": views, "median": median})
    if median > 0:
        nudge = max(-1.0, min(1.0, views / median - 1.0)) * 0.5
        md = dict(t.metadata_json or {})
        md["learned_bonus"] = round(max(-1.5, min(1.5, float(md.get("learned_bonus", 0.0)) + nudge)), 2)
        t.metadata_json = md
        t.outlier_score = round(max(0.0, min(10.0, float(t.outlier_score or 0) + nudge)), 2)


def run_results_reader(db: Session, client_id: str, *, now=None, provider: StatsProvider | None = None, trigger: str = "button", force: bool = False) -> dict[str, Any]:
    cid = require_client_id(client_id)
    cur = as_utc(now) or utcnow()
    run = start_run(db, cid, RESULTS_RUN, trigger)
    prov = provider or default_stats(db, cid)
    checked: list[dict[str, Any]] = []
    warnings: list[str] = []
    for row in db.scalars(scoped_select(ContentScheduleItem, cid, ContentScheduleItem.status.in_(("sent", "handed_off", "partly_failed")))).all():
        names = due_checkpoints(row, cur)
        if force and not names:
            done = set((row.postiz_payload_json or {}).get("checkpoints_done") or [])
            names = [n for n, _ in CHECKPOINTS if n not in done][:1]
        for name in names:
            res = read_one(db, cid, row, name, prov)
            checked.append(res)
            warnings += res["skipped"]
    summary = f"Results Reader checked {len(checked)} post checkpoint(s)."
    finish_run(run, counts={"found": len(checked), "qualified": sum(1 for c in checked if c["measured"])}, warnings=warnings, summary=summary)
    return {"summary": summary, "checked": checked, "warnings": warnings}


def results_overview(db: Session, client_id: str) -> dict[str, Any]:
    from core.workflow.accuracy import list_alerts

    cid = require_client_id(client_id)
    alerts = [a for a in list_alerts(db, cid, limit=60) if str(a.get("kind", "")).startswith("content_")]
    rows = db.scalars(scoped_select(ContentScheduleItem, cid)).all()
    measured = [r for r in rows if (r.postiz_payload_json or {}).get("checkpoints_done")]
    return {
        "measured": len(measured),
        "views_48h_total": sum(r.views_48h for r in measured),
        "clicks_48h_total": sum(r.clicks_48h for r in measured),
        "leads_7d_total": sum(r.leads_7d for r in measured),
        "alerts": alerts,
    }
