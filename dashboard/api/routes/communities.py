"""Communities / Q&A routes (Sprint 6). Prefix /api/communities. Every route is client-scoped.

Posting is never automated: the API prepares copy-ready replies and records the human's live URL.
"""

from __future__ import annotations

import html
from collections.abc import Callable
from typing import Any, TypeVar
from urllib.parse import parse_qs

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from core.db.connection import get_db
from core.db.models import (
    DraftRecord,
    EntityRecord,
    FindRecord,
    InboxItemRecord,
    OpportunityRecord,
)
from core.models.scope import scoped_select
from dashboard.api.auth import require_auth
from pillars.communities.communities import capture as cap
from pillars.communities.communities import digest as dig
from pillars.communities.communities import finder as fnd
from pillars.communities.communities import manual_round as mr
from pillars.communities.communities import metrics as met
from pillars.communities.communities import replies as rep
from pillars.communities.communities import telegram_flow as tg
from pillars.communities.communities import tracker as trk
from pillars.communities.communities import watchlists as wl
from pillars.communities.communities.common import PILLAR, TRACKER_INBOX_WORKFLOW, WORKFLOW, iso
from pillars.communities.communities.search import resolve_backend
from pillars.communities.communities.urls import platform_label

router = APIRouter(prefix="/api/communities", tags=["communities"])

T = TypeVar("T")


# ---------------------------------------------------------------- helpers


def client_scope(
    client_id: str | None = Query(default=None),
    entity_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> str:
    cid = (client_id or entity_id or "").strip()
    if not cid:
        raise HTTPException(status_code=400, detail="Pick a client first (client_id is required).")
    if db.get(EntityRecord, cid) is None:
        raise HTTPException(status_code=404, detail=f"Client '{cid}' not found.")
    return cid


def _run(db: Session, fn: Callable[[], T], *, commit: bool = True) -> T:
    try:
        out = fn()
        if commit:
            db.commit()
        return out
    except KeyError as exc:
        db.rollback()
        raise HTTPException(status_code=404, detail=str(exc).strip("'\"")) from exc
    except PermissionError as exc:
        db.rollback()
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _thread_dict(db: Session, find: FindRecord, opp: OpportunityRecord | None, item: InboxItemRecord | None) -> dict[str, Any]:
    raw = find.raw_json or {}
    score_meta = raw.get("score") or {}
    draft = db.get(DraftRecord, item.draft_id) if item and item.draft_id else None
    return {
        "find_id": find.id,
        "opportunity_id": opp.id if opp else None,
        "inbox_id": item.id if item else None,
        "title": find.title,
        "snippet": (find.body or "")[:600],
        "url": find.url,
        "platform": find.platform,
        "platform_label": platform_label(find.platform),
        "community": raw.get("community", ""),
        "watchlist": raw.get("watchlist", ""),
        "keyword": raw.get("keyword", ""),
        "age_hours": raw.get("age_hours"),
        "published_at": raw.get("published_at"),
        "found_at": iso(find.created_at),
        "score": opp.score if opp else None,
        "status": opp.status if opp else "found",
        "reasons": list(opp.reasons_json or []) if opp else [],
        "matched_service": opp.matched_service if opp else "",
        "region": opp.region if opp else "",
        "tier": opp.tier if opp else None,
        "tier_signals": list(opp.tier_signals_json or []) if opp else [],
        "confidence": score_meta.get("confidence"),
        "trap": score_meta.get("trap", ""),
        "origin": find.origin,
        "ai_mode": (item.ai_mode if item else score_meta.get("ai_mode", "none")) or "none",
        "send_mode": item.send_mode if item else "not_sent",
        "captured_by": raw.get("captured_by", ""),
        "has_draft": draft is not None,
    }


def _reply_dict(db: Session, item: InboxItemRecord) -> dict[str, Any]:
    opp = db.get(OpportunityRecord, item.opportunity_id) if item.opportunity_id else None
    find = db.get(FindRecord, opp.find_id) if opp else None
    draft = db.get(DraftRecord, item.draft_id) if item.draft_id else None
    checks = (draft.checks_passed_json if draft else {}) or {}
    text = (item.edited_text or "").strip() or item.draft_text
    res = item.publish_result_json or {}
    return {
        "inbox_id": item.id,
        "opportunity_id": opp.id if opp else None,
        "title": find.title if find else item.title,
        "thread_url": find.url if find else "",
        "snippet": (find.body or "")[:600] if find else item.context_preview,
        "platform": item.platform,
        "platform_label": platform_label(item.platform),
        "community": ((find.raw_json or {}).get("community", "") if find else ""),
        "score": opp.score if opp else item.intent_score,
        "status": opp.status if opp else item.decision,
        "decision": item.decision,
        "reply_text": text,
        "edited": bool((item.edited_text or "").strip()),
        "versions": len(draft.versions_json or []) if draft else 1,
        "violations": list(item.violations_json or []),
        "validator_warnings": list(checks.get("validator_warnings", [])),
        "ai_warnings": list(checks.get("warnings", [])),
        "confidence": item.confidence,
        "automation_level": item.automation_level,
        "assignee": item.assignee,
        "origin": item.origin,
        "ai_mode": item.ai_mode,
        "send_mode": item.send_mode,
        "copied_at": res.get("copied_at"),
        "live_url": res.get("live_url", ""),
        "posted_by": res.get("posted_by", ""),
        "posted_at": res.get("posted_at"),
        "created_at": iso(item.created_at),
    }


# ---------------------------------------------------------------- overview + settings


@router.get("/overview")
def overview(cid: str = Depends(client_scope), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    from core.workflow.accuracy import get_level, is_sending_stopped, is_workflow_paused

    backend = resolve_backend(db, cid)
    level, threshold = get_level(db, cid, "community_scanning")
    db.commit()  # resolve_backend may sync connection rows
    return {
        "client_id": cid,
        "board": met.board_counts(db, cid),
        "budget": fnd.budget_status(db, cid),
        "settings": wl.get_settings(db, cid),
        "search_mode": backend.mode,
        "search_detail": backend.detail,
        "watchlists": len(wl.list_watchlists(db, cid)),
        "targets": len(wl.list_targets(db, cid)),
        "controls": {
            "stop_all_sending": is_sending_stopped(db),
            "paused": is_workflow_paused(db, cid, WORKFLOW),
            "level": level,
            "threshold": threshold,
            "posting": "manual",
        },
        "last_run": (fnd.latest_runs(db, cid, 1) or [None])[0],
    }


class SettingsIn(BaseModel):
    daily_query_budget: int | None = None
    freshness_days: int | None = None
    max_results_per_query: int | None = None
    max_drafts_per_run: int | None = None


@router.get("/settings")
def get_settings_route(cid: str = Depends(client_scope), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    return wl.get_settings(db, cid)


@router.put("/settings")
def put_settings(payload: SettingsIn, cid: str = Depends(client_scope), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    return _run(db, lambda: wl.update_settings(db, cid, payload.model_dump()))


# ---------------------------------------------------------------- watchlists + targets


class WatchlistIn(BaseModel):
    name: str = ""
    service: str = ""
    keywords: list[str] | str = Field(default_factory=list)
    negative_keywords: list[str] | str = Field(default_factory=list)
    phrase_variants: bool = True
    freshness_days: int | None = None
    platforms: list[str] = Field(default_factory=list)
    active: bool = True


class WatchlistPatch(BaseModel):
    name: str | None = None
    service: str | None = None
    keywords: list[str] | str | None = None
    negative_keywords: list[str] | str | None = None
    phrase_variants: bool | None = None
    freshness_days: int | None = None
    platforms: list[str] | None = None
    active: bool | None = None


class TargetIn(BaseModel):
    platform: str
    name: str
    url: str = ""
    manual: bool = False
    cadence: str = "daily"
    services: list[str] = Field(default_factory=list)
    notes: str = ""
    active: bool = True


class TargetPatch(BaseModel):
    platform: str | None = None
    name: str | None = None
    url: str | None = None
    manual: bool | None = None
    cadence: str | None = None
    services: list[str] | None = None
    notes: str | None = None
    active: bool | None = None


@router.get("/watchlists")
def get_watchlists(cid: str = Depends(client_scope), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    return {
        "watchlists": [wl.watchlist_to_dict(w) for w in wl.list_watchlists(db, cid)],
        "targets": [wl.target_to_dict(t) for t in wl.list_targets(db, cid)],
        "target_types": [{"id": k, "label": v["label"], "searchable": v["search"]} for k, v in wl.TARGET_PLATFORMS.items()],
        "settings": wl.get_settings(db, cid),
    }


@router.get("/watchlists/queries")
def preview_queries(cid: str = Depends(client_scope), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    qs = wl.build_client_queries(db, cid)
    budget = fnd.budget_status(db, cid)
    return {"count": len(qs), "budget": budget, "queries": [q.as_dict() for q in qs[:200]], "within_budget_today": min(len(qs), budget["remaining"])}


@router.post("/watchlists")
def post_watchlist(payload: WatchlistIn, cid: str = Depends(client_scope), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    return _run(db, lambda: wl.watchlist_to_dict(wl.create_watchlist(db, cid, payload.model_dump())))


@router.post("/watchlists/starter")
def post_starter(cid: str = Depends(client_scope), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    rows = _run(db, lambda: wl.seed_starter_watchlists(db, cid))
    return {"created": [wl.watchlist_to_dict(r) for r in rows]}


@router.post("/watchlists/reset")
def post_reset_watchlists(cid: str = Depends(client_scope), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    """Pause every current watchlist and start fresh ones from the Business Profile's buyer phrases."""
    return _run(db, lambda: wl.reset_watchlists(db, cid))


@router.put("/watchlists/{watchlist_id}")
def put_watchlist(watchlist_id: int, payload: WatchlistPatch, cid: str = Depends(client_scope), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    data = {k: v for k, v in payload.model_dump().items() if v is not None}
    return _run(db, lambda: wl.watchlist_to_dict(wl.update_watchlist(db, cid, watchlist_id, data)))


@router.delete("/watchlists/{watchlist_id}")
def del_watchlist(watchlist_id: int, cid: str = Depends(client_scope), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    _run(db, lambda: wl.delete_watchlist(db, cid, watchlist_id))
    return {"deleted": watchlist_id}


@router.post("/targets")
def post_target(payload: TargetIn, cid: str = Depends(client_scope), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    return _run(db, lambda: wl.target_to_dict(wl.create_target(db, cid, payload.model_dump())))


@router.put("/targets/{target_id}")
def put_target(target_id: int, payload: TargetPatch, cid: str = Depends(client_scope), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    data = {k: v for k, v in payload.model_dump().items() if v is not None}
    return _run(db, lambda: wl.target_to_dict(wl.update_target(db, cid, target_id, data)))


@router.delete("/targets/{target_id}")
def del_target(target_id: int, cid: str = Depends(client_scope), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    _run(db, lambda: wl.delete_target(db, cid, target_id))
    return {"deleted": target_id}


# ---------------------------------------------------------------- finder + threads


class FinderIn(BaseModel):
    max_queries: int | None = Field(default=None, ge=0, le=500)


@router.post("/finder/run")
def finder_run(payload: FinderIn | None = None, cid: str = Depends(client_scope), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    return _run(db, lambda: fnd.run_finder(db, cid, trigger="button", max_queries=(payload.max_queries if payload else None)))


@router.get("/finder/runs")
def finder_runs(cid: str = Depends(client_scope), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    return {"runs": fnd.latest_runs(db, cid, 15), "budget": fnd.budget_status(db, cid)}


@router.get("/threads")
def list_threads(
    cid: str = Depends(client_scope),
    min_score: int | None = Query(default=None, ge=1, le=10),
    platform: str | None = Query(default=None),
    status: str | None = Query(default=None, description="qualified | skipped | in_inbox | sent | ... | open | all"),
    origin: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict[str, Any]:
    stmt = scoped_select(FindRecord, cid, FindRecord.pillar == PILLAR).order_by(FindRecord.id.desc()).limit(2000)
    finds = list(db.scalars(stmt).all())
    opps = {o.find_id: o for o in db.scalars(scoped_select(OpportunityRecord, cid, OpportunityRecord.pillar == PILLAR)).all()}
    items = {
        i.opportunity_id: i
        for i in db.scalars(scoped_select(InboxItemRecord, cid, InboxItemRecord.pillar == PILLAR, InboxItemRecord.opportunity_id.is_not(None))).all()
    }
    out: list[dict[str, Any]] = []
    counts: dict[str, int] = {}
    for f in finds:
        opp = opps.get(f.id)
        st = opp.status if opp else "found"
        counts[st] = counts.get(st, 0) + 1
        if platform and platform != "all" and f.platform != platform:
            continue
        if origin and origin != "all" and f.origin != origin:
            continue
        if min_score is not None and (opp is None or opp.score < min_score):
            continue
        if status and status != "all":
            if status == "open" and st not in ("qualified", "drafted", "in_inbox", "approved"):
                continue
            if status != "open" and st != status:
                continue
        out.append(_thread_dict(db, f, opp, items.get(opp.id) if opp else None))
        if len(out) >= limit:
            break
    return {"threads": out, "counts": counts, "total": len(finds)}


class DraftIn(BaseModel):
    note: str = ""
    force: bool = False


@router.post("/threads/{opportunity_id}/draft")
def draft_thread(opportunity_id: int, payload: DraftIn | None = None, cid: str = Depends(client_scope), db: Session = Depends(get_db), user: str = Depends(require_auth)) -> dict[str, Any]:
    p = payload or DraftIn()
    item = _run(db, lambda: rep.draft_for_opportunity(db, cid, opportunity_id, note=p.note, force=p.force, assignee=user))
    return _reply_dict(db, item)


# ---------------------------------------------------------------- replies


@router.get("/replies")
def list_replies(
    cid: str = Depends(client_scope),
    state: str = Query(default="open", description="open | posted | skipped | all"),
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict[str, Any]:
    rows = db.scalars(
        scoped_select(InboxItemRecord, cid, InboxItemRecord.pillar == PILLAR, InboxItemRecord.workflow == WORKFLOW, InboxItemRecord.opportunity_id.is_not(None)).order_by(InboxItemRecord.priority, InboxItemRecord.id.desc())
    ).all()
    out = []
    for r in rows:
        d = _reply_dict(db, r)
        st = d["status"]
        if state == "open" and st not in ("drafted", "in_inbox", "approved", "handed_off"):
            continue
        if state == "posted" and st not in ("sent", "replied", "won", "lost"):
            continue
        if state == "skipped" and st != "rejected":
            continue
        out.append(d)
    return {"replies": out}


class EditIn(BaseModel):
    text: str = Field(min_length=1)


@router.put("/replies/{inbox_id}")
def edit_reply(inbox_id: int, payload: EditIn, cid: str = Depends(client_scope), db: Session = Depends(get_db), user: str = Depends(require_auth)) -> dict[str, Any]:
    item = _run(db, lambda: rep.save_edit(db, cid, inbox_id, payload.text, editor=user))
    return _reply_dict(db, item)


@router.get("/replies/{inbox_id}/copy")
def copy_reply(inbox_id: int, cid: str = Depends(client_scope), db: Session = Depends(get_db), user: str = Depends(require_auth)) -> dict[str, Any]:
    return _run(db, lambda: rep.copy_payload(db, cid, inbox_id, copied_by=user))


@router.post("/replies/{inbox_id}/approve")
def approve_route(inbox_id: int, cid: str = Depends(client_scope), db: Session = Depends(get_db), user: str = Depends(require_auth)) -> dict[str, Any]:
    item = _run(db, lambda: rep.approve_reply(db, cid, inbox_id, by=user))
    return _reply_dict(db, item)


class SkipIn(BaseModel):
    reason: str = "Not worth answering"


@router.post("/replies/{inbox_id}/skip")
def skip_route(inbox_id: int, payload: SkipIn | None = None, cid: str = Depends(client_scope), db: Session = Depends(get_db), user: str = Depends(require_auth)) -> dict[str, Any]:
    item = _run(db, lambda: rep.skip_reply(db, cid, inbox_id, reason=(payload.reason if payload else "Skipped"), by=user))
    return _reply_dict(db, item)


class PostedIn(BaseModel):
    live_url: str = Field(min_length=8, max_length=1000)
    final_text: str = ""


@router.post("/replies/{inbox_id}/posted")
def posted_route(inbox_id: int, payload: PostedIn, cid: str = Depends(client_scope), db: Session = Depends(get_db), user: str = Depends(require_auth)) -> dict[str, Any]:
    return _run(db, lambda: rep.mark_posted(db, cid, inbox_id, payload.live_url, posted_by=user, final_text=payload.final_text))


# ---------------------------------------------------------------- tracker


class TrackerIn(BaseModel):
    force: bool = False


@router.post("/tracker/run")
def tracker_run(payload: TrackerIn | None = None, cid: str = Depends(client_scope), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    return _run(db, lambda: trk.run_tracker(db, cid, force=bool(payload and payload.force), trigger="button"))


@router.get("/tracker")
def tracker_list(cid: str = Depends(client_scope), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    reply_items = db.scalars(
        scoped_select(InboxItemRecord, cid, InboxItemRecord.workflow == TRACKER_INBOX_WORKFLOW).order_by(InboxItemRecord.id.desc()).limit(100)
    ).all()
    return {
        "tracked": trk.list_tracked(db, cid),
        "reply_inbox": [
            {"inbox_id": i.id, "title": i.title, "preview": i.context_preview, "url": i.source_url, "decision": i.decision, "opportunity_id": (i.publish_result_json or {}).get("opportunity_id"), "created_at": iso(i.created_at), "origin": i.origin}
            for i in reply_items
        ],
    }


class DealIn(BaseModel):
    contact_name: str = ""
    company_name: str = ""
    notes: str = ""
    deal_value: float = Field(default=0.0, ge=0)


@router.post("/tracker/{tracker_id}/deal")
def tracker_deal(tracker_id: int, payload: DealIn | None = None, cid: str = Depends(client_scope), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    p = payload or DealIn()
    return _run(db, lambda: trk.convert_to_deal(db, cid, tracker_id=tracker_id, contact_name=p.contact_name, company_name=p.company_name, notes=p.notes, deal_value=p.deal_value))


# ---------------------------------------------------------------- capture + bookmarklet


class CaptureIn(BaseModel):
    url: str = ""
    text: str = Field(default="", max_length=20000)
    title: str = ""
    platform: str = ""
    community: str = ""
    target_id: int | None = None


@router.post("/capture")
def capture_route(payload: CaptureIn, cid: str = Depends(client_scope), db: Session = Depends(get_db), user: str = Depends(require_auth)) -> dict[str, Any]:
    return _run(db, lambda: cap.capture_thread(db, cid, url=payload.url, text=payload.text, title=payload.title, platform=payload.platform, community=payload.community, target_id=payload.target_id, captured_by=user, via="dashboard"))


@router.get("/capture/bookmarklet")
def bookmarklet(request: Request, base_url: str = Query(default=""), cid: str = Depends(client_scope), db: Session = Depends(get_db), user: str = Depends(require_auth)) -> dict[str, Any]:
    token = cap.make_capture_token(db, cid, user)
    db.commit()
    base = base_url.strip() or str(request.base_url)
    return {"token_owner": user, "client_id": cid, "bookmarklet": cap.bookmarklet_js(base, token), "post_url": base.rstrip("/") + "/api/communities/capture/bookmarklet"}


@router.post("/capture/bookmarklet/rotate")
def rotate_bookmarklet(cid: str = Depends(client_scope), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    version = _run(db, lambda: wl.rotate_capture_token(db, cid))
    return {"capture_token_version": version, "message": "Old bookmarklets for this client stop working. Install the new one."}


def _capture_page(title: str, lines: list[str], ok: bool) -> HTMLResponse:
    body = "".join(f"<p>{html.escape(x)}</p>" for x in lines)
    color = "#8ea9f8" if ok else "#e17066"
    page = (
        "<!doctype html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"<title>{html.escape(title)}</title></head>"
        "<body style=\"font-family:'Plus Jakarta Sans',system-ui,sans-serif;background:#f3f5fa;color:#111827;display:flex;justify-content:center;padding:40px 16px\">"
        f"<div style='max-width:480px;background:#fff;border-radius:28px;padding:28px;box-shadow:0 10px 30px rgba(15,23,42,.08);border-top:6px solid {color}'>"
        f"<h1 style='font-size:20px;margin:0 0 12px'>{html.escape(title)}</h1>{body}"
        "<p style='color:#64748b;font-size:13px'>You can close this tab. Nothing was posted anywhere.</p></div></body></html>"
    )
    return HTMLResponse(page, status_code=200 if ok else 400)


@router.post("/capture/bookmarklet", response_class=HTMLResponse)
async def bookmarklet_capture(request: Request, db: Session = Depends(get_db)) -> HTMLResponse:
    """Form POST from the bookmarklet (new tab). Authenticated by the signed capture token, not a cookie."""
    raw = (await request.body()).decode("utf-8", errors="replace")[:40000]
    form = {k: v[0] for k, v in parse_qs(raw, keep_blank_values=True).items()}
    try:
        cid, user = cap.verify_capture_token(db, form.get("token", ""))
    except PermissionError as exc:
        return _capture_page("Capture failed", [str(exc)], ok=False)
    try:
        res = cap.capture_thread(db, cid, url=form.get("url", ""), text=form.get("text", ""), title=form.get("title", ""), captured_by=user, via="bookmarklet")
        db.commit()
    except (ValueError, KeyError) as exc:
        db.rollback()
        return _capture_page("Capture failed", [str(exc)], ok=False)
    lines = [res.get("message", "Captured."), "A reply draft is waiting in Communities > Replies." if res.get("inbox_id") else "Open Communities to draft a reply."]
    if not form.get("text"):
        lines.append("Tip: select the post text before clicking the bookmarklet so the draft can use it.")
    return _capture_page("Thread captured", lines, ok=True)


# ---------------------------------------------------------------- manual round


class CheckedIn(BaseModel):
    note: str = ""


@router.get("/manual-round")
def manual_round_route(cid: str = Depends(client_scope), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    return mr.manual_round(db, cid)


@router.post("/manual-round/{target_id}/checked")
def mark_checked_route(target_id: int, payload: CheckedIn | None = None, cid: str = Depends(client_scope), db: Session = Depends(get_db), user: str = Depends(require_auth)) -> dict[str, Any]:
    return _run(db, lambda: mr.mark_checked(db, cid, target_id, by=user, note=(payload.note if payload else "")))


# ---------------------------------------------------------------- digest, metrics, telegram


class DigestIn(BaseModel):
    days: int = Field(default=7, ge=1, le=31)
    push_topics: bool = True


@router.post("/digest")
def digest_route(payload: DigestIn | None = None, cid: str = Depends(client_scope), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    p = payload or DigestIn()

    def go() -> dict[str, Any]:
        out = dig.build_weekly_digest(db, cid, days=p.days)
        out["topics"] = dig.push_top_questions(db, cid, days=p.days) if p.push_topics else {"pushed": [], "count": 0}
        return out

    return _run(db, go)


@router.get("/metrics")
def metrics_route(days: int = Query(default=7, ge=1, le=90), cid: str = Depends(client_scope), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    return met.communities_metrics(db, cid, days=days)


@router.get("/telegram/preview/{inbox_id}")
def telegram_preview(
    inbox_id: int,
    stage: str = Query(default="approval", description="approval | approved"),
    cid: str = Depends(client_scope),
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict[str, Any]:
    if stage == "approved":
        out = _run(db, lambda: tg.approved_message(db, cid, inbox_id), commit=False)
    else:
        out = _run(db, lambda: tg.approval_message(db, cid, inbox_id), commit=False)
    db.rollback()  # preview only: nothing is recorded (copy timestamps etc.)
    return {**out, "sent": False, "note": "Preview only. The bot sends this when Telegram approvals are wired."}
