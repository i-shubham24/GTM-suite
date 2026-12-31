"""Reply tracker: re-check posted replies at 24 h and 72 h, raise Inbox items for new replies, convert to deals.

How a check works, by platform (honest about what can be seen):

* practice threads (origin ``sample``): recorded snapshots in ``fixtures/tracker_snapshots.json``.
* Hacker News: the public Algolia items API returns our comment's direct replies (exact).
* Reddit: the public ``<comment permalink>.json`` view lists replies under our comment. Reddit is
  closing public access (March 2027); a 403/429 becomes "check by hand", never a guess.
* Stack Exchange: public API comments on our answer when the link is an answer link.
* LinkedIn, Quora, Facebook, Discord, Indie Hackers, Substack, other sites: no allowed automated read,
  so the check is marked "check by hand" and shown in the Tracking tab.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy.orm import Session

from core.db.models import (
    CRMDeal,
    FindRecord,
    InboxItemRecord,
    OpportunityRecord,
    OutcomeRecord,
    RunRecord,
    SendRecord,
)
from core.models.scope import require_client_id, scoped_select, verify_client_record
from core.workflow.engine import validate_transition
from pillars.communities.communities.common import (
    PILLAR,
    TRACKER_INBOX_WORKFLOW,
    TRACKER_RUN,
    as_utc,
    iso,
    parse_iso,
    utcnow,
)
from pillars.communities.communities.urls import platform_label

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "tracker_snapshots.json"
CHECKPOINTS: tuple[tuple[str, int], ...] = (("24h", 24), ("72h", 72))
AUTOMATIC_PLATFORMS = frozenset({"hackernews", "reddit", "stackoverflow"})

HttpClient = httpx.Client  # tests monkeypatch


@dataclass
class Snapshot:
    reachable: bool
    method: str
    replies: list[dict[str, str]] = field(default_factory=list)
    comment_count: int | None = None
    check_by_hand: bool = False
    detail: str = ""


def _reply_id(r: dict[str, str]) -> str:
    return str(r.get("id") or f"{r.get('author', '')}:{(r.get('text') or '')[:60]}")


# ---------------------------------------------------------------- snapshot sources


def _practice_snapshot(dedupe_key: str, hours_since_post: float) -> Snapshot:
    if not FIXTURE.exists():
        return Snapshot(reachable=True, method="practice", detail="No recorded snapshots.")
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    rows = sorted(data.get(dedupe_key, []), key=lambda r: float(r.get("after_hours", 0)))
    current = None
    for row in rows:
        if float(row.get("after_hours", 0)) <= hours_since_post:
            current = row
    if current is None:
        return Snapshot(reachable=True, method="practice", replies=[], detail="No new activity recorded yet.")
    return Snapshot(reachable=True, method="practice", replies=list(current.get("replies", [])), comment_count=current.get("comment_count"), detail="Recorded practice snapshot.")


def _hn_snapshot(comment_url: str) -> Snapshot:
    m = re.search(r"[?&]id=(\d+)", comment_url)
    if not m:
        return Snapshot(reachable=False, method="hn_api", check_by_hand=True, detail="Comment link has no item id.")
    with HttpClient(timeout=10.0) as client:
        resp = client.get(f"https://hn.algolia.com/api/v1/items/{m.group(1)}")
        if resp.status_code >= 300:
            return Snapshot(reachable=False, method="hn_api", check_by_hand=True, detail=f"HN API returned {resp.status_code}.")
        data = resp.json()
    replies = [
        {"id": str(c.get("id")), "author": str(c.get("author") or ""), "text": re.sub(r"<[^>]+>", " ", str(c.get("text") or ""))[:500].strip(), "url": f"https://news.ycombinator.com/item?id={c.get('id')}"}
        for c in data.get("children", []) or []
        if c.get("text")
    ]
    return Snapshot(reachable=True, method="hn_api", replies=replies, comment_count=len(replies), detail="Direct replies to our comment.")


def _reddit_snapshot(comment_url: str) -> Snapshot:
    clean = comment_url.split("?")[0].rstrip("/")
    if not re.search(r"/comments/[a-z0-9]+/[^/]*/[a-z0-9]+$", clean, re.IGNORECASE):
        return Snapshot(reachable=False, method="reddit_json", check_by_hand=True, detail="Not a comment permalink, so replies to us cannot be told apart.")
    with HttpClient(timeout=10.0, headers={"User-Agent": "gtm-suite-reply-tracker/1.0"}) as client:
        resp = client.get(clean + ".json", params={"raw_json": 1})
        if resp.status_code >= 300:
            return Snapshot(reachable=False, method="reddit_json", check_by_hand=True, detail=f"Reddit returned {resp.status_code}; check by hand.")
        data = resp.json()
    replies: list[dict[str, str]] = []
    try:
        ours = data[1]["data"]["children"][0]["data"]
        kids = (ours.get("replies") or {}).get("data", {}).get("children", []) if isinstance(ours.get("replies"), dict) else []
        for k in kids:
            d = k.get("data", {})
            if k.get("kind") == "t1" and d.get("body"):
                replies.append({"id": str(d.get("id")), "author": f"u/{d.get('author', '')}", "text": str(d.get("body"))[:500], "url": f"https://reddit.com{d.get('permalink', '')}"})
    except (KeyError, IndexError, TypeError):
        return Snapshot(reachable=False, method="reddit_json", check_by_hand=True, detail="Unexpected Reddit response; check by hand.")
    return Snapshot(reachable=True, method="reddit_json", replies=replies, comment_count=len(replies), detail="Direct replies to our comment.")


def _stack_snapshot(comment_url: str) -> Snapshot:
    m = re.search(r"https?://([^/]+)/(?:a|answers)/(\d+)", comment_url)
    if not m:
        return Snapshot(reachable=False, method="stack_api", check_by_hand=True, detail="Use the answer's share link (/a/<id>) to track comments.")
    host, answer_id = m.group(1).lower(), m.group(2)
    site = host.replace(".com", "").replace(".stackexchange", "")
    with HttpClient(timeout=10.0) as client:
        resp = client.get(f"https://api.stackexchange.com/2.3/answers/{answer_id}/comments", params={"site": site, "filter": "withbody"})
        if resp.status_code >= 300:
            return Snapshot(reachable=False, method="stack_api", check_by_hand=True, detail=f"Stack Exchange API returned {resp.status_code}.")
        items = resp.json().get("items", [])
    replies = [{"id": str(i.get("comment_id")), "author": str((i.get("owner") or {}).get("display_name", "")), "text": re.sub(r"<[^>]+>", " ", str(i.get("body") or ""))[:500], "url": comment_url} for i in items]
    return Snapshot(reachable=True, method="stack_api", replies=replies, comment_count=len(replies), detail="Comments on our answer.")


def fetch_snapshot(find: FindRecord, comment_url: str, hours_since_post: float) -> Snapshot:
    if find.origin == "sample":
        return _practice_snapshot(find.external_id, hours_since_post)
    plat = find.platform
    try:
        if plat == "hackernews":
            return _hn_snapshot(comment_url)
        if plat == "reddit":
            return _reddit_snapshot(comment_url)
        if plat == "stackoverflow":
            return _stack_snapshot(comment_url)
    except Exception as exc:  # noqa: BLE001
        return Snapshot(reachable=False, method=plat, check_by_hand=True, detail=f"Could not read the thread ({str(exc)[:80]}); check by hand.")
    return Snapshot(reachable=False, method="none", check_by_hand=True, detail=f"{platform_label(plat)} cannot be read automatically; open your comment and check for replies by hand.")


# ---------------------------------------------------------------- tracker records


def tracker_rows(db: Session, client_id: str, *, limit: int = 500) -> list[OutcomeRecord]:
    rows = db.scalars(scoped_select(OutcomeRecord, client_id).order_by(OutcomeRecord.id.desc()).limit(limit * 3)).all()
    return [r for r in rows if (r.metadata_json or {}).get("kind") == "community_tracker"][:limit]


def _create_reply_inbox(db: Session, client_id: str, find: FindRecord, opp: OpportunityRecord, meta: dict[str, Any], new: list[dict[str, str]]) -> InboxItemRecord:
    who = ", ".join(sorted({r.get("author", "") for r in new if r.get("author")})) or "Someone"
    preview = "\n\n".join(f"{r.get('author', 'Someone')}: {r.get('text', '')}" for r in new)[:1500]
    item = InboxItemRecord(
        client_id=client_id,
        draft_id=None,
        opportunity_id=None,  # kept off the opportunity so the reply draft stays the thread's main Inbox item
        pillar=PILLAR,
        source_ref=f"{find.platform}:{find.external_id}:reply",
        platform=find.platform,
        channel_label=(find.raw_json or {}).get("community") or platform_label(find.platform),
        source_url=new[0].get("url") or meta.get("comment_url", ""),
        title=f"{who} replied to you on {platform_label(find.platform)}: {find.title}"[:510],
        context_preview=preview,
        draft_text="",
        intent_score=opp.score,
        safety_flags_json=["reply_to_us"],
        origin=find.origin,
        ai_mode="none",
        send_mode="not_sent",
        assignee=str(meta.get("posted_by") or "content_communities"),
        priority=2,
        decision="pending",
        workflow=TRACKER_INBOX_WORKFLOW,
        publish_result_json={"opportunity_id": opp.id, "comment_url": meta.get("comment_url", ""), "thread_url": find.url, "replies": new},
    )
    db.add(item)
    db.flush()
    return item


def run_tracker(db: Session, client_id: str, *, now: datetime | None = None, force: bool = False, trigger: str = "button") -> dict[str, Any]:
    """Run every due 24 h / 72 h check (or all pending checks with ``force``)."""
    cid = require_client_id(client_id)
    cur = as_utc(now) or utcnow()
    counts = {"checked": 0, "new_replies": 0, "inbox_items": 0, "check_by_hand": 0, "not_due": 0}
    warnings: list[str] = []
    for row in tracker_rows(db, cid):
        meta = dict(row.metadata_json or {})
        done = {c.get("label") for c in meta.get("checks", [])}
        posted_at = parse_iso(meta.get("posted_at")) or as_utc(row.recorded_at) or cur
        due_labels = [
            label for label, hrs in CHECKPOINTS
            if label not in done and (force or (parse_iso(meta.get("due", {}).get(label)) or posted_at) <= cur)
        ]
        if not due_labels:
            counts["not_due"] += 1
            continue
        opp = verify_client_record(db, OpportunityRecord, row.opportunity_id or -1, cid)
        find = db.get(FindRecord, opp.find_id) if opp else None
        if opp is None or find is None:
            continue
        hours = max(0.0, (cur - posted_at).total_seconds() / 3600)
        if force:
            hours = max(hours, float(dict(CHECKPOINTS)[due_labels[-1]]))
        snap = fetch_snapshot(find, str(meta.get("comment_url", "")), hours)
        counts["checked"] += 1
        known = {_reply_id(r) for r in meta.get("new_replies", [])}
        new = [r for r in snap.replies if _reply_id(r) not in known]
        for label in due_labels:
            meta.setdefault("checks", []).append({"label": label, "at": iso(cur), "method": snap.method, "reachable": snap.reachable, "check_by_hand": snap.check_by_hand, "new_replies": len(new), "detail": snap.detail})
        if snap.check_by_hand:
            counts["check_by_hand"] += 1
        if new:
            meta["new_replies"] = [*meta.get("new_replies", []), *new][-50:]
            item = _create_reply_inbox(db, cid, find, opp, meta, new)
            meta.setdefault("reply_inbox_ids", []).append(item.id)
            counts["new_replies"] += len(new)
            counts["inbox_items"] += 1
            row.replied = True
            if opp.status == "sent":
                validate_transition("sent", "replied")
                opp.status = "replied"
        row.metadata_json = meta
        db.flush()
    if counts["checked"] or trigger != "schedule":
        db.add(RunRecord(client_id=cid, workflow=TRACKER_RUN, trigger=trigger, counts_json=counts, warnings_json=warnings, status="completed", summary=f"Checked {counts['checked']} posted replies; {counts['new_replies']} new replies.", finished_at=utcnow()))
    db.flush()
    return {"counts": counts, "warnings": warnings}


def tracked_to_dict(db: Session, row: OutcomeRecord, now: datetime | None = None) -> dict[str, Any]:
    cur = as_utc(now) or utcnow()
    meta = row.metadata_json or {}
    opp = db.get(OpportunityRecord, row.opportunity_id) if row.opportunity_id else None
    find = db.get(FindRecord, opp.find_id) if opp else None
    done = {c.get("label") for c in meta.get("checks", [])}
    next_due = None
    for label, _hrs in CHECKPOINTS:
        if label not in done:
            next_due = {"label": label, "at": meta.get("due", {}).get(label)}
            break
    by_hand = any(c.get("check_by_hand") for c in meta.get("checks", [])) or (find is not None and find.origin != "sample" and find.platform not in AUTOMATIC_PLATFORMS)
    due_now = bool(next_due and (parse_iso(next_due["at"]) or cur) <= cur)
    return {
        "tracker_id": row.id,
        "opportunity_id": row.opportunity_id,
        "inbox_id": meta.get("inbox_id"),
        "title": find.title if find else "",
        "platform": find.platform if find else meta.get("platform", ""),
        "platform_label": platform_label(find.platform if find else meta.get("platform", "web")),
        "community": (find.raw_json or {}).get("community", "") if find else "",
        "thread_url": meta.get("thread_url", ""),
        "comment_url": meta.get("comment_url", ""),
        "posted_by": meta.get("posted_by", ""),
        "posted_at": meta.get("posted_at"),
        "status": opp.status if opp else "",
        "checks": meta.get("checks", []),
        "next_check": next_due,
        "check_due_now": due_now,
        "check_by_hand": by_hand,
        "new_replies": meta.get("new_replies", []),
        "replied": bool(row.replied),
        "deal_id": meta.get("deal_id"),
        "origin": find.origin if find else "",
    }


def list_tracked(db: Session, client_id: str, now: datetime | None = None) -> list[dict[str, Any]]:
    return [tracked_to_dict(db, r, now) for r in tracker_rows(db, require_client_id(client_id))]


def _tracker_for(db: Session, client_id: str, *, tracker_id: int | None = None, opportunity_id: int | None = None) -> OutcomeRecord:
    for r in tracker_rows(db, client_id):
        if (tracker_id is not None and r.id == tracker_id) or (opportunity_id is not None and r.opportunity_id == opportunity_id):
            return r
    raise KeyError("Posted reply not found for this client")


def convert_to_deal(
    db: Session,
    client_id: str,
    *,
    tracker_id: int | None = None,
    opportunity_id: int | None = None,
    contact_name: str = "",
    company_name: str = "",
    notes: str = "",
    deal_value: float = 0.0,
) -> dict[str, Any]:
    """Create a CRM deal from a community conversation (DM / call interest). One deal per thread."""
    from core.crm.service import create_deal

    cid = require_client_id(client_id)
    row = _tracker_for(db, cid, tracker_id=tracker_id, opportunity_id=opportunity_id)
    meta = dict(row.metadata_json or {})
    if meta.get("deal_id"):
        existing = db.get(CRMDeal, int(meta["deal_id"]))
        if existing is not None and existing.entity_id == cid:
            return {"deal_id": existing.id, "stage": existing.stage, "duplicate": True}
    opp = verify_client_record(db, OpportunityRecord, row.opportunity_id or -1, cid)
    if opp is None:
        raise KeyError("Thread not found for this client")
    find = db.get(FindRecord, opp.find_id)
    replies = meta.get("new_replies", [])
    who = contact_name.strip() or (replies[0].get("author", "") if replies else "") or "Community lead"
    body_notes = "\n".join(
        x for x in (
            "[communities] Converted from a community conversation.",
            f"Thread: {find.url if find else ''}",
            f"Our comment: {meta.get('comment_url', '')}",
            f"Their reply: {replies[0].get('text', '')[:300]}" if replies else "",
            notes.strip(),
        ) if x
    )
    # create_deal commits on its own; the tracker metadata below is flushed and committed by the caller.
    deal = create_deal(
        db,
        entity_id=cid,
        source_pillar="Pillar 3",
        source_detail=f"{platform_label(find.platform) if find else 'Community'}: {(find.title if find else '')[:80]}",
        region=opp.region or "US",
        revenue_model="One-Time" if opp.matched_service == "web_portfolio" else "MRR / AMC",
        deal_value=float(deal_value or 0.0),
        stage="Replied" if row.replied else "Lead",
        company_name=company_name.strip() or who,
        contact_name=who,
        notes=body_notes,
    )
    meta["deal_id"] = deal.id
    row.metadata_json = meta
    if find is not None:
        raw = dict(find.raw_json or {})
        raw["deal_id"] = deal.id
        find.raw_json = raw
    db.flush()
    return {"deal_id": deal.id, "stage": deal.stage, "duplicate": False}


def sends_for_client(db: Session, client_id: str) -> list[SendRecord]:
    return list(
        db.scalars(
            scoped_select(SendRecord, client_id, SendRecord.pillar == PILLAR, SendRecord.send_mode == "manual", SendRecord.live_url != "")
        ).all()
    )
