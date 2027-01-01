"""Weekly Uploading Plan: 7-day multi-platform ideas, hooks, captions, and image/video prompts."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from core.ai.runner import HelperRunner, _load_routing_tiers, _resolve_model_for_tier
from core.config import get_settings
from core.connectors.registry import check_connection_health
from core.db.models import AICallRecord, ContentTrend, DraftRecord, FindRecord, OpportunityRecord
from core.knowledge_base import KnowledgeBase
from core.llm.claude_client import ClaudeClient
from core.models.scope import require_client_id, scoped_select
from pillars.content.studio.common import PILLAR, clean_copy, iso, platform_label, utcnow
from pillars.content.studio.topics import week_label

DAYS: tuple[str, ...] = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
DEFAULT_PLAN_SLOTS: tuple[tuple[str, str, str], ...] = (
    ("Monday", "linkedin", "Story + Checklist Post"),
    ("Tuesday", "x", "3-Part Thread"),
    ("Wednesday", "instagram", "Reel / Carousel"),
    ("Thursday", "youtube", "Short Video (55s)"),
    ("Friday", "facebook", "Community Value Post"),
    ("Saturday", "x", "Quick Contrarian Take"),
    ("Sunday", "linkedin", "Weekly Lesson / Case Breakdown"),
)


class PlanDaySchema(BaseModel):
    day: str
    platform: str
    format: str
    topic: str
    hook: str
    caption: str
    image_prompt: str
    video_prompt: str


class WeeklyPlanSchema(BaseModel):
    theme: str = Field(description="Short 5-10 word weekly theme")
    items: list[PlanDaySchema] = Field(min_length=5, description="7 daily items for Monday through Sunday")


def _practice_plan(cid: str, topics: list[str], focus: str) -> WeeklyPlanSchema:
    try:
        ent = KnowledgeBase().get_entity(cid)
        brand = ent.name
        offer = ent.service_lines[0].name if ent.service_lines else "our core service"
    except Exception:
        brand = cid
        offer = "our core service"

    seed_topics = topics or [
        f"How {brand} eliminates project delivery delays",
        f"What to check before hiring for {offer}",
        f"Common mistakes teams make with {offer}",
    ]
    items: list[PlanDaySchema] = []
    for idx, (day, plat, fmt) in enumerate(DEFAULT_PLAN_SLOTS):
        t = seed_topics[idx % len(seed_topics)]
        subj = t.rstrip("?.! ")
        focus_note = f" (angle: {focus})" if focus else ""
        items.append(
            PlanDaySchema(
                day=day,
                platform=plat,
                format=fmt,
                topic=clean_copy(t),
                hook=clean_copy(f"Most teams miss this on {subj.lower()}{focus_note}."),
                caption=clean_copy(
                    f"Most teams miss this on {subj.lower()}.\n\n"
                    "The quick fix works for a week, then the same bottleneck returns.\n"
                    "Document the scope, verify proof first, and track one clear owner.\n\n"
                    "Comment 'checklist' if you want the exact template we use."
                ),
                image_prompt=clean_copy(
                    f"Clean minimalist editorial graphic on soft lavender-white card background showing a 3-step workflow diagram for '{subj}', crisp dark obsidian typography, subtle periwinkle accent lines, modern SaaS aesthetic, 4:5 aspect ratio, no gibberish text"
                ),
                video_prompt=clean_copy(
                    f"9:16 vertical short-form video, founder speaking to camera in bright modern workspace for 3s hook on '{subj}', cut to clean screen recording of a 3-step checklist with bold readable captions, smooth pacing, natural lighting"
                ),
            )
        )
    return WeeklyPlanSchema(theme=focus or f"{brand} Weekly Content Plan", items=items)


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
    trends = db.scalars(
        scoped_select(ContentTrend, cid).order_by(ContentTrend.outlier_score.desc(), ContentTrend.id.desc()).limit(10)
    ).all()
    topic_titles = [t.topic for t in trends if t.topic]
    target_plats = [p.lower().strip() for p in (platforms or ["x", "linkedin", "instagram", "facebook", "youtube"]) if p]

    try:
        profile_text = KnowledgeBase().grounding_text(cid)[:5000]
    except Exception:
        profile_text = f"Client: {cid}"

    runner = HelperRunner(db, cid)
    tiers = _load_routing_tiers()
    writer_cfg = tiers.get("writer", {})
    model_id = _resolve_model_for_tier("writer", writer_cfg)
    settings = get_settings()

    ai_mode = "practice"
    used_model = "practice-rules-v2"
    warnings: list[str] = []
    plan: WeeklyPlanSchema | None = None

    use_real = False
    if prefer_real and settings.llm_mode != "mock":
        health = check_connection_health(db, client_id=cid, service="claude")
        use_real = bool(health.healthy and health.mode == "real")

    if use_real:
        try:
            api_key = runner._resolve_provider_key("claude", "ANTHROPIC_API_KEY")
            client = ClaudeClient(api_key)
            sys_prompt = (
                "Return complete JSON matching emit_weeklyplanschema with theme and all 7 items (Monday-Sunday) spread across "
                f"{', '.join(target_plats)}. Keep each caption crisp (50-100 words), no em dashes, and use ONLY real facts "
                "from the Business Profile. Every item needs day, platform, format, topic, hook, caption, image_prompt, and video_prompt."
            )
            usr_prompt = (
                f"CLIENT_ID: {cid}\nWEEK: {week}\nFOCUS: {focus or 'AssignX managed execution and DoLancer sprints'}\n"
                f"PLATFORMS: {', '.join(target_plats)}\n"
                f"TOP TOPICS: {topic_titles[:6]}\n\n"
                f"BUSINESS PROFILE:\n{profile_text[:2000]}"
            )
            res = client.generate_structured(
                model=model_id,
                system_prompt=sys_prompt,
                user_prompt=usr_prompt,
                schema=WeeklyPlanSchema,
                max_output_tokens=4096,
            )
            plan = res.parsed
            if not plan.items:
                warnings.append("Claude returned 0 plan items; used structured template.")
            else:
                ai_mode = "real"
                used_model = res.meta.model
                db.add(
                    AICallRecord(
                        client_id=cid,
                        helper_name="weekly_plan",
                        model=used_model,
                        ai_mode="real",
                        input_tokens=res.meta.input_tokens,
                        output_tokens=res.meta.output_tokens,
                        cost_usd=round((res.meta.input_tokens / 1e6) * 3.0 + (res.meta.output_tokens / 1e6) * 15.0, 6),
                        latency_ms=res.meta.latency_ms,
                        schema_valid=True,
                    )
                )
        except Exception as exc:
            warnings.append(f"Claude weekly plan failed; used structured template. Error: {str(exc)[:180]}")

    if plan is None or not plan.items:
        plan = _practice_plan(cid, topic_titles, focus)
        ai_mode = "practice"

    items_out = []
    for item in plan.items[:7]:
        d = item.model_dump()
        d["platform"] = d["platform"].lower().strip()
        d["platform_label"] = platform_label(d["platform"])
        for k in ("topic", "hook", "caption", "image_prompt", "video_prompt"):
            d[k] = clean_copy(str(d.get(k, "")))
        items_out.append(d)

    opp = _ensure_plan_opportunity(db, cid, week)
    summary_text = "\n\n".join(f"{it['day']} ({it['platform_label']}): {it['topic']}\n{it['caption']}" for it in items_out)
    draft = DraftRecord(
        client_id=cid,
        opportunity_id=opp.id,
        pillar=PILLAR,
        kind="weekly_plan",
        text=summary_text,
        versions_json=[summary_text],
        checks_passed_json={"week": week, "theme": plan.theme, "focus": focus, "items": items_out, "warnings": warnings},
        ai_mode=ai_mode,
    )
    db.add(draft)
    db.flush()
    return {
        "id": draft.id,
        "week": week,
        "theme": plan.theme,
        "focus": focus,
        "ai_mode": ai_mode,
        "items": items_out,
        "warnings": warnings,
        "updated_at": iso(draft.created_at),
    }
