"""Written posts: LinkedIn posts, X threads and carousels (slide text list), with per-platform limits.

Carousels are a list of slide texts; a Canva connector can turn them into images later.
Stored as ``drafts`` rows (kind ``post``) on the topic's opportunity, fact-checked like scripts.
"""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy.orm import Session

from core.ai.runner import HelperRunner
from core.db.models import DraftRecord
from core.models.scope import require_client_id, scoped_select, verify_client_record
from pillars.content.studio.common import (
    CAROUSEL_MAX_SLIDES,
    CAROUSEL_SLIDE_LIMIT,
    PILLAR,
    PLATFORM_LIMITS,
    clean_copy,
    count_chars,
    iso,
    platform_label,
)
from pillars.content.studio.scripts import (
    _ensure_opportunity,
    fact_check,
    get_script,
    script_dict,
)
from pillars.content.studio.topics import get_topic

POST_KINDS: dict[str, str] = {"linkedin_post": "linkedin", "x_thread": "x", "carousel": "instagram", "facebook_post": "facebook"}


KIND_GUIDES: dict[str, str] = {
    "x_thread": "X thread of 3 to 5 blocks, each at most 270 characters. Block 1 is the hook. Last block is a soft CTA.",
    "linkedin_post": "1 LinkedIn operator post, 900-1400 characters, short scannable lines, one workflow takeaway, soft comment CTA.",
    "facebook_post": "1 conversational Facebook post, 400-800 characters, warm, ends with an open discussion question.",
    "carousel": "Exactly 5 carousel slides, each at most 170 characters. Slide 1 title hook, slides 2-4 steps, slide 5 CTA.",
}


def _write_post_with_ai(
    db: Session,
    cid: str,
    *,
    kind: str,
    platform: str,
    topic_title: str,
    evidence: list[dict[str, Any]],
    prefer_real: bool,
) -> tuple[list[str], str, list[str]]:
    """Platform-native blocks from the post_writer helper. Returns (blocks, ai_mode, warnings).

    Runs through HelperRunner so the monthly/daily budget, the full Business Profile and the
    approved answers apply, and every failure comes back as a warning instead of silence.
    """
    out, ai_mode, warnings = HelperRunner(db, cid).run_with_meta(
        "post_writer",
        {
            "title": topic_title,
            "topic": topic_title,
            "kind": kind,
            "platform": platform,
            "guide": KIND_GUIDES[kind],
            "evidence": [clean_copy(str(e.get("text", "")))[:200] for e in evidence[:3] if e.get("text")],
        },
        prefer_real=prefer_real,
    )
    if ai_mode != "real":
        return [], "practice", warnings
    blocks = [clean_copy(str(b)) for b in (out.get("blocks") or []) if str(b).strip()]
    if kind == "x_thread" and len(blocks) == 1:
        blocks = split_thread(blocks[0])
    elif kind == "carousel":
        blocks = blocks[:CAROUSEL_MAX_SLIDES]
    if not blocks:
        warnings.append("AI returned an empty post; used the template instead.")
        return [], "practice", warnings
    return blocks, "real", warnings


def check_limits(platform: str, blocks: list[str], *, kind: str = "") -> dict[str, Any]:
    """Pure: per-block counts against the platform limit. Carousels use the slide limit."""
    if kind == "carousel":
        limit = CAROUSEL_SLIDE_LIMIT
    else:
        limit = PLATFORM_LIMITS.get(platform, 0)
    counts = [count_chars(b) for b in blocks]
    over = [i for i, c in enumerate(counts) if limit and c > limit]
    issues = [f"{platform_label(platform)} block {i + 1} is {counts[i]}/{limit} characters." for i in over]
    if kind == "carousel" and len(blocks) > CAROUSEL_MAX_SLIDES:
        issues.append(f"A carousel can have up to {CAROUSEL_MAX_SLIDES} slides (has {len(blocks)}).")
    if not any(b.strip() for b in blocks):
        issues.append("The post is empty.")
    return {"platform": platform, "limit": limit, "counts": counts, "over": over, "ok": not issues, "issues": issues}


def split_thread(text: str, limit: int = PLATFORM_LIMITS["x"]) -> list[str]:
    """Split text into thread posts at sentence boundaries, each within the limit."""
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", text or "") if s.strip()]
    out: list[str] = []
    cur = ""
    for s in sentences:
        while count_chars(s) > limit:  # very long sentence: hard wrap at a word boundary
            cut = s[:limit].rsplit(" ", 1)[0] or s[:limit]
            if cur:
                out.append(cur)
                cur = ""
            out.append(cut.strip())
            s = s[len(cut):].strip()
        cand = f"{cur} {s}".strip() if cur else s
        if count_chars(cand) <= limit:
            cur = cand
        else:
            out.append(cur)
            cur = s
    if cur:
        out.append(cur)
    return out


def _blocks_from_script(s: dict[str, Any], kind: str) -> list[str]:
    beats = [b["text"] for b in s.get("beats", []) if b.get("text")]
    hook = s["hooks"][0] if s.get("hooks") else s.get("topic", "")
    if kind == "x_thread":
        return split_thread(" ".join([hook] + beats[1:]))
    if kind == "carousel":
        slides = [hook] + beats[1:]
        return [sl if count_chars(sl) <= CAROUSEL_SLIDE_LIMIT else sl[: CAROUSEL_SLIDE_LIMIT - 3].rsplit(" ", 1)[0] + "..." for sl in slides][:CAROUSEL_MAX_SLIDES]
    return ["\n\n".join([hook] + beats[1:])]


def _blocks_from_topic(topic: str, evidence: list[dict[str, Any]], kind: str) -> list[str]:
    q = next((e["text"] for e in evidence if e.get("kind") == "buyer_question"), topic)
    body = [
        f"A buyer asked: {q.rstrip('?')}?",
        "The usual answer is a quick fix. It works for a week, then the problem comes back.",
        "What works: find the root cause, fix it on a test copy, ship it with a short checklist.",
        "The checklist is what keeps it fixed after handover.",
        "Want the checklist we use? Comment checklist and we will share it.",
    ]
    if kind == "x_thread":
        return split_thread(" ".join(body))
    if kind == "carousel":
        return [topic.rstrip("?.! ")] + body[1:]
    return ["\n\n".join(body)]


def build_written_post(db: Session, client_id: str, *, kind: str, topic_id: int | None = None, script_id: int | None = None, blocks: list[str] | None = None, prefer_real: bool = True) -> DraftRecord:
    cid = require_client_id(client_id)
    if kind not in POST_KINDS:
        raise ValueError(f"Pick one of: {', '.join(POST_KINDS)}.")
    platform = POST_KINDS[kind]
    topic_title = ""
    evidence: list[dict[str, Any]] = []
    if script_id:
        s = script_dict(get_script(db, cid, script_id))
        topic_id = topic_id or s["topic_id"]
        made = _blocks_from_script(s, kind)
    else:
        made = []
    if not topic_id:
        raise ValueError("Pick a topic or a script to write from.")
    topic = get_topic(db, cid, int(topic_id))
    topic_title = topic.topic
    evidence = (topic.metadata_json or {}).get("evidence", [])
    ai_mode = "practice"
    warnings: list[str] = []
    if blocks:
        made = [clean_copy(b) for b in blocks if b.strip()]
    elif not made:
        made, ai_mode, warnings = _write_post_with_ai(
            db, cid, kind=kind, platform=platform, topic_title=topic_title, evidence=evidence, prefer_real=prefer_real
        )
        if not made:
            made = _blocks_from_topic(topic_title, evidence, kind)
    made = [clean_copy(b) for b in made]
    limits = check_limits(platform, made, kind=kind)
    fc = fact_check(db, cid, "\n".join(made), "\n".join(e.get("text", "") for e in evidence), prefer_real=prefer_real)
    opp = _ensure_opportunity(db, cid, topic)
    d = DraftRecord(
        client_id=cid, opportunity_id=opp.id, pillar=PILLAR, kind="post", text="\n\n".join(made), versions_json=["\n\n".join(made)], ai_mode=ai_mode,
        checks_passed_json={"post_kind": kind, "platform": platform, "topic_id": topic.id, "topic": topic_title, "script_id": script_id, "blocks": made, "limits": limits, "fact_check": fc, "warnings": warnings},
    )
    db.add(d)
    db.flush()
    return d


def update_post(db: Session, client_id: str, draft_id: int, blocks: list[str], *, prefer_real: bool = True) -> DraftRecord:
    cid = require_client_id(client_id)
    d = verify_client_record(db, DraftRecord, draft_id, cid)
    if d is None or d.kind != "post":
        raise KeyError("Post not found.")
    c = dict(d.checks_passed_json or {})
    made = [clean_copy(b) for b in blocks if b.strip()]
    c["blocks"] = made
    c["limits"] = check_limits(c.get("platform", "linkedin"), made, kind=c.get("post_kind", ""))
    c["fact_check"] = fact_check(db, cid, "\n".join(made), "", prefer_real=prefer_real)
    d.checks_passed_json = c
    d.text = "\n\n".join(made)
    d.versions_json = list(d.versions_json or []) + [d.text]
    db.flush()
    return d


def post_dict(d: DraftRecord) -> dict[str, Any]:
    c = d.checks_passed_json or {}
    fc = c.get("fact_check") or {}
    lim = c.get("limits") or {}
    return {
        "id": d.id,
        "kind": c.get("post_kind", ""),
        "platform": c.get("platform", ""),
        "platform_label": platform_label(c.get("platform", "")),
        "topic_id": c.get("topic_id"),
        "topic": c.get("topic", ""),
        "blocks": c.get("blocks", []),
        "warnings": c.get("warnings", []),
        "limits": lim,
        "fact_check": fc,
        "status": "blocked" if not fc.get("passed", False) else ("over_limit" if not lim.get("ok", True) else "ready"),
        "ai_mode": d.ai_mode,
        "created_at": iso(d.created_at),
    }


def list_posts(db: Session, client_id: str, limit: int = 50) -> list[dict[str, Any]]:
    cid = require_client_id(client_id)
    rows = db.scalars(scoped_select(DraftRecord, cid, DraftRecord.pillar == PILLAR, DraftRecord.kind == "post").order_by(DraftRecord.id.desc()).limit(limit)).all()
    return [post_dict(d) for d in rows]
