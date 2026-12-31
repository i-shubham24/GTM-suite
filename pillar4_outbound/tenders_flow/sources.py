"""Tender sources: GeM bid list (Apify actor, real only when the connection passed a live check) and CPPP.

* GeM: ``resolve_connector(db, client_id, "gem_apify")`` decides the mode. Real = ``GeMRealConnector.fetch``
  (Apify actor reading bidplus.gem.gov.in). Anything else = recorded practice bids (``origin=sample``).
* CPPP: there is no live CPPP connector yet, so CPPP rows are practice samples only and say so.
* Per-client filters (keywords, categories, states, value range) come from the tenders settings source.
* Dedupe by the real bid number across GeM and CPPP (a GeM bid listed on the CPPP GeM page is stored once).
* Every new bid is read and checked straight away (``reader.read_and_check``).

Nothing here submits a bid. Submitting is always done by a person on GeM with a DSC.
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy.orm import Session

from core.db.models import FindRecord, RunRecord
from core.models.scope import scoped_select
from core.workflow.engine import WorkflowEngine
from pillar4_outbound.tenders_flow.common import (
    IST,
    PILLAR,
    PLATFORM_CPPP,
    PLATFORM_GEM,
    PLATFORMS,
    PULL_RUN,
    RAW_MARK,
    WORKFLOW,
    as_utc,
    get_settings,
    normalize_bid_number,
    parse_ist,
    platform_label,
    require_active,
    to_ist,
    utcnow,
)

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "practice_bids.json"

# Tests monkeypatch this to block real HTTP (used to download bid PDFs in real mode).
HttpClient = httpx.Client


# ---------------------------------------------------------------- practice bid documents


def _fmt(dt: datetime, cppp: bool = False) -> str:
    if cppp:
        return dt.strftime("%d-%b-%Y %I:%M %p")
    return dt.strftime("%d-%m-%Y %H:%M:%S")


def practice_document(bid: dict[str, Any], end: datetime) -> list[str]:
    """Build bid document pages in the same layout as a GeM (or CPPP) bid PDF."""
    doc = bid.get("doc") or {}
    dated = end - timedelta(days=21)
    opening = end + timedelta(minutes=30)
    if doc.get("cppp"):
        p1 = [
            "Tender Details",
            f"Organisation Chain {bid['ministry']}||{bid['department']}",
            f"Tender ID {bid['bid_number']}",
            f"Title {bid['title']}",
            f"Tender Value in ₹ {int(bid['estimated_value_inr']):,}",
            f"EMD Amount in ₹ {int(doc.get('emd_inr') or 0):,}",
            f"Published Date {_fmt(dated, True)}",
            f"Bid Submission End Date {_fmt(end, True)}",
            f"Bid Opening Date {_fmt(opening, True)}",
        ]
        p2 = ["Eligibility"]
        if doc.get("turnover_lakh") is not None:
            p2.append(f"Average Annual Turnover (For 3 Years) {doc['turnover_lakh']} Lakh")
        if doc.get("experience_years") is not None:
            p2.append(f"Years of Past Experience Required for same/similar service {doc['experience_years']} Year (s)")
        return ["\n".join(p1), "\n".join(p2)]
    p1 = [
        "Bid Details/बिड विवरण",
        f"बिड संख्या/Bid Number: {bid['bid_number']}",
        f"दिनांक/Dated: {dated.strftime('%d-%m-%Y')}",
        f"Bid End Date/Time {_fmt(end)}",
        f"Bid Opening Date/Time {_fmt(opening)}",
        f"Ministry/State Name {bid['ministry']}",
        f"Department Name {bid['department']}",
        f"Organisation Name {bid['organisation']}",
        "Total Quantity 1",
        f"Item Category {bid['category']}",
        "Document required from seller",
        ",".join(doc.get("documents") or []),
        "*In case any bidder is seeking exemption from Experience / Turnover Criteria, the supporting documents to prove his eligibility for exemption must be uploaded for evaluation by the buyer",
    ]
    p2: list[str] = []
    if doc.get("turnover_lakh") is not None:
        p2.append(f"Minimum Average Annual Turnover of the bidder (For 3 Years) {doc['turnover_lakh']} Lakh (s)")
    if doc.get("experience_years") is not None:
        p2.append(f"Years of Past Experience Required for same/similar service {doc['experience_years']} Year (s)")
    if doc.get("past_performance_pct") is not None:
        p2.append(f"Past Performance {doc['past_performance_pct']} %")
    p2.append(f"MSE Exemption for Years of Experience and Turnover {'Yes' if doc.get('mse_exemption') else 'No'}")
    p2.append(f"Startup Exemption for Years of Experience and Turnover {'Yes' if doc.get('startup_exemption') else 'No'}")
    p2 += ["Estimated Bid Value", str(int(bid["estimated_value_inr"]))]
    if (end - dated).days > 7:
        pre = (end - timedelta(days=6)).replace(hour=11, minute=0, second=0)
        p2.append(f"Pre-Bid Date and Time {_fmt(pre)}")
    p3 = ["EMD Detail", "Advisory Bank State Bank of India", f"EMD Amount {int(doc.get('emd_inr') or 0)}"]
    if doc.get("oem_required"):
        p3.append("OEM Authorization Certificate Required Yes")
    p3 += ["ePBG Detail", "Required No"]
    return ["\n".join(p1), "\n".join(p2), "\n".join(p3)]


def load_practice_bids(client_id: str, now: datetime, platform: str | None = None) -> list[dict[str, Any]]:
    data = json.loads(FIXTURES.read_text(encoding="utf-8"))
    base = to_ist(now).replace(hour=15, minute=0, second=0, microsecond=0)
    gem_docs: dict[str, list[str]] = {}
    rows: list[dict[str, Any]] = []
    for bid in data.get("bids", []):
        if bid.get("target_client") not in (client_id, "both"):
            continue
        end = base + timedelta(days=int(bid.get("end_in_days", 7)))
        if (bid.get("doc") or {}).get("same_as_gem"):
            pages = gem_docs.get(bid["bid_number"], [])
        else:
            pages = practice_document(bid, end)
            gem_docs[bid["bid_number"]] = pages
        if platform and bid["platform"] != platform:
            continue
        rows.append({
            "platform": bid["platform"], "bid_number": bid["bid_number"], "title": bid["title"], "category": bid.get("category", ""),
            "ministry": bid.get("ministry", ""), "department": bid.get("department", ""), "organisation": bid.get("organisation", ""),
            "state": bid.get("state", ""), "estimated_value_inr": bid.get("estimated_value_inr"),
            "deadline": end.strftime("%Y-%m-%d %H:%M"), "url": bid.get("url", ""), "origin": "sample", "document_pages": pages,
            "source": "practice_fixture",
        })
    return rows


# ---------------------------------------------------------------- fetch


def resolve_gem_mode(db: Session, client_id: str) -> tuple[str, Any, str]:
    try:
        from core.connectors.factory import resolve_connector
        from core.connectors.real import GeMRealConnector

        conn = resolve_connector(db, client_id, "gem_apify")
        if isinstance(conn, GeMRealConnector) and conn.token:
            return "real", conn, "GeM bid list via the Apify actor (live)."
        return "practice", None, "GeM is not connected (Apify key missing or not tested); using practice sample bids."
    except Exception as exc:  # noqa: BLE001
        return "practice", None, f"GeM check failed ({str(exc)[:80]}); using practice sample bids."


def fetch_gem(db: Session, client_id: str, settings: dict[str, Any], now: datetime) -> tuple[list[dict[str, Any]], str, list[str]]:
    mode, conn, detail = resolve_gem_mode(db, client_id)
    if mode != "real":
        return load_practice_bids(client_id, now, PLATFORM_GEM), "practice", []
    warnings: list[str] = []
    rows: list[dict[str, Any]] = []
    query = " ".join((settings.get("keywords") or [])[:4]) or "website development AMC"
    res = conn.fetch(client_id=client_id, params={"query": query, "limit": 30})
    warnings += list(res.warnings)
    for item in res.items:
        bid = normalize_bid_number(item.get("bid_number") or item.get("external_id"))
        if not bid:
            continue
        rows.append({
            "platform": PLATFORM_GEM, "bid_number": bid, "title": str(item.get("title") or bid), "category": str(item.get("category") or ""),
            "department": str(item.get("department") or ""), "state": str(item.get("state") or ""),
            "deadline": str(item.get("deadline") or ""), "url": str(item.get("url") or ""), "origin": "live", "source": "gem_apify",
        })
    if not rows and not warnings:
        warnings.append(f"{detail} The actor returned no bids for '{query}'.")
    return rows, "real", warnings


def fetch_cppp(client_id: str, now: datetime) -> tuple[list[dict[str, Any]], str, list[str]]:
    rows = load_practice_bids(client_id, now, PLATFORM_CPPP)
    return rows, "practice", ["CPPP has no live source yet; CPPP rows are practice samples."] if rows else []


# ---------------------------------------------------------------- filters + ingest


def passes_filters(item: dict[str, Any], settings: dict[str, Any]) -> tuple[bool, str]:
    text = f"{item.get('title', '')} {item.get('category', '')}".lower()
    keywords = [k for k in settings.get("keywords") or [] if k]
    cats = [c for c in settings.get("categories") or [] if c]
    if cats and not any(c in str(item.get("category", "")).lower() for c in cats) and not any(k in text for k in keywords):
        return False, "category not in your list"
    if keywords and not any(k in text for k in keywords) and not (cats and any(c in str(item.get("category", "")).lower() for c in cats)):
        return False, "no keyword match"
    states = [s.lower() for s in settings.get("states") or [] if s]
    if states and str(item.get("state", "")).lower() not in states:
        return False, f"state {item.get('state') or 'unknown'} not in your list"
    value = item.get("estimated_value_inr")
    if value is not None:
        lo = float(settings.get("min_value_inr") or 0)
        hi = float(settings.get("max_value_inr") or 0)
        if value < lo or (hi and value > hi):
            return False, "value outside your range"
    return True, ""


def find_by_bid(db: Session, client_id: str, bid_number: str) -> FindRecord | None:
    bid = normalize_bid_number(bid_number)
    return db.scalars(scoped_select(FindRecord, client_id, FindRecord.platform.in_(PLATFORMS), FindRecord.external_id == bid)).first()


def ingest_bids(
    db: Session,
    client_id: str,
    items: list[dict[str, Any]],
    *,
    now: datetime,
    prefer_real_ai: bool = True,
    skip_filters: bool = False,
    counts: dict[str, Any] | None = None,
    warnings: list[str] | None = None,
) -> dict[str, Any]:
    from pillar4_outbound.tenders_flow.reader import read_and_check

    cid = require_active(db, client_id)
    counts = counts if counts is not None else {}
    warnings = warnings if warnings is not None else []
    for k in ("received", "new_bids", "duplicates", "filtered_out", "qualified", "skipped", "in_inbox"):
        counts.setdefault(k, 0)
    settings = get_settings(db, cid)
    engine = WorkflowEngine(db, cid)
    seen: set[str] = set()
    for item in items:
        counts["received"] += 1
        bid = normalize_bid_number(item.get("bid_number"))
        if not bid:
            warnings.append(f"Skipped a listing without a bid number: {str(item.get('title', ''))[:60]}")
            continue
        if bid in seen or find_by_bid(db, cid, bid) is not None:
            counts["duplicates"] += 1
            continue
        seen.add(bid)
        ok, _why = (True, "") if skip_filters else passes_filters(item, settings)
        if not ok:
            counts["filtered_out"] += 1
            continue
        platform = item.get("platform") if item.get("platform") in PLATFORMS else PLATFORM_GEM
        origin = str(item.get("origin") or "live")
        listing = {k: item.get(k) for k in ("title", "category", "ministry", "department", "organisation", "state", "estimated_value_inr", "deadline", "url", "source")}
        raw: dict[str, Any] = {
            RAW_MARK: True, "bid_number": bid, "platform_label": platform_label(platform), "listing": listing,
            "document_pages": list(item.get("document_pages") or []),
        }
        if origin == "sample":
            raw["sample_data"] = True
        body = (
            f"{item.get('organisation') or item.get('department') or ''}. {item.get('category') or ''}. "
            f"State: {item.get('state') or 'not given'}. Closes: {item.get('deadline') or 'see bid document'}."
        )
        find, created = engine.ingest_find(
            pillar=PILLAR, platform=str(platform), external_id=bid, url=str(item.get("url") or ""),
            title=str(item.get("title") or bid), body=body, origin=origin, raw_json=raw,
        )
        if not created:
            counts["duplicates"] += 1
            continue
        counts["new_bids"] += 1
        try:
            out = read_and_check(db, cid, find, now=now, prefer_real_ai=prefer_real_ai)
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"Reading {bid} failed: {str(exc)[:120]}")
            continue
        counts["qualified" if out["status"] != "skipped" else "skipped"] += 1
        if out.get("inbox_id"):
            counts["in_inbox"] += 1
        for w in out.get("warnings", []):
            if w not in warnings:
                warnings.append(w)
    return {"counts": counts, "warnings": warnings}


def _paused(db: Session, cid: str) -> bool:
    try:
        from core.workflow.accuracy import is_workflow_paused

        return is_workflow_paused(db, cid, WORKFLOW)
    except Exception:  # noqa: BLE001
        return False


def finish_run(db: Session, cid: str, name: str, trigger: str, counts: dict[str, Any], warnings: list[str], status: str, summary: str, started: float, cur: datetime) -> dict[str, Any]:
    run = RunRecord(
        client_id=cid, workflow=name, trigger=trigger, counts_json=dict(counts), warnings_json=list(warnings), status=status,
        summary=summary, duration_ms=int((time.perf_counter() - started) * 1000), started_at=cur, finished_at=utcnow(),
    )
    db.add(run)
    db.flush()
    return {"run_id": run.id, "status": status, "summary": summary, "counts": counts, "warnings": warnings}


def run_tender_pull(db: Session, client_id: str, *, trigger: str = "button", now: datetime | None = None, prefer_real_ai: bool = True) -> dict[str, Any]:
    """Pull GeM + CPPP, dedupe by bid number, read each new bid, check it against the vault, queue Bid / Skip."""
    cid = require_active(db, client_id)
    cur = as_utc(now) or utcnow()
    started = time.perf_counter()
    counts: dict[str, Any] = {"gem_mode": "off", "cppp_mode": "off"}
    warnings: list[str] = []
    if _paused(db, cid):
        warnings.append("Govt Tenders is paused. Resume it to pull bids again.")
        return finish_run(db, cid, PULL_RUN, trigger, counts, warnings, "skipped", "Paused; nothing pulled.", started, cur)
    settings = get_settings(db, cid)
    items: list[dict[str, Any]] = []
    if settings["sources"].get("gem", True):
        rows, mode, w = fetch_gem(db, cid, settings, cur)
        counts["gem_mode"], counts["gem_found"] = mode, len(rows)
        items += rows
        warnings += w
    if settings["sources"].get("cppp", True):
        rows, mode, w = fetch_cppp(cid, cur)
        counts["cppp_mode"], counts["cppp_found"] = mode, len(rows)
        items += rows
        warnings += w
    ingest_bids(db, cid, items, now=cur, prefer_real_ai=prefer_real_ai, counts=counts, warnings=warnings)
    summary = (
        f"{counts['new_bids']} new bids, {counts['duplicates']} already known, {counts['filtered_out']} outside your filters, "
        f"{counts['in_inbox']} waiting for Bid / Skip."
    )
    return finish_run(db, cid, PULL_RUN, trigger, counts, warnings, "completed", summary, started, cur)


def add_manual_bid(db: Session, client_id: str, data: dict[str, Any], *, now: datetime | None = None) -> dict[str, Any]:
    """A person adds a bid they found (bid number required). Read + check runs on the text or PDF they attach later."""
    cid = require_active(db, client_id)
    bid = normalize_bid_number(data.get("bid_number"))
    if not bid:
        raise ValueError("Enter the GeM bid number (for example GEM/2026/B/1234567) or the CPPP tender id.")
    if find_by_bid(db, cid, bid) is not None:
        raise ValueError(f"Bid {bid} is already in the list.")
    item = {
        "platform": PLATFORM_CPPP if not bid.startswith("GEM/") else PLATFORM_GEM, "bid_number": bid,
        "title": str(data.get("title") or bid)[:500], "category": str(data.get("category") or ""), "state": str(data.get("state") or ""),
        "deadline": str(data.get("deadline") or ""), "url": str(data.get("url") or ""), "origin": "manual",
        "document_pages": [str(data["text"])] if data.get("text") else [],
    }
    counts: dict[str, Any] = {}
    warnings: list[str] = []
    # Manual bids skip the keyword filter: a person chose them.
    ingest_bids(db, cid, [item], now=as_utc(now) or utcnow(), prefer_real_ai=False, skip_filters=True, counts=counts, warnings=warnings)
    find = find_by_bid(db, cid, bid)
    return {"find_id": find.id if find else None, "counts": counts, "warnings": warnings}


def deadline_of(find: FindRecord) -> datetime | None:
    raw = find.raw_json or {}
    return parse_ist(raw.get("deadline_ist")) or parse_ist((raw.get("listing") or {}).get("deadline"))


def days_left(find: FindRecord, now: datetime) -> float | None:
    end = deadline_of(find)
    if end is None:
        return None
    return round((end - (as_utc(now) or utcnow()).astimezone(IST)).total_seconds() / 86400, 2)
