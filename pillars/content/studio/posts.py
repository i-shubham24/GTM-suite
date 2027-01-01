"""Written posts: LinkedIn posts, X threads and carousels (slide text list), with per-platform limits.

Carousels are a list of slide texts; a Canva connector can turn them into images later.
Stored as ``drafts`` rows (kind ``post``) on the topic's opportunity, fact-checked like scripts.
"""

from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from core.ai.runner import HelperRunner, _load_routing_tiers, _resolve_model_for_tier
from core.config import get_settings
from core.connectors.registry import check_connection_health
from core.db.models import AICallRecord, DraftRecord
from core.knowledge_base import KnowledgeBase
from core.llm.claude_client import ClaudeClient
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


class WrittenPostSchema(BaseModel):
    blocks: list[str] = Field(min_length=1)


def _write_post_with_claude(
    db: Session,
    cid: str,
    *,
    kind: str,
    platform: str,
    topic_title: str,
    evidence: list[dict[str, Any]],
) -> tuple[list[str], str]:
    """Generate platform-native blocks using Claude grounded in the client Business Profile."""
    settings = get_settings()
    if settings.llm_mode == "mock":
        return [], "practice"
    health = check_connection_health(db, client_id=cid, service="claude")
    if not (health.healthy and health.mode == "real"):
        return [], "practice"
    try:
        runner = HelperRunner(db, cid)
        tiers = _load_routing_tiers()
        writer_cfg = tiers.get("writer", {})
        model_id = _resolve_model_for_tier("writer", writer_cfg)
        api_key = runner._resolve_provider_key("claude", "ANTHROPIC_API_KEY")
        profile_text = KnowledgeBase().grounding_text(cid)[:2400]
        kind_guide = {
            "x_thread": "Write an X (Twitter) thread of 3 to 4 crisp blocks (each STRICTLY <= 250 characters). Block 1 is a bold hook. Last block has a soft engagement CTA.",
            "linkedin_post": "Write 1 punchy LinkedIn founder/operator post (900-1400 chars max) with short scannable lines, concrete workflow takeaway, and a soft comment CTA.",
            "facebook_post": "Write 1 conversational Facebook group/page post (~400-800 chars) speaking warmly to founders/operators, ending with an open discussion question.",
            "carousel": "Write 5 short Instagram/LinkedIn Carousel slide texts (each <= 170 characters). Slide 1 is title hook, slides 2-4 are tight steps, slide 5 is CTA.",
        }[kind]
        ev_lines = [clean_copy(str(e.get("text", "")))[:200] for e in evidence[:3] if e.get("text")]
        res = ClaudeClient(api_key).generate_structured(
            model=model_id,
            system_prompt=(
                f"You write high-converting B2B {platform_label(platform)} content. {kind_guide} "
                "Use ONLY true service details from the Business Profile. Never invent stats, client results, pricing, or fake metrics. Never use em dashes."
            ),
            user_prompt=f"CLIENT_ID: {cid}\nTOPIC: {topic_title}\nCONTEXT: {ev_lines}\n\nBUSINESS PROFILE:\n{profile_text}",
            schema=WrittenPostSchema,
            max_output_tokens=1400,
        )
        blocks = [clean_copy(b) for b in res.parsed.blocks if b and b.strip()]
        if kind == "x_thread" and len(blocks) == 1:
            blocks = split_thread(blocks[0])
        elif kind == "carousel":
            blocks = blocks[:CAROUSEL_MAX_SLIDES]
        db.add(
            AICallRecord(
                client_id=cid,
                helper_name=f"post_{kind}",
                model=res.meta.model,
                ai_mode="real",
                input_tokens=res.meta.input_tokens,
                output_tokens=res.meta.output_tokens,
                cost_usd=round((res.meta.input_tokens / 1e6) * 3.0 + (res.meta.output_tokens / 1e6) * 15.0, 6),
                latency_ms=res.meta.latency_ms,
                schema_valid=True,
            )
        )
        return (blocks, "real") if blocks else ([], "practice")
    except Exception:
        return [], "practice"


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
    if blocks:
        made = [clean_copy(b) for b in blocks if b.strip()]
    elif not made:
        if prefer_real:
            made, ai_mode = _write_post_with_claude(
                db, cid, kind=kind, platform=platform, topic_title=topic_title, evidence=evidence
            )
        if not made:
            made = _blocks_from_topic(topic_title, evidence, kind)
    made = [clean_copy(b) for b in made]
    limits = check_limits(platform, made, kind=kind)
    fc = fact_check(db, cid, "\n".join(made), "\n".join(e.get("text", "") for e in evidence), prefer_real=prefer_real)
    opp = _ensure_opportunity(db, cid, topic)
    d = DraftRecord(
        client_id=cid, opportunity_id=opp.id, pillar=PILLAR, kind="post", text="\n\n".join(made), versions_json=["\n\n".join(made)], ai_mode=ai_mode,
        checks_passed_json={"post_kind": kind, "platform": platform, "topic_id": topic.id, "topic": topic_title, "script_id": script_id, "blocks": made, "limits": limits, "fact_check": fc},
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
