"""Scripts: script_writer (3 hooks + timed beats per channel format) -> hook_checker -> fact_checker.

A script whose fact check finds an unverified claim is ``blocked``: no render and no posting until a
person edits it and the check passes (pause-the-loop rule).

Storage: one ``finds`` + ``opportunities`` row per topic (external id ``topic:<trend id>``) and one
``drafts`` row (kind ``script``) per script. ``checks_passed_json`` holds hooks, scores, beats and the
fact check result.
"""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy.orm import Session

from core.ai.runner import HelperRunner
from core.db.models import ContentTrend, DraftRecord, FindRecord, OpportunityRecord
from core.models.scope import require_client_id, scoped_select, verify_client_record
from pillars.content.studio.common import PILLAR, clean_copy, iso, platform_label
from pillars.content.studio.topics import get_topic, note_on_topic

# Beat plans per format: (start, end, role). Seconds.
BEATS: dict[str, list[tuple[int, int, str]]] = {
    "short_video": [(0, 3, "hook"), (3, 15, "problem"), (15, 35, "fix"), (35, 45, "proof"), (45, 55, "next step")],
    "long_video": [(0, 15, "hook"), (15, 90, "problem"), (90, 300, "fix"), (300, 420, "proof"), (420, 480, "next step")],
}
VIDEO_FORMAT_FOR: dict[str, str] = {"youtube": "short_video", "tiktok": "short_video", "instagram": "short_video", "facebook": "short_video", "linkedin": "short_video", "x": "short_video"}


def _profile(cid: str) -> tuple[str, str]:
    from core.knowledge_base import KnowledgeBase

    try:
        kb = KnowledgeBase()
        p = kb.get_entity(cid)
        service = p.service_lines[0].name if p.service_lines else ""
        return kb.grounding_text(cid), service
    except Exception:  # noqa: BLE001
        return "", ""


def _ensure_opportunity(db: Session, cid: str, topic: ContentTrend) -> OpportunityRecord:
    ext = f"topic:{topic.id}"
    find = db.scalars(scoped_select(FindRecord, cid, FindRecord.platform == "content_topic", FindRecord.external_id == ext)).first()
    md = topic.metadata_json or {}
    if find is None:
        find = FindRecord(client_id=cid, pillar=PILLAR, platform="content_topic", external_id=ext, url=topic.source_url or "", title=topic.topic[:512],
                          body="\n".join(str(e.get("text", "")) for e in md.get("evidence", []))[:4000], origin=md.get("origin", "sample"), raw_json={"kind": "topic", "topic_id": topic.id})
        db.add(find)
        db.flush()
    opp = db.scalars(scoped_select(OpportunityRecord, cid, OpportunityRecord.find_id == find.id)).first()
    if opp is None:
        opp = OpportunityRecord(client_id=cid, find_id=find.id, pillar=PILLAR, score=round(float(topic.outlier_score or 0)), reasons_json=[str(e.get("text", ""))[:200] for e in md.get("evidence", [])][:4], matched_service="content_topic", status="drafted")
        db.add(opp)
        db.flush()
    return opp


def practice_script(topic: str, evidence: list[dict[str, Any]], service: str, format_type: str) -> tuple[list[str], list[dict[str, Any]]]:
    """Deterministic stand-in when no real AI is connected. No numbers, so nothing is ungrounded."""
    subject = topic.rstrip("?.! ")
    short = subject if len(subject) <= 60 else subject[:57].rsplit(" ", 1)[0]
    question = next((e["text"] for e in evidence if e.get("kind") == "buyer_question"), subject)
    winner = next((e for e in evidence if e.get("kind") == "competitor_winner"), None)
    hooks = [
        clean_copy(f"Most teams get this wrong: {short.lower()}."),
        clean_copy(f"A buyer asked us this week: {question.rstrip('?')}?"),
        clean_copy(f"Before you spend money on {short.lower()}, watch this."),
    ]
    lines = {
        "hook": hooks[0],
        "problem": "Here is what usually happens: the quick fix works for a week, then the same problem comes back and costs more.",
        "fix": "What works instead: find the root cause first, fix it on a test copy, then ship it with a short checklist so it stays fixed.",
        "proof": f"This is the same process we use for clients{(' on ' + service.lower()) if service else ''}." + (" The channels that win on this topic show the fix on screen, so we do too." if winner else ""),
        "next step": "Comment the word checklist and we will send you the steps we use.",
    }
    beats = [{"start": s, "end": e, "role": role, "text": clean_copy(lines[role]), "visual": "Face to camera with on-screen text" if role in ("hook", "next step") else "Screen recording or b-roll with captions"} for s, e, role in BEATS[format_type]]
    return hooks, beats


def spoken_text(hooks: list[str], beats: list[dict[str, Any]]) -> str:
    """Only the words people hear or read (timings excluded so they never trip the number check)."""
    return "\n".join([hooks[0] if hooks else ""] + [str(b.get("text", "")) for b in beats if b.get("role") != "hook"]).strip()


def score_hooks(db: Session, cid: str, hooks: list[str], *, prefer_real: bool) -> tuple[list[dict[str, Any]], str, str]:
    out, ai_mode, _w = HelperRunner(db, cid).run_with_meta("hook_checker", {"hooks": hooks, "title": hooks[0] if hooks else ""}, prefer_real=prefer_real)
    scores = [
        {
            "hook": str(h.get("hook") or (hooks[idx] if idx < len(hooks) else "")),
            "score": int(h.get("score") or 5),
            "reason": str(h.get("reason") or ""),
        }
        for idx, h in enumerate(out.get("hook_scores") or [])
        if str(h.get("hook") or (hooks[idx] if idx < len(hooks) else "")).strip()
    ]
    if not scores:
        scores = [{"hook": h, "score": 5, "reason": "Not scored."} for h in hooks]
    best = max(scores, key=lambda s: s["score"])["hook"] if scores else ""
    return scores, best, ai_mode


def fact_check(db: Session, cid: str, text: str, source_text: str, *, prefer_real: bool) -> dict[str, Any]:
    facts, _ = _profile(cid)
    out, ai_mode, _w = HelperRunner(db, cid).run_with_meta(
        "fact_checker", {"script_text": text, "profile_facts": facts[:6000], "source_text": (source_text or "")[:4000]}, prefer_real=prefer_real
    )
    claims = [str(c) for c in out.get("unverified_claims") or []]
    return {"passed": bool(out.get("passed", True)) and not claims, "unverified_claims": claims, "ai_mode": ai_mode}


def script_dict(d: DraftRecord) -> dict[str, Any]:
    c = d.checks_passed_json or {}
    fc = c.get("fact_check") or {}
    return {
        "id": d.id,
        "topic_id": c.get("topic_id"),
        "topic": c.get("topic", ""),
        "warnings": c.get("warnings", []),
        "channel": c.get("channel", "youtube"),
        "channel_label": platform_label(c.get("channel", "youtube")),
        "format_type": c.get("format_type", "short_video"),
        "hooks": c.get("hooks", []),
        "hook_scores": c.get("hook_scores", []),
        "best_hook": c.get("best_hook", ""),
        "beats": c.get("beats", []),
        "script_text": d.text,
        "fact_check": fc,
        "status": "blocked" if not fc.get("passed", False) else c.get("status", "ready"),
        "blocked_reason": "" if fc.get("passed", False) else "Unverified claim: " + "; ".join(fc.get("unverified_claims", []) or ["fact check not run"]) + " Edit the script to continue.",
        "ai_mode": d.ai_mode,
        "versions": len(d.versions_json or []),
        "created_at": iso(d.created_at),
        "updated_at": iso(d.updated_at),
    }


def write_script(db: Session, client_id: str, topic_id: int, *, channel: str = "youtube", format_type: str | None = None, prefer_real: bool = True, note: str = "") -> DraftRecord:
    cid = require_client_id(client_id)
    topic = get_topic(db, cid, topic_id)
    fmt = format_type or VIDEO_FORMAT_FOR.get(channel, "short_video")
    if fmt not in BEATS:
        raise ValueError("Scripts are for video formats (short_video or long_video). Use Written posts for text.")
    md = topic.metadata_json or {}
    evidence = md.get("evidence", [])
    clean_evidence = [
        re.sub(r"\s*\(\d+(?:\.\d+)?x\s+median\)", "", str(e.get("text", ""))).strip()
        for e in evidence
        # Drop only the internal "Search demand estimate" scores; live web evidence (Tavily snippets,
        # also tagged keyword_demand) is real context the script and the fact check need.
        if str(e.get("text", "")).strip() and not (e.get("kind") == "keyword_demand" and e.get("origin") != "live")
    ]
    _facts, service = _profile(cid)
    opp = _ensure_opportunity(db, cid, topic)

    out, ai_mode, warnings = HelperRunner(db, cid).run_with_meta(
        "script_writer",
        {
            "title": topic.topic,
            "topic": topic.topic,
            "channel": channel,
            "format_type": fmt,
            "beat_plan": [f"{s}-{e}s {r}" for s, e, r in BEATS[fmt]],
            "evidence": clean_evidence[:5],
            "fix_note": note[:500],
            "rules": "Three hooks. Timed beats. No em dashes. No numbers, multipliers, or claims that are not in the Business Profile.",
        },
        prefer_real=prefer_real,
    )
    items = [i for i in out.get("items") or [] if isinstance(i, dict)]
    explicit_hooks = [clean_copy(str(h)) for h in (out.get("hooks") or []) if str(h).strip()]
    hooks = (explicit_hooks or [clean_copy(str(i.get("hook"))) for i in items if i.get("hook")])[:3]
    beats: list[dict[str, Any]] = []
    for idx, i in enumerate(items):
        txt = clean_copy(str(i.get("text") or i.get("beat") or ""))
        if not txt:
            continue
        vis = clean_copy(str(i.get("visual") or i.get("on_screen") or ""))
        role = str(i.get("role") or (BEATS[fmt][idx][2] if idx < len(BEATS[fmt]) else "beat"))
        if "start" in i:
            st, en = int(i.get("start", 0)), int(i.get("end", 0))
        else:
            m = re.match(r"^\s*(\d+)\s*[-to]+\s*(\d+)", str(i.get("t") or ""))
            if m:
                st, en = int(m.group(1)), int(m.group(2))
            elif idx < len(BEATS[fmt]):
                st, en = BEATS[fmt][idx][0], BEATS[fmt][idx][1]
            else:
                st, en = idx * 10, (idx + 1) * 10
        beats.append({"start": st, "end": en, "role": role, "text": txt, "visual": vis})

    if ai_mode == "real" and beats and len(hooks) < 3:
        # Only real AI lines: the opening beat is a spoken hook too. Never pad with template hooks
        # in a script labelled as real AI.
        for h in [beats[0]["text"]]:
            if h and h not in hooks:
                hooks.append(h)
        if len(hooks) < 3:
            warnings.append(f"AI gave {len(hooks)} hook(s) instead of 3; use Rewrite to get more options.")

    if not hooks or not beats or (ai_mode != "real" and len(hooks) < 3):
        if ai_mode == "real":
            warnings.append("AI answer had no usable beats; this script is the template, not AI.")
        hooks, beats = practice_script(topic.topic, evidence, service, fmt)
        ai_mode = "practice"
    scores, best, _hm = score_hooks(db, cid, hooks, prefer_real=prefer_real)
    if best and best in hooks:
        hooks = [best] + [h for h in hooks if h != best]
        beats[0]["text"] = best
    text = spoken_text(hooks, beats)
    fc = fact_check(db, cid, text, "\n".join(clean_evidence), prefer_real=prefer_real)
    draft = DraftRecord(
        client_id=cid, opportunity_id=opp.id, pillar=PILLAR, kind="script", text=text, versions_json=[text], ai_mode=ai_mode,
        checks_passed_json={"topic_id": topic.id, "topic": topic.topic, "channel": channel, "format_type": fmt, "hooks": hooks, "hook_scores": scores, "best_hook": hooks[0],
                            "beats": beats, "fact_check": fc, "status": "ready" if fc["passed"] else "blocked", "warnings": warnings},
    )
    db.add(draft)
    md = dict(topic.metadata_json or {})
    if md.get("status") in ("suggested", "picked"):
        md["status"] = "used"
        topic.metadata_json = md
    db.flush()
    return draft


def get_script(db: Session, client_id: str, draft_id: int) -> DraftRecord:
    d = verify_client_record(db, DraftRecord, draft_id, require_client_id(client_id))
    if d is None or d.kind != "script" or d.pillar != PILLAR:
        raise KeyError("Script not found.")
    return d


def update_script(db: Session, client_id: str, draft_id: int, *, hooks: list[str] | None = None, beats: list[dict[str, Any]] | None = None, prefer_real: bool = True) -> DraftRecord:
    """Human edit; re-runs hook scores and the fact check. Only a passing check unblocks the script."""
    cid = require_client_id(client_id)
    d = get_script(db, cid, draft_id)
    c = dict(d.checks_passed_json or {})
    new_hooks = [clean_copy(h) for h in (hooks if hooks is not None else c.get("hooks", [])) if str(h).strip()]
    if not new_hooks:
        raise ValueError("Keep at least one hook.")
    new_beats = [{**b, "text": clean_copy(str(b.get("text", "")))} for b in (beats if beats is not None else c.get("beats", []))]
    if new_beats:
        new_beats[0]["text"] = new_hooks[0]
    scores, _best, _ = score_hooks(db, cid, new_hooks, prefer_real=prefer_real)
    text = spoken_text(new_hooks, new_beats)
    topic = db.get(ContentTrend, c.get("topic_id")) if c.get("topic_id") else None
    src = "\n".join(e.get("text", "") for e in ((topic.metadata_json or {}).get("evidence", []) if topic else []))
    fc = fact_check(db, cid, text, src, prefer_real=prefer_real)
    c.update({"hooks": new_hooks, "hook_scores": scores, "best_hook": new_hooks[0], "beats": new_beats, "fact_check": fc, "status": "ready" if fc["passed"] else "blocked", "edited_by_human": True})
    d.checks_passed_json = c
    d.text = text
    d.versions_json = list(d.versions_json or []) + [text]
    db.flush()
    return d


def list_scripts(db: Session, client_id: str, limit: int = 50) -> list[dict[str, Any]]:
    cid = require_client_id(client_id)
    rows = db.scalars(scoped_select(DraftRecord, cid, DraftRecord.pillar == PILLAR, DraftRecord.kind == "script").order_by(DraftRecord.id.desc()).limit(limit)).all()
    return [script_dict(d) for d in rows]


def record_hook_result(db: Session, cid: str, draft_id: int | None, views: int, baseline: float) -> None:
    """Results reader feedback: store views against the hook used so future hook picks can learn."""
    if not draft_id:
        return
    d = db.get(DraftRecord, draft_id)
    if d is None or d.client_id != cid:
        return
    c = dict(d.checks_passed_json or {})
    hist = list(c.get("hook_results") or [])
    hist.append({"hook": c.get("best_hook", ""), "views": views, "vs_median": round(views / baseline, 2) if baseline else None})
    c["hook_results"] = hist
    d.checks_passed_json = c
    topic = db.get(ContentTrend, c.get("topic_id")) if c.get("topic_id") else None
    if topic is not None and topic.entity_id == cid:
        note_on_topic(topic, "hook_results", {"hook": c.get("best_hook", ""), "views": views})
