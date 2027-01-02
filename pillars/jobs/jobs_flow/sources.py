"""Job sources: Freelancer.com API, the Upwork API, public job boards, and alert emails (Gmail).

Scanned sources are listed in ``SCAN_SOURCES``; each is switched on or off in Jobs settings (``sources``)
and is Real only when its Connections row is Real AND passed a live check, else it uses practice samples.

* Freelancer: project search works without a token (public search, no client details); with
  ``FREELANCER_OAUTH_TOKEN`` it adds client country, payment status and hire history. We call the search
  here (not ``FreelancerRealConnector.fetch``) because scoring needs the budget, job type and client details.
* Upwork API: only with an approved key (``upwork_api`` connection); otherwise Upwork comes from alert emails.
* Job boards (Remotive, HN "Who is hiring"): free public feeds; every item says "Job board", never "Upwork".
  With ``job_board_contract_only`` (default on) full-time and internship roles are dropped before scoring.
* Alert emails (Upwork, Fiverr, PeoplePerHour, Contra, Wellfound): no scraping.
  ``ingest_alert_messages(db, client_id, messages)`` takes Gmail message dicts (wired by the Gmail ingest
  job) and parses them with ``pillars.jobs.email_alerts``.
* Dedupe by (platform, external_id) through ``WorkflowEngine.ingest_find``.
"""

from __future__ import annotations

import re

import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy.orm import Session

from core.ai.runner import HelperRunner
from core.db.models import FindRecord, RunRecord
from core.models.scope import require_client_id, scoped_select
from core.workflow.engine import WorkflowEngine
from pillars.jobs.jobs_flow.common import (
    ALERT_RUN,
    PILLAR,
    SCAN_RUN,
    WORKFLOW,
    as_utc,
    get_settings,
    iso,
    platform_label,
    utcnow,
)
from pillars.jobs.jobs_flow.money import fmt_money, job_currency
from pillars.jobs.jobs_flow.scoring import apply_score, score_job

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"
JOBS_FIXTURE = FIXTURES_DIR / "practice_jobs.jsonl"
ALERTS_FIXTURE = FIXTURES_DIR / "practice_alert_emails.json"

# Tests monkeypatch this to block real HTTP.
HttpClient = httpx.Client


@dataclass
class FreelancerBackend:
    mode: str  # real | practice
    token: str = ""
    detail: str = ""


def resolve_freelancer(db: Session, client_id: str) -> FreelancerBackend:
    try:
        from core.connectors.factory import resolve_connector
        from core.connectors.real import FreelancerRealConnector

        conn = resolve_connector(db, client_id, "freelancer")
        if isinstance(conn, FreelancerRealConnector):
            if conn.token:
                return FreelancerBackend(mode="real", token=conn.token, detail="Freelancer.com API (live)")
            return FreelancerBackend(
                mode="real", detail="Freelancer.com public search (live). Add a token to see client country, payment status and hires.",
            )
        return FreelancerBackend(mode="practice", detail="Freelancer.com is in Practice; using recorded practice jobs. Switch it to Real in Connections (no token needed).")
    except Exception as exc:  # noqa: BLE001
        return FreelancerBackend(mode="practice", detail=f"Freelancer check failed ({str(exc)[:80]}); using practice jobs.")


def _load_fixture_jobs(client_id: str, platforms: tuple[str, ...]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    if not JOBS_FIXTURE.exists():
        return rows
    for line in JOBS_FIXTURE.read_text(encoding="utf-8").splitlines():
        if line.strip():
            r = json.loads(line)
            if r.get("target_client") in (client_id, "both") and r.get("platform") in platforms:
                rows.append({**r, "origin": "sample", "source": "practice_fixture"})
    return rows


def default_queries(client_id: str) -> list[str]:
    try:
        from core.knowledge_base import KnowledgeBase, is_placeholder_text

        prof = KnowledgeBase().get_entity(client_id)
        out: list[str] = []
        for svc in prof.service_lines:
            kws = [k for k in svc.keywords if k and not is_placeholder_text(k)]
            if kws:
                out.append(" ".join(kws[:2]))
        return out[:6] or ["website maintenance"]
    except Exception:  # noqa: BLE001
        return ["website maintenance"]


def _freelancer_live(backend: FreelancerBackend, query: str, limit: int) -> list[dict[str, Any]]:
    headers = {"freelancer-oauth-v1": backend.token} if backend.token else {}
    params = {
        "query": query, "limit": min(50, limit), "compact": "true", "full_description": "true", "job_details": "true",
        "user_details": "true", "user_country_details": "true", "user_status": "true", "user_employer_reputation": "true",
    }
    with HttpClient(timeout=15.0, headers=headers) as client:
        resp = client.get("https://www.freelancer.com/api/projects/0.1/projects/active/", params=params)
        resp.raise_for_status()
        result = (resp.json() or {}).get("result", {}) or {}
    users = result.get("users") or {}
    out: list[dict[str, Any]] = []
    for proj in (result.get("projects") or [])[:limit]:
        owner = users.get(str(proj.get("owner_id"))) or users.get(proj.get("owner_id")) or {}
        country = ((owner.get("location") or {}).get("country") or {}).get("name") or ""
        status = owner.get("status") or {}
        rep = ((owner.get("employer_reputation") or {}).get("entire_history") or {})
        budget = proj.get("budget") or {}
        seo = proj.get("seo_url") or ""
        ptype = str(proj.get("type") or "").lower()
        out.append({
            "external_id": f"fl-{proj.get('id')}",
            "platform": "freelancer",
            "title": proj.get("title") or "Freelancer project",
            "body": proj.get("description") or proj.get("preview_description") or "",
            "url": f"https://www.freelancer.com/projects/{seo}" if seo else "",
            "budget_min": budget.get("minimum"),
            "budget_max": budget.get("maximum"),
            "budget_type": "hourly" if ptype == "hourly" else "fixed",
            "currency": ((proj.get("currency") or {}).get("code") or "USD"),
            "client_region": country,
            "client_payment_verified": status.get("payment_verified") if status else None,
            "client_hires": int(rep.get("complete") or 0) if rep else None,
            "job_type": "contract",
            "posted_at": iso(datetime.fromtimestamp(int(proj["time_submitted"]), tz=utcnow().tzinfo)) if proj.get("time_submitted") else None,
            "bid_count": (proj.get("bid_stats") or {}).get("bid_count"),
            "origin": "live",
            "source": "freelancer_api",
        })
    return out


# Short tech words that matter even though they are 2 letters long.
_SHORT_KEYWORDS = frozenset({"ui", "ux", "js", "ai", "qa", "ml", "go", "ar", "vr"})
# Words too generic to prove a listing is about the query on their own.
_GENERIC_WORDS = frozenset({"website", "web", "site", "store", "app", "apps", "help", "need", "work", "project", "developer", "expert"})


def keyword_pattern(query: str) -> re.Pattern[str] | None:
    """Whole-word regex for the specific words in a search query (None = no filter).

    Word boundaries stop "app" matching "whatsapp" and "shop" matching "photoshop"; generic
    words like "website" are dropped unless nothing specific is left.
    """
    words = [w for w in re.findall(r"[a-z0-9][a-z0-9.+#-]*", (query or "").lower()) if len(w) > 2 or w in _SHORT_KEYWORDS]
    specific = [w for w in words if w not in _GENERIC_WORDS] or words
    if not specific:
        return None
    alts = "|".join(re.escape(w).replace(r"\.", r"\.?") for w in specific)  # next.js also matches nextjs
    return re.compile(rf"(?<![a-z0-9])(?:{alts})(?![a-z0-9])", re.IGNORECASE)

def fetch_freelancer(db: Session, client_id: str) -> tuple[list[dict[str, Any]], str, list[str]]:
    backend = resolve_freelancer(db, client_id)
    if backend.mode == "practice":
        return _load_fixture_jobs(client_id, ("freelancer",)), "practice", [backend.detail]
    settings = get_settings(db, client_id)
    queries = list(settings.get("freelancer_queries") or []) or default_queries(client_id)
    limit = int(settings.get("freelancer_limit", 20))
    jobs: list[dict[str, Any]] = []
    warnings: list[str] = [] if backend.token else [backend.detail]
    for q in queries:
        try:
            pattern = keyword_pattern(q)
            for item in _freelancer_live(backend, q, min(limit, 8)):
                hay = f"{item.get('title', '')} {item.get('body', '')}"
                if pattern is None or pattern.search(hay):
                    jobs.append(item)
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"Freelancer search failed for '{q}': {str(exc)[:120]}")
    return jobs, "real", warnings


def connector_if_real(db: Session, client_id: str, service: str, cls_name: str) -> Any:
    """The Real connector when this service is Real and passed its live check, else ``None``."""
    try:
        from core.connectors import real as real_mod
        from core.connectors.factory import resolve_connector

        conn = resolve_connector(db, client_id, service)
        return conn if isinstance(conn, getattr(real_mod, cls_name)) else None
    except Exception:  # noqa: BLE001
        return None


def fetch_job_boards(db: Session, client_id: str) -> tuple[list[dict[str, Any]], str, list[str]]:
    """Remotive + HN "Who is hiring" when the ``job_boards`` connection is Real; practice samples otherwise."""
    from pillars.jobs.jobs_flow import feeds

    if connector_if_real(db, client_id, "job_boards", "JobBoardsRealConnector") is None:
        rows = _load_fixture_jobs(client_id, ("job_board",))
        return rows, "practice", ["Job boards: practice samples. Switch 'Public job boards' to Real in Connections for live Remotive and HN jobs (no account needed)."]
    settings = get_settings(db, client_id)
    queries = list(settings.get("freelancer_queries") or []) or default_queries(client_id)
    limit = int(settings.get("job_board_limit", 30))
    contract_only = bool(settings.get("job_board_contract_only", True))
    jobs: list[dict[str, Any]] = []
    warnings: list[str] = []
    fetchers: list[tuple[str, Callable[..., list[dict[str, Any]]]]] = [
        ("Remotive", feeds.fetch_remotive_live),
        ("HN Who is hiring", feeds.fetch_hn_live),
        ("JobSpy (Indeed)", lambda qs, lim: feeds.fetch_jobspy_live(qs, lim, contract_only=contract_only)),
    ]
    for name, fn in fetchers:
        try:
            jobs.extend(fn(queries, limit))
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"{name} failed: {str(exc)[:120]}")
    if contract_only:
        kept = [j for j in jobs if str(j.get("job_type") or "") in feeds.TAKEABLE_TYPES]
        dropped = len(jobs) - len(kept)
        if dropped:
            warnings.append(f"Job boards: {dropped} full-time or internship roles left out (contract-only is on in Jobs settings).")
        jobs = kept
    return jobs, "real", warnings


def fetch_upwork_api(db: Session, client_id: str) -> tuple[list[dict[str, Any]], str, list[str]]:
    """Upwork job search through the approved API. Off (no practice samples) until the key is approved and live."""
    from pillars.jobs.jobs_flow import feeds

    conn = connector_if_real(db, client_id, "upwork_api", "UpworkApiRealConnector")
    if conn is None or not getattr(conn, "token", ""):
        return [], "off", []
    settings = get_settings(db, client_id)
    queries = list(settings.get("upwork_queries") or settings.get("freelancer_queries") or []) or default_queries(client_id)
    limit = int(settings.get("upwork_limit", 20))
    jobs: list[dict[str, Any]] = []
    warnings: list[str] = []
    for q in queries:
        try:
            jobs.extend(feeds.fetch_upwork_api_live(conn.token, q, limit))
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"Upwork API search failed for '{q}': {str(exc)[:160]}")
    return jobs, "real", warnings


@dataclass(frozen=True)
class ScanSource:
    """A job source the 30-minute scan pulls from. Add a source = add one entry to ``SCAN_SOURCES``."""

    key: str  # Jobs settings ``sources`` key
    counts_key: str  # run counts: ``<counts_key>_mode`` and ``<counts_key>_found``
    label: str
    fetch: Callable[[Session, str], tuple[list[dict[str, Any]], str, list[str]]]


SCAN_SOURCES: tuple[ScanSource, ...] = (
    ScanSource("freelancer", "freelancer", "Freelancer.com", lambda db, cid: fetch_freelancer(db, cid)),
    ScanSource("job_boards", "job_board", "Job boards (Remotive, HN)", lambda db, cid: fetch_job_boards(db, cid)),
    ScanSource("upwork_api", "upwork_api", "Upwork API", lambda db, cid: fetch_upwork_api(db, cid)),
)


# ---------------------------------------------------------------- ingest + score


def _existing(db: Session, client_id: str, platform: str, external_id: str) -> FindRecord | None:
    return db.scalars(scoped_select(FindRecord, client_id, FindRecord.platform == platform, FindRecord.external_id == external_id)).first()


def ingest_jobs(
    db: Session,
    client_id: str,
    jobs: list[dict[str, Any]],
    *,
    prefer_real_ai: bool = True,
    auto_draft: bool = True,
    counts: dict[str, Any] | None = None,
    warnings: list[str] | None = None,
) -> dict[str, Any]:
    """Save, dedupe, score and (for qualified jobs) draft. Shared by every source."""
    cid = require_client_id(client_id)
    counts = counts if counts is not None else {}
    warnings = warnings if warnings is not None else []
    for k in ("received", "new_finds", "duplicates", "qualified", "skipped", "traps", "drafted"):
        counts.setdefault(k, 0)
    settings = get_settings(db, cid)
    min_score = int(settings.get("min_score", 7))
    max_drafts = int(settings.get("max_drafts_per_run", 5))
    max_new = int(settings.get("max_new_per_scan", 20))
    engine = WorkflowEngine(db, cid)
    runner = HelperRunner(db, cid)
    seen: set[tuple[str, str]] = set()
    to_draft: list[int] = []
    for job in jobs:
        if counts["new_finds"] >= max_new:
            break
        counts["received"] += 1
        platform = str(job.get("platform") or "job_board").lower()
        ext = str(job.get("external_id") or "").strip()
        if not ext or (platform, ext) in seen or _existing(db, cid, platform, ext) is not None:
            counts["duplicates"] += 1
            continue
        seen.add((platform, ext))
        origin = str(job.get("origin") or "live")
        body = str(job.get("body") or job.get("description") or "")
        raw = {
            "platform_label": job.get("platform_label") or platform_label(platform),
            "channel_label": job.get("channel_label") or platform_label(platform),
            "source": job.get("source", ""),
            "budget_label": job.get("budget_label") or _budget_text(job),
            "budget_min": job.get("budget_min"),
            "budget_max": job.get("budget_max"),
            "budget_type": job.get("budget_type", ""),
            "currency": job_currency(job),
            "client_region": job.get("client_region", ""),
            "client_payment_verified": job.get("client_payment_verified"),
            "client_hires": job.get("client_hires"),
            "job_type": job.get("job_type", ""),
            "skills": job.get("skills", []),
            "posted_at": job.get("posted_at"),
            "alert_kind": job.get("alert_kind", ""),
            "bid_count": job.get("bid_count"),
            "parse_confidence": job.get("parse_confidence"),
            "parse_warnings": job.get("warnings", []),
            "gmail_message_id": job.get("gmail_message_id", ""),
        }
        if origin == "sample":
            raw["sample_data"] = True
        find, created = engine.ingest_find(
            pillar=PILLAR, platform=platform, external_id=ext, url=str(job.get("url") or ""),
            title=str(job.get("title") or "(untitled job)"), body=body, origin=origin, raw_json=raw,
        )
        if not created:
            counts["duplicates"] += 1
            continue
        counts["new_finds"] += 1
        result = score_job(db, cid, {**job, "body": body}, find_id=find.id, prefer_real=prefer_real_ai, runner=runner)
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
    if auto_draft and to_draft:
        from pillars.jobs.jobs_flow.proposals import draft_proposal

        for opp_id in to_draft[:max_drafts]:
            try:
                draft_proposal(db, cid, opp_id, prefer_real=prefer_real_ai, runner=runner)
                counts["drafted"] += 1
            except Exception as exc:  # noqa: BLE001
                warnings.append(f"Proposal draft failed for job {opp_id}: {str(exc)[:100]}")
        if len(to_draft) > max_drafts:
            warnings.append(f"{len(to_draft) - max_drafts} good jobs wait for a draft (limit {max_drafts} per run). Use 'Draft proposal' on them.")
    return {"counts": counts, "warnings": warnings}


def _budget_text(job: dict[str, Any]) -> str:
    lo, hi, bt = job.get("budget_min"), job.get("budget_max"), str(job.get("budget_type") or "")
    if not lo and not hi:
        return ""
    cur = job_currency(job)
    rng = f"{fmt_money(lo, cur)}-{fmt_money(hi, cur)}" if lo and hi and lo != hi else fmt_money(hi or lo, cur)
    return f"{'Hourly' if bt == 'hourly' else 'Fixed'}: {rng}"


def _paused(db: Session, cid: str) -> bool:
    try:
        from core.workflow.accuracy import is_workflow_paused

        return is_workflow_paused(db, cid, WORKFLOW)
    except Exception:  # noqa: BLE001
        return False


def _finish(db: Session, cid: str, name: str, trigger: str, counts: dict[str, Any], warnings: list[str], status: str, summary: str, started: float, cur: datetime) -> dict[str, Any]:
    run = RunRecord(
        client_id=cid, workflow=name, trigger=trigger, counts_json=dict(counts), warnings_json=list(warnings), status=status,
        summary=summary, duration_ms=int((time.perf_counter() - started) * 1000), started_at=cur, finished_at=utcnow(),
    )
    db.add(run)
    db.flush()
    return {"run_id": run.id, "status": status, "summary": summary, "counts": counts, "warnings": warnings}


def run_job_scan(
    db: Session,
    client_id: str,
    *,
    trigger: str = "button",
    include_freelancer: bool = True,
    include_job_boards: bool = True,
    sources: list[str] | None = None,
    prefer_real_ai: bool = True,
    auto_draft: bool = True,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Scheduler entry point (every 30 min): every switched-on ``SCAN_SOURCES`` entry -> dedupe -> score -> draft.

    ``sources`` limits the run to those keys; ``include_freelancer`` / ``include_job_boards`` are kept for
    older callers. A source switched off in Jobs settings is skipped and reported as ``off``.
    """
    cid = require_client_id(client_id)
    cur = as_utc(now) or utcnow()
    started = time.perf_counter()
    counts: dict[str, Any] = {f"{src.counts_key}_mode": "off" for src in SCAN_SOURCES}
    warnings: list[str] = []
    if _paused(db, cid):
        warnings.append("Jobs is paused. Resume it to scan again.")
        return _finish(db, cid, SCAN_RUN, trigger, counts, warnings, "skipped", "Paused; nothing scanned.", started, cur)
    enabled = dict(get_settings(db, cid).get("sources") or {})
    wanted = set(sources) if sources is not None else {src.key for src in SCAN_SOURCES}
    if not include_freelancer:
        wanted.discard("freelancer")
    if not include_job_boards:
        wanted.discard("job_boards")
    jobs: list[dict[str, Any]] = []
    for src in SCAN_SOURCES:
        if src.key not in wanted or not enabled.get(src.key, True):
            continue
        found, mode, w = src.fetch(db, cid)
        counts[f"{src.counts_key}_mode"] = mode
        counts[f"{src.counts_key}_found"] = len(found)
        jobs += found
        warnings += w
    ingest_jobs(db, cid, jobs, prefer_real_ai=prefer_real_ai, auto_draft=auto_draft, counts=counts, warnings=warnings)
    summary = f"{counts['new_finds']} new jobs, {counts['qualified']} good fits (score 7+), {counts['traps']} traps filtered, {counts['drafted']} proposals drafted."
    return _finish(db, cid, SCAN_RUN, trigger, counts, warnings, "completed", summary, started, cur)


def _alert_counts() -> dict[str, Any]:
    from pillars.jobs.email_alerts import EMAIL_PLATFORMS

    return {"emails": 0, "job_emails": 0, "ignored_emails": 0, "parsed_jobs": 0, **{k: 0 for k in EMAIL_PLATFORMS}}


def ingest_alert_messages(
    db: Session,
    client_id: str,
    messages: list[Any],
    *,
    origin: str = "live",
    trigger: str = "gmail",
    prefer_real_ai: bool = True,
    auto_draft: bool = True,
) -> dict[str, Any]:
    """Hook for the Gmail ingest job: Upwork / Fiverr alert emails -> Finds (deduped) -> score -> draft.

    ``messages`` are Gmail message dicts (``GmailMessage.as_dict()``: subject, from, text_body, html_body, date, id).
    Non-job emails (payments, proposals viewed, contracts) are ignored and counted.
    """
    from pillars.jobs.email_alerts import parse_gmail_message

    cid = require_client_id(client_id)
    cur = utcnow()
    started = time.perf_counter()
    counts: dict[str, Any] = _alert_counts()
    warnings: list[str] = []
    if _paused(db, cid):
        warnings.append("Jobs is paused. Alert emails were not read.")
        return _finish(db, cid, ALERT_RUN, trigger, counts, warnings, "skipped", "Paused; alerts not read.", started, cur)
    jobs: list[dict[str, Any]] = []
    for msg in messages:
        counts["emails"] += 1
        if isinstance(msg, (bytes, bytearray)):
            from core.integrations.gmail_client import parse_rfc822

            data = parse_rfc822(bytes(msg)).as_dict()
        elif isinstance(msg, str):
            from core.integrations.gmail_client import parse_rfc822

            data = parse_rfc822(msg.encode("utf-8", errors="replace")).as_dict()
        elif hasattr(msg, "as_dict"):
            data = msg.as_dict()
        else:
            raw_dict = dict(msg)
            if raw_dict.get("raw_eml") and not raw_dict.get("subject") and not raw_dict.get("text_body") and not raw_dict.get("html_body"):
                from core.integrations.gmail_client import parse_rfc822

                raw_val = raw_dict["raw_eml"]
                raw_bytes = bytes(raw_val) if isinstance(raw_val, (bytes, bytearray)) else str(raw_val).encode("utf-8", errors="replace")
                data = parse_rfc822(raw_bytes, message_id=str(raw_dict.get("id", ""))).as_dict()
            else:
                data = raw_dict
        try:
            parsed = parse_gmail_message(data)
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"Could not read email '{str(data.get('subject', ''))[:60]}': {str(exc)[:80]}")
            continue
        warnings += [w for w in parsed.warnings if w not in warnings]
        if parsed.kind == "not_a_job_alert" or not parsed.jobs:
            counts["ignored_emails"] += 1
            continue
        counts["job_emails"] += 1
        for job in parsed.jobs:
            counts["parsed_jobs"] += 1
            counts[job["platform"]] = counts.get(job["platform"], 0) + 1
            jobs.append({
                **job,
                "body": job.get("description", ""),
                "origin": origin,
                "source": f"{job['platform']}_alert_email",
                "gmail_message_id": str(data.get("id", "")),
                # Marketplaces are contract work; job boards (Wellfound) say their type in the email, or leave it blank.
                "job_type": job.get("job_type", "contract"),
            })
    ingest_jobs(db, cid, jobs, prefer_real_ai=prefer_real_ai, auto_draft=auto_draft, counts=counts, warnings=warnings)
    summary = f"{counts['emails']} emails read, {counts['parsed_jobs']} jobs found, {counts['new_finds']} new, {counts['qualified']} good fits."
    return _finish(db, cid, ALERT_RUN, trigger, counts, warnings, "completed", summary, started, cur)


def ingest_practice_alerts(db: Session, client_id: str, *, prefer_real_ai: bool = True) -> dict[str, Any]:
    """Practice button: run the hand-written sample alert emails through the same parser (jobs labelled sample)."""
    data = json.loads(ALERTS_FIXTURE.read_text(encoding="utf-8"))
    return ingest_alert_messages(db, client_id, data.get("messages", []), origin="sample", trigger="practice", prefer_real_ai=prefer_real_ai)


def ingest_pending_gmail_alerts(
    db: Session,
    client_id: str,
    *,
    trigger: str = "gmail",
    prefer_real_ai: bool = True,
    auto_draft: bool = True,
) -> dict[str, Any]:
    """Drain buffered job alerts from ``core.team.gmail_ingest`` into ``jobs_flow``."""
    from core.team.gmail_ingest import take_pending_alert_jobs

    cid = require_client_id(client_id)
    cur = utcnow()
    started = time.perf_counter()
    counts: dict[str, Any] = _alert_counts()
    warnings: list[str] = []
    if _paused(db, cid):
        warnings.append("Jobs is paused. Buffered alerts were not ingested.")
        return _finish(db, cid, ALERT_RUN, trigger, counts, warnings, "skipped", "Paused; alerts not read.", started, cur)
    pending = take_pending_alert_jobs(db, cid)
    jobs: list[dict[str, Any]] = []
    for job in pending:
        plat = str(job.get("platform") or "upwork").lower()
        counts["parsed_jobs"] += 1
        counts[plat] = counts.get(plat, 0) + 1
        jobs.append({
            **job,
            "body": job.get("body") or job.get("description", ""),
            "origin": job.get("origin") or "live",
            "source": job.get("source") or f"{plat}_alert_email",
            "gmail_message_id": str(job.get("source_message_id") or job.get("gmail_message_id") or ""),
            "job_type": job.get("job_type", "contract"),
        })
    ingest_jobs(db, cid, jobs, prefer_real_ai=prefer_real_ai, auto_draft=auto_draft, counts=counts, warnings=warnings)
    summary = f"{counts['parsed_jobs']} buffered alert jobs checked, {counts['new_finds']} new, {counts['qualified']} good fits."
    return _finish(db, cid, ALERT_RUN, trigger, counts, warnings, "completed", summary, started, cur)


def latest_runs(db: Session, client_id: str, limit: int = 10) -> list[dict[str, Any]]:
    rows = db.scalars(
        scoped_select(RunRecord, client_id, RunRecord.workflow.in_((SCAN_RUN, ALERT_RUN))).order_by(RunRecord.id.desc()).limit(limit)
    ).all()
    return [
        {"id": r.id, "kind": "alerts" if r.workflow == ALERT_RUN else "scan", "trigger": r.trigger, "status": r.status, "summary": r.summary,
         "counts": r.counts_json or {}, "warnings": r.warnings_json or [], "started_at": iso(r.started_at)}
        for r in rows
    ]
