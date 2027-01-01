"""Weekly topic ranking from real evidence: buyer questions, competitor winners, keyword demand.

Every topic carries its evidence (what question, which outlier, what demand signal) and its origin.
Rows live in ``content_trends`` (``metadata_json`` holds evidence, status, week, scores, learning).

Ranking (0-10): 50% buyer question demand, 30% competitor winner strength, 20% keyword demand,
plus a learned nudge from how past posts on that topic did (results reader).
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from core.ai.runner import HelperRunner
from core.db.models import ContentOutlier, ContentQuestion, ContentTrend
from core.models.scope import require_client_id, scoped_select, verify_client_record
from pillars.content.studio.common import (
    TOPICS_RUN,
    clean_copy,
    finish_run,
    iso,
    start_run,
    utcnow,
)

FIXTURES = Path(__file__).parent / "fixtures"
STOP = {"a", "an", "the", "and", "or", "but", "for", "to", "of", "in", "on", "at", "by", "with", "from", "is", "are", "was", "be", "do", "does", "did", "how", "why", "what", "when", "who", "which", "your", "you", "my", "our", "we", "i", "it", "this", "that", "these", "those", "can", "should", "would", "could", "get", "vs", "about", "into", "after", "even", "so", "not", "no", "yes", "more", "most", "less", "much", "many", "any", "every", "each", "all"}


def week_label(now=None) -> str:
    y, w, _ = (now or utcnow()).isocalendar()
    return f"{y}-W{w:02d}"


def keywords(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z][a-z0-9]+", (text or "").lower()) if w not in STOP and len(w) > 2}


def _practice_questions(cid: str) -> list[dict[str, Any]]:
    rows = json.loads((FIXTURES / "practice_questions.json").read_text(encoding="utf-8"))
    return [r for r in rows if r.get("target_client") in (cid, "both")]


def keyword_demand(text: str, corpus: list[str]) -> tuple[int, str]:
    """Practice estimate: how many other buyer questions and winners share this topic's words (0-10).

    A real keyword volume connector (DataForSEO / Keyword Planner) is not wired yet, so this is always
    labelled ``practice estimate``.
    """
    kw = keywords(text)
    if not kw:
        return 1, "practice estimate"
    hits = sum(1 for c in corpus if len(kw & keywords(c)) >= 2)
    return max(1, min(10, 2 + hits * 2)), "practice estimate"


def _topic_title(text: str) -> str:
    t = clean_copy(text).rstrip("?.! ")
    return t[:1].upper() + t[1:240]


def topic_dict(t: ContentTrend) -> dict[str, Any]:
    md = t.metadata_json or {}
    return {
        "id": t.id,
        "topic": t.topic,
        "channel": t.channel,
        "score": round(float(t.outlier_score or 0), 1),
        "status": md.get("status", "suggested"),
        "week": md.get("week", ""),
        "evidence": md.get("evidence", []),
        "origin": md.get("origin", "sample"),
        "ai_mode": md.get("ai_mode", "practice"),
        "keyword_mode": md.get("keyword_mode", "practice estimate"),
        "performance": md.get("performance", []),
        "learned_bonus": md.get("learned_bonus", 0.0),
        "rejections": md.get("rejections", []),
        "source_url": t.source_url,
        "created_at": iso(t.created_at),
    }


def _learned_bonus(db: Session, cid: str, kw: set[str]) -> float:
    """Average past nudge of measured topics that share 2+ words with this one (-1.5 .. +1.5)."""
    vals: list[float] = []
    for t in db.scalars(scoped_select(ContentTrend, cid)).all():
        md = t.metadata_json or {}
        if md.get("performance") and len(kw & keywords(t.topic)) >= 2:
            vals.append(float(md.get("learned_bonus", 0.0)))
    return round(max(-1.5, min(1.5, sum(vals) / len(vals))), 2) if vals else 0.0


def rank_topics(db: Session, client_id: str, *, limit: int = 10, prefer_real: bool = True, now=None, trigger: str = "button") -> dict[str, Any]:
    cid = require_client_id(client_id)
    cur = now or utcnow()
    week = week_label(cur)
    run = start_run(db, cid, TOPICS_RUN, trigger)
    warnings: list[str] = []

    questions = db.scalars(scoped_select(ContentQuestion, cid).order_by(ContentQuestion.demand_score.desc(), ContentQuestion.id.desc()).limit(60)).all()
    q_rows: list[dict[str, Any]] = [
        {"text": q.question_text, "demand": int(q.demand_score or 0), "platform": q.source_platform, "id": q.id, "origin": "live", "opportunity_id": q.linked_opportunity_id}
        for q in questions
    ]
    if not q_rows:
        q_rows = [{"text": r["question"], "demand": int(r["demand"]), "platform": r["platform"], "id": None, "origin": "sample", "opportunity_id": None} for r in _practice_questions(cid)]
        warnings.append("No buyer questions from Communities yet; using practice sample questions.")
    outliers = db.scalars(scoped_select(ContentOutlier, cid).order_by(ContentOutlier.outlier_multiplier.desc()).limit(30)).all()
    corpus = [q["text"] for q in q_rows] + [o.video_title for o in outliers]

    candidates: list[dict[str, Any]] = []
    used_outliers: set[int] = set()
    for q in q_rows:
        kw = keywords(q["text"])
        ev = [{"kind": "buyer_question", "text": q["text"], "platform": q["platform"], "score": q["demand"], "origin": q["origin"], "question_id": q["id"]}]
        best_mult = 0.0
        for o in outliers:
            if len(kw & keywords(o.video_title)) >= 2:
                used_outliers.add(o.id)
                best_mult = max(best_mult, float(o.outlier_multiplier))
                ev.append({"kind": "competitor_winner", "text": o.video_title, "url": o.video_url, "handle": o.profile_handle, "multiplier": o.outlier_multiplier, "views": o.views_24h})
        candidates.append({"topic": _topic_title(q["text"]), "q": min(10, q["demand"]), "c": best_mult, "ev": ev, "kw": kw, "origin": q["origin"], "channel": "youtube"})
    for o in outliers:
        if o.id in used_outliers:
            continue
        ev = [{"kind": "competitor_winner", "text": o.video_title, "url": o.video_url, "handle": o.profile_handle, "multiplier": o.outlier_multiplier, "views": o.views_24h}]
        src = "live" if "[source:live]" in (o.format_notes or "") else "sample"
        candidates.append({"topic": _topic_title(f"Our take: {o.video_title}"), "q": 0, "c": float(o.outlier_multiplier), "ev": ev, "kw": keywords(o.video_title), "origin": src, "channel": o.platform if o.platform in ("youtube", "tiktok", "instagram") else "youtube"})

    for c in candidates:
        kd, kmode = keyword_demand(c["topic"], corpus)
        c["k"] = kd
        c["kmode"] = kmode
        c["ev"].append({"kind": "keyword_demand", "text": f"Search demand estimate {kd}/10", "score": kd, "origin": "sample", "mode": kmode})
        comp = min(10.0, c["c"] * 2.0)
        c["bonus"] = _learned_bonus(db, cid, c["kw"])
        c["score"] = round(max(0.0, min(10.0, 0.5 * c["q"] + 0.3 * comp + 0.2 * c["k"] + c["bonus"])), 2)

    # Optional real ranking by the topic_finder helper; practice returns no items, so rules stand.
    ai_mode = "practice"
    if candidates:
        out, ai_mode, w = HelperRunner(db, cid).run_with_meta(
            "topic_finder",
            {"title": "Rank these content topics", "candidates": [{"topic": c["topic"], "evidence": [e["text"] for e in c["ev"]][:4]} for c in candidates][:30]},
            prefer_real=prefer_real,
        )
        warnings += w
        ai_scores = {str(i.get("topic", "")).strip().lower(): i.get("score") for i in out.get("items") or [] if isinstance(i, dict)}
        if ai_scores:
            for c in candidates:
                s = ai_scores.get(c["topic"].lower())
                if isinstance(s, (int, float)):
                    c["score"] = round((c["score"] + float(s)) / 2, 2)
        else:
            ai_mode = "practice" if ai_mode != "real" else "real"

    candidates.sort(key=lambda c: c["score"], reverse=True)
    top = candidates[:limit]

    # Replace this week's unpicked *practice/sample* suggestions; preserve picked/used AND live Tavily trends.
    existing = db.scalars(scoped_select(ContentTrend, cid)).all()
    keep_titles = set()
    for t in existing:
        md = t.metadata_json or {}
        if md.get("week") == week and md.get("status", "suggested") == "suggested" and md.get("origin") != "live":
            db.delete(t)
        elif md.get("week") == week:
            keep_titles.add(t.topic.lower())
    db.flush()
    rows: list[ContentTrend] = []
    for c in top:
        if c["topic"].lower() in keep_titles:
            continue
        first_url = next((e.get("url", "") for e in c["ev"] if e.get("url")), "")
        row = ContentTrend(
            entity_id=cid, channel=c["channel"], topic=c["topic"][:256], outlier_score=c["score"], source_url=first_url[:1024],
            metadata_json={"status": "suggested", "week": week, "evidence": c["ev"], "origin": c["origin"], "ai_mode": ai_mode, "keyword_mode": c["kmode"], "learned_bonus": c["bonus"], "performance": []},
        )
        db.add(row)
        rows.append(row)
    db.flush()
    summary = f"Ranked {len(candidates)} topic idea(s) for {week}; kept the top {len(rows)}."
    finish_run(run, counts={"found": len(candidates), "qualified": len(rows)}, warnings=warnings, summary=summary)
    return {"week": week, "topics": list_topics(db, cid, week=week), "summary": summary, "warnings": warnings, "ai_mode": ai_mode}


def list_topics(db: Session, client_id: str, *, week: str | None = None, status: str | None = None) -> list[dict[str, Any]]:
    cid = require_client_id(client_id)
    out = []
    for t in db.scalars(scoped_select(ContentTrend, cid).order_by(ContentTrend.outlier_score.desc(), ContentTrend.id)).all():
        d = topic_dict(t)
        if week and d["week"] != week:
            continue
        if status and d["status"] != status:
            continue
        out.append(d)
    return out


def _set_status(t: ContentTrend, status: str) -> None:
    md = dict(t.metadata_json or {})
    md["status"] = status
    t.metadata_json = md


def pick_topics(db: Session, client_id: str, topic_ids: list[int]) -> list[dict[str, Any]]:
    cid = require_client_id(client_id)
    picked = []
    for tid in topic_ids:
        t = verify_client_record(db, ContentTrend, int(tid), cid)
        if t is None:
            raise KeyError(f"Topic {tid} not found.")
        _set_status(t, "picked")
        picked.append(t)
    db.flush()
    return [topic_dict(t) for t in picked]


def auto_pick_top(db: Session, client_id: str, n: int = 3, *, now=None) -> list[dict[str, Any]]:
    cid = require_client_id(client_id)
    week = week_label(now)
    open_rows = [t for t in list_topics(db, cid, week=week) if t["status"] == "suggested"]
    return pick_topics(db, cid, [t["id"] for t in open_rows[:n]])


def skip_topic(db: Session, client_id: str, topic_id: int) -> dict[str, Any]:
    t = verify_client_record(db, ContentTrend, topic_id, require_client_id(client_id))
    if t is None:
        raise KeyError("Topic not found.")
    _set_status(t, "skipped")
    db.flush()
    return topic_dict(t)


def get_topic(db: Session, client_id: str, topic_id: int) -> ContentTrend:
    t = verify_client_record(db, ContentTrend, topic_id, require_client_id(client_id))
    if t is None:
        raise KeyError("Topic not found.")
    return t


def note_on_topic(t: ContentTrend, key: str, value: Any, *, append: bool = True) -> None:
    md = dict(t.metadata_json or {})
    if append:
        md[key] = list(md.get(key) or []) + [value]
    else:
        md[key] = value
    t.metadata_json = md


def add_topic(db: Session, client_id: str, title: str, *, channel: str = "youtube", note: str = "", score: float = 7.0) -> dict[str, Any]:
    """Create a manual topic entry for this week and mark it picked."""
    cid = require_client_id(client_id)
    cleaned = _topic_title(title)
    if not cleaned:
        raise ValueError("Write a topic title first.")
    week = week_label()
    evidence: list[dict[str, Any]] = [{"kind": "operator_note", "text": clean_copy(note) or cleaned, "origin": "manual"}]
    row = ContentTrend(
        entity_id=cid,
        channel=(channel or "youtube").lower().strip()[:32],
        topic=cleaned[:256],
        outlier_score=round(max(0.0, min(10.0, float(score))), 2),
        source_url="",
        metadata_json={
            "status": "picked",
            "week": week,
            "evidence": evidence,
            "origin": "manual",
            "ai_mode": "none",
            "keyword_mode": "manual",
            "learned_bonus": 0.0,
            "performance": [],
        },
    )
    db.add(row)
    db.flush()
    return topic_dict(row)


def _trend_row(cid: str, week: str, *, topic: str, channel: str, score: float, url: str, evidence_text: str,
               origin: str, ai_mode: str, keyword_mode: str) -> ContentTrend:
    return ContentTrend(
        entity_id=cid,
        channel=channel,
        topic=topic[:256],
        outlier_score=score,
        source_url=url[:1024],
        metadata_json={
            "status": "suggested",
            "week": week,
            "evidence": [{"kind": "keyword_demand" if origin == "live" else "operator_note", "text": evidence_text[:240], "url": url, "origin": origin}],
            "origin": origin,
            "ai_mode": ai_mode,
            "keyword_mode": keyword_mode,
            "learned_bonus": 0.0,
            "performance": [],
        },
    )


def _host_platform(url: str) -> str:
    if "youtube.com" in url:
        return "youtube"
    if "x.com" in url or "twitter.com" in url:
        return "x"
    if "instagram.com" in url:
        return "instagram"
    if "facebook.com" in url:
        return "facebook"
    return "linkedin"


def discover_trending_topics(
    db: Session,
    client_id: str,
    *,
    niche: str = "",
    limit: int = 6,
    prefer_real: bool = True,
) -> dict[str, Any]:
    """Find live trending topics for this client and save them as this week's suggested topics.

    Web search (Tavily/Brave) finds what is being discussed; the trend_angles helper turns those
    results into post ideas this client can speak to. Every fallback says so in `warnings`.
    """
    from pillars.communities.communities.search import resolve_backend, search_real
    from pillars.communities.communities.watchlists import SearchQuery
    from pillars.content.studio.common import client_brief

    cid = require_client_id(client_id)
    week = week_label()
    brief = client_brief(cid)
    raw_niche = (niche or "").strip()
    if raw_niche:
        queries = [f"{raw_niche} trends challenges discussions"]
    else:
        queries = [f"{s} challenges trends" for s in brief["services"][:2]] or [f"{brief['tagline'] or brief['brand']} trends"]

    existing_titles = {
        t.topic.strip().lower()
        for t in db.scalars(scoped_select(ContentTrend, cid)).all()
        if (t.metadata_json or {}).get("week") == week
    }

    warnings: list[str] = []
    added: list[dict[str, Any]] = []
    mode = "practice"
    backend = resolve_backend(db, cid) if prefer_real else None

    def _add(row: ContentTrend) -> bool:
        if not row.topic or len(row.topic) < 12 or row.topic.lower() in existing_titles:
            return False
        existing_titles.add(row.topic.lower())
        db.add(row)
        db.flush()
        added.append(topic_dict(row))
        return len(added) >= limit

    if backend and backend.mode == "real":
        mode = "real"
        hits: list[Any] = []
        seen_urls: set[str] = set()
        for q_text in queries:
            found, w = search_real(backend, SearchQuery(q=q_text, keyword=q_text, sites=[], freshness_days=30), limit=max(8, limit * 2))
            warnings.extend(w)
            for h in found:
                if h.url not in seen_urls:
                    seen_urls.add(h.url)
                    hits.append(h)
        hits = hits[:16]
        if not hits:
            warnings.append("Web search returned no results for this niche; try a broader niche.")
        angles: list[dict[str, Any]] = []
        ai_mode = "none"
        if hits:
            out, ai_mode, w = HelperRunner(db, cid).run_with_meta(
                "trend_angles",
                {
                    "title": raw_niche or ", ".join(brief["services"][:2]) or brief["brand"],
                    "niche": raw_niche or ", ".join(brief["services"][:2]),
                    "limit": limit,
                    "results": [{"n": i, "title": h.title, "snippet": (h.snippet or "")[:300], "url": h.url} for i, h in enumerate(hits)],
                },
                prefer_real=prefer_real,
            )
            warnings.extend(w)
            if ai_mode == "real":
                angles = [a for a in (out.get("items") or []) if isinstance(a, dict) and str(a.get("topic") or "").strip()]
                if not angles:
                    warnings.append("AI found no usable angles in the search results; showing the raw result titles.")
        full = False
        for a in angles:
            idx = int(a.get("source_index") or 0)
            h = hits[idx] if 0 <= idx < len(hits) else hits[0]
            plat = str(a.get("platform") or "").lower().strip()
            full = _add(_trend_row(
                cid, week, topic=_topic_title(clean_copy(str(a["topic"]))), channel=plat if plat in ("linkedin", "x", "instagram", "facebook", "youtube") else _host_platform(h.url),
                score=8.6, url=h.url, evidence_text=clean_copy(str(a.get("why_now") or h.snippet or h.title)),
                origin="live", ai_mode="real", keyword_mode=f"live ({backend.detail}) + AI angle",
            ))
            if full:
                break
        if not angles:
            for h in hits:
                title = _topic_title(re.sub(r"\s*[-|].*$", "", h.title or "").strip() or (h.snippet or "")[:120])
                full = _add(_trend_row(
                    cid, week, topic=title, channel=_host_platform(h.url), score=8.2, url=h.url,
                    evidence_text=clean_copy(h.snippet or h.title), origin="live", ai_mode="none", keyword_mode=f"live ({backend.detail})",
                ))
                if full:
                    break
    else:
        warnings.append("Web search is not connected, so these topics come from your Business Profile, not the live web. Add a Tavily key in Settings > Connections.")
        seeds = [f"What slows down {p.rstrip('.').lower()}" for p in brief["pains"][:3]]
        seeds += [f"What to check before buying {s}" for s in brief["services"][:3]]
        for seed in (seeds or [f"How {brief['brand']} keeps delivery on track"]):
            if _add(_trend_row(
                cid, week, topic=_topic_title(seed), channel="linkedin", score=7.4, url="",
                evidence_text="From your Business Profile (connect web search for live trends)", origin="sample",
                ai_mode="none", keyword_mode="profile",
            )):
                break

    return {
        "week": week,
        "mode": mode,
        "added_count": len(added),
        "added": added,
        "topics": list_topics(db, cid, week=week),
        "warnings": warnings,
    }
