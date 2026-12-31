"""Weekly digest (new; separate from pillars/communities/digest.py): best posted answers -> Substack draft text.

Publishing is manual: we save a ``substack_digests`` row with status ``draft`` and return the text.
Top buyer questions are also pushed to Content as topics (existing ``content_questions`` table),
deduplicated by the linked opportunity.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session

from core.db.models import (
    ContentQuestion,
    FindRecord,
    InboxItemRecord,
    OpportunityRecord,
    OutcomeRecord,
    SubstackDigest,
)
from core.models.scope import require_client_id, scoped_select
from pillars.communities.communities.common import PILLAR, as_utc, clean_copy, utcnow
from pillars.communities.communities.tracker import sends_for_client
from pillars.communities.communities.urls import platform_label


def _week_label(now: datetime) -> str:
    y, w, _ = now.isocalendar()
    return f"{y}-W{w:02d}"


def best_posted_answers(db: Session, client_id: str, *, now: datetime | None = None, days: int = 7, limit: int = 5) -> list[dict[str, Any]]:
    cid = require_client_id(client_id)
    cur = as_utc(now) or utcnow()
    since = cur - timedelta(days=days)
    replied_opps = {
        o.opportunity_id for o in db.scalars(scoped_select(OutcomeRecord, cid, OutcomeRecord.replied.is_(True))).all() if o.opportunity_id
    }
    rows: list[dict[str, Any]] = []
    for send in sends_for_client(db, cid):
        sent_at = as_utc(send.sent_at)
        if sent_at is None or sent_at < since or send.opportunity_id is None:
            continue
        opp = db.get(OpportunityRecord, send.opportunity_id)
        find = db.get(FindRecord, opp.find_id) if opp else None
        item = db.get(InboxItemRecord, send.inbox_item_id) if send.inbox_item_id else None
        if opp is None or find is None or item is None:
            continue
        text = (item.edited_text or "").strip() or item.draft_text
        rows.append({
            "opportunity_id": opp.id,
            "question": find.title,
            "platform": find.platform,
            "platform_label": platform_label(find.platform),
            "community": (find.raw_json or {}).get("community", ""),
            "thread_url": find.url,
            "comment_url": send.live_url,
            "answer": text,
            "score": opp.score,
            "got_replies": opp.id in replied_opps or opp.status in ("replied", "won"),
            "origin": find.origin,
        })
    rows.sort(key=lambda r: (r["got_replies"], r["score"]), reverse=True)
    return rows[:limit]


def build_weekly_digest(db: Session, client_id: str, *, now: datetime | None = None, days: int = 7, limit: int = 5, save: bool = True) -> dict[str, Any]:
    cid = require_client_id(client_id)
    cur = as_utc(now) or utcnow()
    answers = best_posted_answers(db, cid, now=cur, days=days, limit=limit)
    week = _week_label(cur)
    if not answers:
        return {"week_label": week, "title": "", "markdown": "", "items": [], "digest_id": None, "publish_mode": "manual", "message": "No replies were posted this week, so there is nothing to compile yet."}
    from core.knowledge_base import KnowledgeBase

    try:
        name = KnowledgeBase().get_entity(cid).name
    except Exception:  # noqa: BLE001
        name = ""
    title = f"What buyers asked this week ({week})"
    intro = (
        f"Each week we answer real questions from founders and teams in online communities. "
        f"Here are the {len(answers)} most useful ones from this week, with the answers we posted."
    )
    parts = [f"# {title}", "", intro, ""]
    for i, a in enumerate(answers, 1):
        where = f"{a['platform_label']}" + (f", {a['community']}" if a["community"] else "")
        parts += [f"## {i}. {a['question']}", "", f"*Asked on {where}.*", "", a["answer"].strip(), ""]
        if a["thread_url"]:
            parts += [f"[Read the original thread]({a['thread_url']})", ""]
    parts += ["***", "", "Have a question like these? Reply to this email and we will answer it in a future issue."]
    if name:
        parts += ["", f"From the team at {name}."]
    markdown = clean_copy("\n".join(parts))
    digest_id = None
    if save:
        row = SubstackDigest(entity_id=cid, week_label=week, title=title, source_approval_ids_json=[], markdown_draft=markdown, status="draft")
        db.add(row)
        db.flush()
        digest_id = row.id
    return {"week_label": week, "title": title, "markdown": markdown, "items": answers, "digest_id": digest_id, "publish_mode": "manual", "message": "Draft saved. Copy it into Substack and publish by hand."}


def push_top_questions(db: Session, client_id: str, *, now: datetime | None = None, days: int = 7, limit: int = 10, min_score: int = 7) -> dict[str, Any]:
    """Top qualified buyer questions -> content_questions (topics for Content). Deduped by opportunity."""
    cid = require_client_id(client_id)
    cur = as_utc(now) or utcnow()
    since = cur - timedelta(days=days)
    linked = {q.linked_opportunity_id for q in db.scalars(scoped_select(ContentQuestion, cid)).all() if q.linked_opportunity_id}
    opps = db.scalars(
        scoped_select(OpportunityRecord, cid, OpportunityRecord.pillar == PILLAR, OpportunityRecord.score >= min_score).order_by(OpportunityRecord.score.desc(), OpportunityRecord.id.desc())
    ).all()
    pushed: list[dict[str, Any]] = []
    for opp in opps:
        if len(pushed) >= limit:
            break
        created = as_utc(opp.created_at)
        if opp.id in linked or (created is not None and created < since):
            continue
        find = db.get(FindRecord, opp.find_id)
        if find is None:
            continue
        row = ContentQuestion(entity_id=cid, source_platform=find.platform[:32], question_text=find.title, demand_score=opp.score, linked_opportunity_id=opp.id)
        db.add(row)
        pushed.append({"opportunity_id": opp.id, "question": find.title, "platform_label": platform_label(find.platform), "score": opp.score})
    db.flush()
    return {"pushed": pushed, "count": len(pushed)}
