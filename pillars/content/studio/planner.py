"""Weekly Uploading Plan: 7-day multi-platform ideas, hooks, captions, and image/video prompts."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from core.ai.runner import HelperRunner
from core.db.models import ContentTrend, DraftRecord, FindRecord, OpportunityRecord
from core.models.scope import require_client_id, scoped_select
from pillars.content.studio.common import PILLAR, clean_copy, client_brief, default_focus, iso, platform_label
from pillars.content.studio.topics import week_label

DAYS: tuple[str, ...] = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
ALL_PLATFORMS: tuple[str, ...] = ("linkedin", "x", "instagram", "youtube", "facebook")
# Formats per platform, used in turn when a platform appears more than once in the week.
PLATFORM_FORMATS: dict[str, tuple[str, ...]] = {
    "linkedin": ("Story + Checklist Post", "Weekly Lesson / Case Breakdown"),
    "x": ("3-Part Thread", "Quick Contrarian Take"),
    "instagram": ("Reel / Carousel", "Carousel"),
    "youtube": ("Short Video (55s)", "Short Video (30s)"),
    "facebook": ("Community Value Post", "Discussion Question Post"),
}


def plan_slots(platforms: list[str] | None) -> list[dict[str, str]]:
    """Seven (day, platform, format) slots that only use the chosen platforms, spread evenly."""
    chosen = [p for p in ALL_PLATFORMS if p in {x.lower().strip() for x in (platforms or [])}] or list(ALL_PLATFORMS)
    seen: dict[str, int] = {}
    slots: list[dict[str, str]] = []
    for idx, day in enumerate(DAYS):
        plat = chosen[idx % len(chosen)]
        n = seen.get(plat, 0)
        seen[plat] = n + 1
        fmts = PLATFORM_FORMATS[plat]
        slots.append({"day": day, "platform": plat, "format": fmts[n % len(fmts)]})
    return slots


def _template_item(slot: dict[str, str], topic: str) -> dict[str, str]:
    subj = topic.rstrip("?.! ")
    return {
        **slot,
        "topic": topic,
        "hook": f"Most teams get this wrong: {subj[:1].lower() + subj[1:]}.",
        "caption": (
            f"Most teams get this wrong: {subj[:1].lower() + subj[1:]}.\n\n"
            "The quick fix works for a week, then the same bottleneck returns.\n"
            "Write the scope down, check proof first, and give it one clear owner.\n\n"
            "Comment 'checklist' if you want the template we use."
        ),
        "image_prompt": (
            f"Clean minimalist editorial graphic showing a 3-step workflow diagram about '{subj}', soft light background, "
            "dark readable typography, one accent colour, modern SaaS style, 4:5 aspect ratio, no small text"
        ),
        "video_prompt": (
            f"9:16 vertical short: 0-3s presenter to camera stating the problem of '{subj}'; 3-20s screen recording of a "
            "3-step checklist with bold captions; 20-30s presenter with a soft follow CTA; natural light, quick cuts"
        ),
    }


def _template_topics(cid: str, topics: list[str]) -> list[str]:
    if topics:
        return topics
    b = client_brief(cid)
    out = [f"What slows down {p.rstrip('.').lower()}" for p in b["pains"][:3]]
    out += [f"What to check before buying {s}" for s in b["services"][:3]]
    return out or [f"How {b['brand']} keeps delivery on track"]


def _ensure_plan_opportunity(db: Session, cid: str, week: str) -> OpportunityRecord:
    ext = f"weekly_plan:{week}"
    find = db.scalars(scoped_select(FindRecord, cid, FindRecord.platform == "content_plan", FindRecord.external_id == ext)).first()
    if find is None:
        find = FindRecord(
            client_id=cid,
            pillar=PILLAR,
            platform="content_plan",
            external_id=ext,
            url="",
            title=f"Weekly Content Plan {week}",
            body=f"7-day multi-platform uploading plan for {week}.",
            origin="live",
            raw_json={"kind": "weekly_plan", "week": week},
        )
        db.add(find)
        db.flush()
    opp = db.scalars(scoped_select(OpportunityRecord, cid, OpportunityRecord.find_id == find.id)).first()
    if opp is None:
        opp = OpportunityRecord(
            client_id=cid,
            find_id=find.id,
            pillar=PILLAR,
            score=9,
            reasons_json=[f"7-day plan for {week}"],
            matched_service="weekly_plan",
            status="drafted",
        )
        db.add(opp)
        db.flush()
    return opp


def get_weekly_plan(db: Session, client_id: str) -> dict[str, Any]:
    cid = require_client_id(client_id)
    drafts = db.scalars(
        scoped_select(DraftRecord, cid, DraftRecord.pillar == PILLAR, DraftRecord.kind == "weekly_plan").order_by(DraftRecord.id.desc())
    ).all()
    if not drafts:
        return {"week": week_label(), "theme": "", "ai_mode": "none", "items": [], "updated_at": None}
    d = drafts[0]
    meta = d.checks_passed_json or {}
    return {
        "id": d.id,
        "week": meta.get("week", week_label()),
        "theme": meta.get("theme", ""),
        "focus": meta.get("focus", ""),
        "ai_mode": d.ai_mode or "practice",
        "items": meta.get("items", []),
        "warnings": meta.get("warnings", []),
        "updated_at": iso(d.created_at),
    }


def generate_weekly_plan(
    db: Session,
    client_id: str,
    *,
    focus: str = "",
    platforms: list[str] | None = None,
    prefer_real: bool = True,
) -> dict[str, Any]:
    cid = require_client_id(client_id)
    week = week_label()
    # This week's live and suggested topics only (rejected or old weeks are not plan material).
    trends = [
        t for t in db.scalars(
            scoped_select(ContentTrend, cid).order_by(ContentTrend.outlier_score.desc(), ContentTrend.id.desc()).limit(40)
        ).all()
        if t.topic and (t.metadata_json or {}).get("week") == week and (t.metadata_json or {}).get("status", "suggested") != "rejected"
    ][:8]
    topic_payload = [
        {
            "topic": t.topic,
            "evidence": [clean_copy(str(e.get("text", "")))[:200] for e in (t.metadata_json or {}).get("evidence", [])[:2] if e.get("text")],
        }
        for t in trends
    ]
    slots = plan_slots(platforms)
    used_focus = (focus or "").strip() or default_focus(cid)

    out, ai_mode, warnings = HelperRunner(db, cid).run_with_meta(
        "weekly_planner",
        {"title": f"Weekly plan {week}", "week": week, "focus": used_focus, "platforms": sorted({s["platform"] for s in slots}),
         "slots": slots, "topics": topic_payload},
        prefer_real=prefer_real,
    )
    ai_items = [i for i in (out.get("items") or []) if isinstance(i, dict)] if ai_mode == "real" else []
    if ai_mode == "real" and len(ai_items) < len(slots):
        warnings.append(f"AI returned {len(ai_items)} of {len(slots)} days; the missing days use the template.")
    fallback_topics = _template_topics(cid, [t["topic"] for t in topic_payload])

    items_out: list[dict[str, Any]] = []
    filled_by_ai = 0
    for idx, slot in enumerate(slots):
        src = ai_items[idx] if idx < len(ai_items) else None
        from_ai = bool(src and all(str(src.get(k) or "").strip() for k in ("topic", "hook", "caption")))
        if from_ai and src is not None:
            d = {**slot, **{k: str(src.get(k) or "") for k in ("topic", "hook", "caption", "image_prompt", "video_prompt")}}
            filled_by_ai += 1
        else:
            d = _template_item(slot, fallback_topics[idx % len(fallback_topics)])
        # The slot decides day, platform and format, whatever the model wrote.
        d.update(slot)
        d["platform_label"] = platform_label(d["platform"])
        d["source"] = "ai" if from_ai else "template"
        for k in ("topic", "hook", "caption", "image_prompt", "video_prompt"):
            d[k] = clean_copy(str(d.get(k, "")))
        items_out.append(d)
    if ai_mode == "real" and filled_by_ai == 0:
        ai_mode = "practice"
    theme = clean_copy(str(out.get("theme") or "")) if ai_mode == "real" else ""
    theme = theme or f"{client_brief(cid)['brand']} weekly plan"

    opp = _ensure_plan_opportunity(db, cid, week)
    summary_text = "\n\n".join(f"{it['day']} ({it['platform_label']}): {it['topic']}\n{it['caption']}" for it in items_out)
    draft = DraftRecord(
        client_id=cid,
        opportunity_id=opp.id,
        pillar=PILLAR,
        kind="weekly_plan",
        text=summary_text,
        versions_json=[summary_text],
        checks_passed_json={"week": week, "theme": theme, "focus": focus, "items": items_out, "warnings": warnings},
        ai_mode=ai_mode,
    )
    db.add(draft)
    db.flush()
    return {
        "id": draft.id,
        "week": week,
        "theme": theme,
        "focus": focus,
        "ai_mode": ai_mode,
        "items": items_out,
        "warnings": warnings,
        "updated_at": iso(draft.created_at),
    }
