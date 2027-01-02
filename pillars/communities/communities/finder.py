"""Finder: watchlist queries -> web search -> dedupe -> freshness -> Find -> score -> draft -> Inbox.

* Real search only when the search_api connection is real and healthy; otherwise practice fixtures.
* Daily search budget per client (counts queries, practice included, so behaviour is identical);
  when the cap is hit the run stops and a warning + alert is raised once per day.
* Dedupe by canonical URL / platform thread id, within the run and against stored Finds.
* Platform label comes from the URL's domain only; it is never relabelled.
"""

from __future__ import annotations

import time
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.ai.runner import HelperRunner
from core.db.models import AlertRecord, FindRecord, RunRecord
from core.models.scope import require_client_id, scoped_select
from core.workflow.engine import WorkflowEngine
from pillars.communities.communities.common import (
    FINDER_RUN,
    PILLAR,
    WORKFLOW,
    as_utc,
    day_start,
    iso,
    utcnow,
)
from pillars.communities.communities.replies import draft_for_opportunity
from pillars.communities.communities.scoring import apply_score, min_score_for, score_thread
from pillars.communities.communities.search import resolve_backend, run_search
from pillars.communities.communities.urls import canonicalize
from pillars.communities.communities.watchlists import (
    build_client_queries,
    get_settings,
    list_watchlists,
)



UNDATED_SKIP_PLATFORMS: frozenset[str] = frozenset({"quora", "linkedin"})


def _is_quota_error(warning: str) -> bool:
    """A paid search provider (Tavily / Brave) refused for quota or rate limits. Reddit RSS
    hiccups don't count: other sites can still be searched."""
    low = warning.lower()
    return "search failed" in low and any(code in low for code in ("429", "432", "433", "quota", "rate limit", "too many requests"))

def queries_used_today(db: Session, client_id: str, now: datetime | None = None) -> int:
    start = day_start(now)
    runs = db.scalars(
        scoped_select(RunRecord, client_id, RunRecord.workflow == FINDER_RUN, RunRecord.started_at >= start)
    ).all()
    return sum(int((r.counts_json or {}).get("queries", 0) or 0) for r in runs)


def budget_status(db: Session, client_id: str, now: datetime | None = None) -> dict[str, Any]:
    cap = int(get_settings(db, client_id).get("daily_query_budget", 40))
    used = queries_used_today(db, client_id, now)
    return {"cap": cap, "used": used, "remaining": max(0, cap - used), "reached": used >= cap}


def _budget_alert_once(db: Session, client_id: str, message: str, now: datetime | None) -> None:
    from core.workflow.accuracy import raise_alert

    already = db.scalars(
        select(AlertRecord.id).where(
            AlertRecord.client_id == client_id,
            AlertRecord.kind == "cost_cap",
            AlertRecord.message.like("Communities search budget%"),
            AlertRecord.created_at >= day_start(now),
        )
    ).first()
    if already is None:
        raise_alert(db, client_id=client_id, kind="cost_cap", message=message, severity="warning")


def _existing_find(db: Session, client_id: str, platform: str, key: str) -> FindRecord | None:
    return db.scalars(scoped_select(FindRecord, client_id, FindRecord.platform == platform, FindRecord.external_id == key)).first()


def run_finder(
    db: Session,
    client_id: str,
    *,
    trigger: str = "button",
    now: datetime | None = None,
    max_queries: int | None = None,
    prefer_real_ai: bool = True,
    auto_draft: bool = True,
) -> dict[str, Any]:
    cid = require_client_id(client_id)
    cur = as_utc(now) or utcnow()
    started = time.perf_counter()
    settings = get_settings(db, cid)
    counts: dict[str, Any] = {
        "queries": 0, "results": 0, "new_finds": 0, "duplicates": 0, "too_old": 0, "negative_filtered": 0,
        "qualified": 0, "skipped": 0, "traps": 0, "drafted": 0, "age_unknown": 0,
    }
    warnings: list[str] = []

    def finish(status: str, summary: str, mode: str = "practice") -> dict[str, Any]:
        b = budget_status(db, cid, cur)
        counts.update({"budget_used": b["used"] + counts["queries"], "budget_cap": b["cap"], "mode": mode})
        run = RunRecord(client_id=cid, workflow=FINDER_RUN, trigger=trigger, counts_json=dict(counts), warnings_json=warnings, status=status, summary=summary, duration_ms=int((time.perf_counter() - started) * 1000), started_at=cur, finished_at=utcnow())
        db.add(run)
        db.flush()
        return {"run_id": run.id, "status": status, "summary": summary, "counts": counts, "warnings": warnings, "mode": mode}

    try:
        from core.workflow.accuracy import is_workflow_paused

        if is_workflow_paused(db, cid, WORKFLOW):
            warnings.append("Communities is paused. Resume it to search again.")
            return finish("skipped", "Paused; nothing searched.")
    except Exception:  # noqa: BLE001
        pass

    if not list_watchlists(db, cid, active_only=True):
        warnings.append("No active watchlists. Add a watchlist (keywords per service) so the Finder knows what to search for.")
        return finish("skipped", "No watchlists yet.")

    budget = budget_status(db, cid, cur)
    remaining = budget["remaining"]
    if max_queries is not None:
        remaining = min(remaining, max(0, int(max_queries)))
    if budget["reached"]:
        msg = f"Communities search budget reached ({budget['used']}/{budget['cap']} queries today). Next search runs tomorrow; raise the budget in Watchlists settings if needed."
        warnings.append(msg)
        _budget_alert_once(db, cid, msg, cur)
        return finish("skipped", "Daily search budget reached.")

    backend = resolve_backend(db, cid)
    if backend.mode == "practice":
        warnings.append("Practice mode: results are recorded sample threads, not live search. Connect the Search API (Brave or Tavily) for live threads.")
    queries = build_client_queries(db, cid)
    freshness_default = int(settings.get("freshness_days", 7))
    limit = int(settings.get("max_results_per_query", 10))
    max_drafts = int(settings.get("max_drafts_per_run", 12))
    min_score = min_score_for(db, cid)
    engine = WorkflowEngine(db, cid)
    runner = HelperRunner(db, cid)
    seen: set[str] = set()
    to_draft: list[int] = []
    budget_cut = False

    sent_searches: set[tuple[str, tuple[str, ...]]] = set()
    for q in queries:
        if counts["queries"] >= remaining:
            budget_cut = True
            break
        # Tavily gets only the keyword (no quoted variants), so the "looking for" / "recommend"
        # variants of one keyword would repeat the identical paid search. Send each search once.
        search_text = (q.q if backend.brave_key else (q.keyword or q.q)).strip().lower()
        search_key = (search_text, tuple(sorted(q.sites or [])))
        if search_key in sent_searches:
            continue
        sent_searches.add(search_key)
        counts["queries"] += 1
        hits, q_warnings = run_search(backend, q, limit=limit, now=cur)
        warnings.extend(w for w in q_warnings if w not in warnings)
        if not hits and any(_is_quota_error(w) for w in q_warnings):
            # The provider refused (quota / rate limit): stop instead of burning the rest of the
            # daily budget on queries that will all fail, and don't count the refused one.
            counts["queries"] -= 1
            warnings.append("Search provider limit reached (quota or rate limit); stopped this run early. Try again later.")
            break
        counts["results"] += len(hits)
        for hit in hits:
            canon = canonicalize(hit.url)
            if not canon.url or canon.dedupe_key in seen:
                counts["duplicates"] += 1
                continue
            seen.add(canon.dedupe_key)
            text_low = f"{hit.title}\n{hit.snippet}".lower()
            if any(n.lower() in text_low for n in q.negative_keywords):
                counts["negative_filtered"] += 1
                continue
            fresh_days = int(q.freshness_days or freshness_default)
            age_hours: float | None = None
            if hit.published_at is not None:
                age_hours = round(max(0.0, (cur - hit.published_at).total_seconds() / 3600), 1)
                if age_hours > fresh_days * 24:
                    counts["too_old"] += 1
                    continue
            elif canon.platform in UNDATED_SKIP_PLATFORMS:
                # Tavily rarely dates Quora/LinkedIn pages, and undated ones are often years old.
                counts["too_old"] += 1
                continue
            else:
                counts["age_unknown"] += 1
            if _existing_find(db, cid, canon.platform, canon.dedupe_key) is not None:
                counts["duplicates"] += 1
                continue
            find, created = engine.ingest_find(
                pillar=PILLAR,
                platform=canon.platform,
                external_id=canon.dedupe_key,
                url=canon.url,
                title=hit.title,
                body=hit.snippet,
                origin=hit.origin,
                source_id=q.watchlist_id,
                raw_json={
                    "platform_label": canon.platform_label,
                    "community": canon.community,
                    "original_url": hit.url,
                    "published_at": iso(hit.published_at),
                    "age_hours": age_hours,
                    "age_known": hit.published_at is not None,
                    "query": q.q,
                    "keyword": q.keyword,
                    "watchlist_id": q.watchlist_id,
                    "watchlist": q.watchlist_name,
                    "service": q.service,
                    "engine": hit.engine,
                    **({"sample_data": True, "fixture_id": hit.raw.get("fixture_id")} if hit.origin == "sample" else {}),
                },
            )
            if not created:
                counts["duplicates"] += 1
                continue
            counts["new_finds"] += 1
            result = score_thread(
                db, cid, title=find.title, body=find.body, platform=find.platform, community=canon.community,
                url=find.url, age_hours=age_hours, find_id=find.id, prefer_real=prefer_real_ai, runner=runner,
            )
            for w in result.warnings:
                if w not in warnings:
                    warnings.append(w)
            opp = apply_score(db, engine, find, result, min_score=min_score)
            if result.trap:
                counts["traps"] += 1
            if opp.status == "qualified":
                counts["qualified"] += 1
                to_draft.append(opp.id)
            else:
                counts["skipped"] += 1

    if budget_cut:
        msg = f"Communities search budget reached after {counts['queries']} queries ({budget['used'] + counts['queries']}/{budget['cap']} today). Remaining queries wait for tomorrow."
        warnings.append(msg)
        _budget_alert_once(db, cid, msg, cur)

    if auto_draft:
        for opp_id in sorted(to_draft, key=lambda i: i)[:max_drafts]:
            try:
                draft_for_opportunity(db, cid, opp_id, prefer_real=prefer_real_ai, runner=runner)
                counts["drafted"] += 1
            except Exception as exc:  # noqa: BLE001
                warnings.append(f"Draft failed for thread {opp_id}: {str(exc)[:100]}")
        if len(to_draft) > max_drafts:
            warnings.append(f"{len(to_draft) - max_drafts} qualified threads wait for a draft (limit {max_drafts} per run). Use 'Draft reply' on them.")

    for wl in list_watchlists(db, cid, active_only=True):
        wl.last_run_at = cur
    summary = (
        f"{counts['queries']} searches, {counts['new_finds']} new threads, {counts['qualified']} worth answering, "
        f"{counts['drafted']} replies drafted."
    )
    return finish("completed", summary, backend.mode)


def latest_runs(db: Session, client_id: str, limit: int = 10) -> list[dict[str, Any]]:
    rows = db.scalars(
        scoped_select(RunRecord, client_id, RunRecord.workflow == FINDER_RUN).order_by(RunRecord.id.desc()).limit(limit)
    ).all()
    return [
        {"id": r.id, "trigger": r.trigger, "status": r.status, "summary": r.summary, "counts": r.counts_json or {}, "warnings": r.warnings_json or [], "started_at": iso(r.started_at)}
        for r in rows
    ]
