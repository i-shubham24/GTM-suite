"""Local shops: Shop Finder (Google Places when connected, else practice) -> score -> visit route -> 1-page pitch.

Scoring is plain rules (no website, few reviews, no online ordering, low rating), with the ``shop_finder`` helper
allowed to nudge the score by at most 1 point and only when real AI ran. The route is a simple nearest-neighbour
order by latitude / longitude (ties broken by name), so the same shops always give the same route.
"""

from __future__ import annotations

import json
import math
import time
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx
from sqlalchemy.orm import Session

from core.db.models import FindRecord, OpportunityRecord, RunRecord, ShopVisitLog
from core.models.scope import require_client_id, scoped_select, verify_client_record
from core.workflow.engine import WorkflowEngine
from pillars.offline.common import (
    OWNER_ROLE,
    PILLAR,
    PLATFORM_SHOP,
    RAW_MARK,
    SHOP_RUN,
    as_utc,
    clean_copy,
    get_settings,
    iso,
    require_active,
    utcnow,
)

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "practice_shops.json"
PLACES_URL = "https://places.googleapis.com/v1/places:searchText"
PLACES_FIELDS = (
    "places.id,places.displayName,places.formattedAddress,places.location,places.websiteUri,places.rating,"
    "places.userRatingCount,places.nationalPhoneNumber,places.internationalPhoneNumber,places.delivery,places.primaryTypeDisplayName"
)

# Tests monkeypatch this to block real HTTP.
HttpClient = httpx.Client


def load_fixtures(kind: str = "shops") -> list[dict[str, Any]]:
    return list(json.loads(FIXTURES.read_text(encoding="utf-8")).get(kind, []))


def resolve_places(db: Session, client_id: str) -> tuple[str, str, str]:
    try:
        from core.connectors.factory import resolve_connector
        from core.connectors.real import PlacesRealConnector

        conn = resolve_connector(db, client_id, "places")
        if isinstance(conn, PlacesRealConnector) and conn.api_key:
            return "real", conn.api_key, "Google Places (live)."
        return "practice", "", "Google Places is not connected; using practice sample shops."
    except Exception as exc:  # noqa: BLE001
        return "practice", "", f"Google Places check failed ({str(exc)[:80]}); using practice sample shops."


def _places_live(api_key: str, query: str, limit: int) -> list[dict[str, Any]]:
    with HttpClient(timeout=15.0) as client:
        resp = client.post(PLACES_URL, headers={"X-Goog-Api-Key": api_key, "X-Goog-FieldMask": PLACES_FIELDS},
                           json={"textQuery": query, "maxResultCount": max(1, min(20, limit))})
        resp.raise_for_status()
        rows = []
        for p in resp.json().get("places", [])[:limit]:
            loc = p.get("location") or {}
            rows.append({
                "place_id": str(p.get("id") or ""), "name": (p.get("displayName") or {}).get("text", ""),
                "category": (p.get("primaryTypeDisplayName") or {}).get("text", ""), "address": p.get("formattedAddress", ""),
                "area": p.get("formattedAddress", ""), "lat": loc.get("latitude"), "lng": loc.get("longitude"),
                "phone": p.get("internationalPhoneNumber") or p.get("nationalPhoneNumber") or "", "website": p.get("websiteUri") or "",
                "rating": p.get("rating"), "reviews": p.get("userRatingCount") or 0,
                "online_ordering": p.get("delivery"),  # Places "delivery" flag; None = unknown
                "origin": "live",
            })
        return rows


def fetch_places(db: Session, client_id: str, query: str, *, kind: str = "shops", category: str = "", area: str = "", limit: int = 20) -> tuple[list[dict[str, Any]], str, list[str]]:
    mode, key, detail = resolve_places(db, client_id)
    if mode == "real":
        try:
            return _places_live(key, query, limit), "real", []
        except Exception as exc:  # noqa: BLE001
            return [], "real", [f"Google Places error: {str(exc)[:120]}"]
    rows = []
    for r in load_fixtures(kind):
        if category and category.lower() not in str(r.get("category", "")).lower():
            continue
        if area and area.lower() not in f"{r.get('area', '')} {r.get('address', '')}".lower():
            continue
        rows.append({**r, "origin": "sample"})
    return rows[:limit], "practice", [detail] if not rows else []


# ---------------------------------------------------------------- scoring


def score_shop(shop: dict[str, Any]) -> tuple[int, list[str], list[str]]:
    """Return (score 1-10, reasons, pitch angles). Plain rules, never AI."""
    score = 3
    reasons: list[str] = []
    angles: list[str] = []
    if not str(shop.get("website") or "").strip():
        score += 3
        reasons.append("No website.")
        angles.append("a simple website with your timings, menu or price list, and a WhatsApp order button")
    reviews = int(shop.get("reviews") or 0)
    if reviews < 20:
        score += 2
        reasons.append(f"Only {reviews} Google reviews.")
        angles.append("a QR review card at the counter to collect more Google reviews")
    elif reviews < 50:
        score += 1
        reasons.append(f"{reviews} Google reviews (room to grow).")
        angles.append("a QR review card at the counter")
    ordering = shop.get("online_ordering")
    if ordering is False:
        score += 1
        reasons.append("No online ordering or booking.")
        angles.append("WhatsApp catalogue and online ordering or booking")
    elif ordering is None:
        reasons.append("Online ordering unknown.")
    rating = shop.get("rating")
    if rating and reviews and float(rating) < 4.0:
        score += 1
        reasons.append(f"Rating {float(rating):.1f}: reputation help could matter.")
    if not str(shop.get("phone") or "").strip():
        score -= 1
        reasons.append("No phone listed: visit in person.")
    if not angles:
        angles.append("Google Business Profile upkeep and a monthly maintenance plan")
    return max(1, min(10, score)), reasons, angles


def ai_adjust(db: Session, client_id: str, shop: dict[str, Any], rule_score: int, *, prefer_real: bool, runner: Any = None) -> tuple[int, str, str]:
    """shop_finder helper may move the score by at most 1, and only with real AI."""
    if not prefer_real:
        return rule_score, "none", ""
    from core.ai.runner import HelperRunner

    try:
        out, mode, _w = (runner or HelperRunner(db, client_id)).run_with_meta(
            "shop_finder", {"title": shop.get("name", ""), "body": json.dumps({k: shop.get(k) for k in ("category", "area", "website", "reviews", "rating", "online_ordering")})},
            prefer_real=True,
        )
    except Exception:  # noqa: BLE001
        return rule_score, "none", ""
    if mode != "real":
        return rule_score, mode, ""
    ai = int(out.get("score") or rule_score)
    final = max(rule_score - 1, min(rule_score + 1, ai))
    return max(1, min(10, final)), "real", clean_copy(str(out.get("summary") or ""))[:240]


# ---------------------------------------------------------------- find + ingest


def _finish(db: Session, cid: str, name: str, counts: dict[str, Any], warnings: list[str], summary: str, started: float) -> dict[str, Any]:
    cur = utcnow()
    run = RunRecord(client_id=cid, workflow=name, trigger="button", counts_json=dict(counts), warnings_json=list(warnings), status="completed",
                    summary=summary, duration_ms=int((time.perf_counter() - started) * 1000), started_at=cur, finished_at=cur)
    db.add(run)
    db.flush()
    return {"run_id": run.id, "status": "completed", "summary": summary, "counts": counts, "warnings": warnings}


def find_shops(db: Session, client_id: str, *, area: str, category: str, limit: int = 20, prefer_real_ai: bool = True, runner: Any = None) -> dict[str, Any]:
    cid = require_active(db, client_id)
    area, category = (area or "").strip(), (category or "").strip()
    if not area or not category:
        raise ValueError("Enter an area (for example 'Sector 17, Chandigarh') and a category (for example 'grocery').")
    started = time.perf_counter()
    settings = get_settings(db, cid)
    rows, mode, warnings = fetch_places(db, cid, f"{category} in {area}", kind="shops", category=category, area=area.split(",")[0], limit=limit)
    engine = WorkflowEngine(db, cid)
    counts: dict[str, Any] = {"mode": mode, "received": len(rows), "new_shops": 0, "duplicates": 0, "good_fits": 0}
    for r in rows:
        pid = str(r.get("place_id") or "").strip()
        if not pid:
            continue
        rule, reasons, angles = score_shop(r)
        final, ai_mode, ai_note = ai_adjust(db, cid, r, rule, prefer_real=prefer_real_ai, runner=runner)
        raw = {
            RAW_MARK: True, "kind": "shop", "category": r.get("category") or category, "area": r.get("area") or area, "address": r.get("address", ""),
            "lat": r.get("lat"), "lng": r.get("lng"), "phone": r.get("phone", ""), "website": r.get("website", ""),
            "rating": r.get("rating"), "reviews": r.get("reviews", 0), "online_ordering": r.get("online_ordering"),
            "rule_score": rule, "angles": angles, "ai_mode": ai_mode, "ai_note": ai_note, "search": {"area": area, "category": category},
        }
        if r.get("origin") == "sample":
            raw["sample_data"] = True
        find, created = engine.ingest_find(
            pillar=PILLAR, platform=PLATFORM_SHOP, external_id=pid, url=f"https://www.google.com/maps/place/?q=place_id:{pid}" if r.get("origin") == "live" else "",
            title=str(r.get("name") or pid)[:500], body=clean_copy("; ".join(reasons)), origin=str(r.get("origin") or "live"), raw_json=raw,
        )
        if not created:
            counts["duplicates"] += 1
            continue
        counts["new_shops"] += 1
        opp = engine.score_find(find, score=final, reasons=reasons, matched_service="local_shop_digital", region=str(raw["area"])[:60],
                                min_score=int(settings.get("min_shop_score") or 6), assigned_owner=OWNER_ROLE)
        if opp.status == "qualified":
            counts["good_fits"] += 1
    summary = f"{counts['new_shops']} new shops ({counts['good_fits']} good fits), {counts['duplicates']} already known."
    return _finish(db, cid, SHOP_RUN, counts, warnings, summary, started)


def _shop(db: Session, cid: str, find_id: int) -> FindRecord:
    f = verify_client_record(db, FindRecord, find_id, cid)
    if f is None or (f.raw_json or {}).get("kind") != "shop":
        raise KeyError(f"Shop {find_id} not found for this client")
    return f


def visit_for_find(db: Session, cid: str, find: FindRecord) -> ShopVisitLog | None:
    vid = (find.raw_json or {}).get("visit_id")
    return verify_client_record(db, ShopVisitLog, int(vid), cid) if vid else None


def shop_dict(db: Session, find: FindRecord, opp: OpportunityRecord | None = None) -> dict[str, Any]:
    raw = find.raw_json or {}
    opp = opp or db.scalars(scoped_select(OpportunityRecord, find.client_id, OpportunityRecord.find_id == find.id)).first()
    visit = visit_for_find(db, find.client_id, find)
    return {
        "find_id": find.id, "name": find.title, "category": raw.get("category", ""), "area": raw.get("area", ""), "address": raw.get("address", ""),
        "lat": raw.get("lat"), "lng": raw.get("lng"), "phone": raw.get("phone", ""), "website": raw.get("website", ""),
        "rating": raw.get("rating"), "reviews": raw.get("reviews", 0), "online_ordering": raw.get("online_ordering"),
        "score": opp.score if opp else None, "status": opp.status if opp else "found", "reasons": list(opp.reasons_json or []) if opp else [],
        "angles": raw.get("angles", []), "visit_id": visit.id if visit else None, "visit_status": visit.visit_status if visit else None,
        "origin": find.origin, "ai_mode": raw.get("ai_mode") or "none", "send_mode": "not_sent", "found_at": iso(find.created_at),
    }


def list_shops(db: Session, client_id: str, *, min_score: int = 0) -> list[dict[str, Any]]:
    cid = require_client_id(client_id)
    out = []
    for f in db.scalars(scoped_select(FindRecord, cid, FindRecord.pillar == PILLAR, FindRecord.platform == PLATFORM_SHOP).order_by(FindRecord.id)).all():
        if not (f.raw_json or {}).get(RAW_MARK):
            continue
        d = shop_dict(db, f)
        if (d["score"] or 0) >= min_score:
            out.append(d)
    out.sort(key=lambda s: (-(s["score"] or 0), s["name"]))
    return out


# ---------------------------------------------------------------- pitch + route


def pitch(db: Session, client_id: str, find_id: int, *, company: str = "", sender: str = "") -> dict[str, Any]:
    """1-page pitch for a shop visit. Uses only facts from the listing; no prices."""
    cid = require_client_id(client_id)
    f = _shop(db, cid, find_id)
    d = shop_dict(db, f)
    company = company or cid.replace("_", " ").title()
    seen_lines = [r for r in d["reasons"] if r]
    lines = [
        f"Visit pitch: {d['name']}",
        f"Where: {d['address'] or d['area']}" + (f" | Phone: {d['phone']}" if d["phone"] else ""),
        "",
        "What we noticed (from Google):",
        *[f"- {r}" for r in seen_lines],
        "",
        "Opening line:",
        f"Hi, I am {sender or 'from ' + company}. We help shops near you get more walk-ins and repeat orders from Google and WhatsApp.",
        "",
        "What we can set up:",
        *[f"- {a[0].upper() + a[1:]}" for a in d["angles"]],
        "",
        "Questions to ask:",
        "- How do most new customers find you today?",
        "- Do customers ask to order or book on WhatsApp?",
        "- Who looks after your Google listing?",
        "",
        "Next step: offer to send a short example on WhatsApp and note a follow-up date in the visit log.",
        "Do not quote prices on the spot; the founder sends the quote.",
    ]
    return {"find_id": f.id, "name": d["name"], "text": clean_copy("\n".join(lines)), "origin": f.origin}


def _km(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lng1, lat2, lng2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lng2 - lng1) / 2) ** 2
    return 6371.0 * 2 * math.asin(math.sqrt(h))


def order_route(stops: list[dict[str, Any]], start: tuple[float, float] | None = None) -> tuple[list[dict[str, Any]], float]:
    """Nearest-neighbour order. Deterministic: ties by name then id; stops without lat/lng go last by name."""
    located = sorted([s for s in stops if s.get("lat") is not None and s.get("lng") is not None], key=lambda s: (s["name"], s["find_id"]))
    unlocated = sorted([s for s in stops if s.get("lat") is None or s.get("lng") is None], key=lambda s: (s["name"], s["find_id"]))
    ordered: list[dict[str, Any]] = []
    total = 0.0
    if located:
        if start is None:
            first = min(located, key=lambda s: (-float(s["lat"]), float(s["lng"]), s["name"]))  # northernmost first
            cur = (float(first["lat"]), float(first["lng"]))
            located.remove(first)
            ordered.append({**first, "leg_km": 0.0})
        else:
            cur = start
        while located:
            nxt = min(located, key=lambda s: (round(_km(cur, (float(s["lat"]), float(s["lng"]))), 6), s["name"], s["find_id"]))
            leg = _km(cur, (float(nxt["lat"]), float(nxt["lng"])))
            total += leg
            ordered.append({**nxt, "leg_km": round(leg, 2)})
            cur = (float(nxt["lat"]), float(nxt["lng"]))
            located.remove(nxt)
    ordered += [{**s, "leg_km": None} for s in unlocated]
    for i, s in enumerate(ordered, start=1):
        s["stop"] = i
    return ordered, round(total, 2)


def plan_route(db: Session, client_id: str, find_ids: list[int] | None = None, *, start_lat: float | None = None, start_lng: float | None = None) -> dict[str, Any]:
    cid = require_active(db, client_id)
    if find_ids:
        stops = [shop_dict(db, _shop(db, cid, int(i))) for i in dict.fromkeys(find_ids)]
    else:
        stops = [s for s in list_shops(db, cid) if s["status"] == "qualified" or s["visit_status"] in ("planned", "follow_up")]
    if not stops:
        raise ValueError("Pick at least one shop for the route (or find shops first).")
    settings = get_settings(db, cid)
    lat = start_lat if start_lat is not None else settings.get("home_lat")
    lng = start_lng if start_lng is not None else settings.get("home_lng")
    start = (float(lat), float(lng)) if lat is not None and lng is not None else None
    ordered, total = order_route(stops, start)
    pts = [f"{s['lat']},{s['lng']}" for s in ordered if s.get("lat") is not None]
    maps = ""
    if pts:
        origin = f"{start[0]},{start[1]}" if start else pts[0]
        dest = pts[-1]
        mid = pts[1:-1] if not start else pts[:-1]
        maps = f"https://www.google.com/maps/dir/?api=1&origin={quote(origin)}&destination={quote(dest)}" + (f"&waypoints={quote('|'.join(mid[:9]))}" if mid else "")
    return {
        "stops": [{k: s.get(k) for k in ("stop", "find_id", "name", "address", "area", "phone", "lat", "lng", "leg_km", "score", "visit_id", "visit_status", "origin")} for s in ordered],
        "total_km": total, "start": {"lat": start[0], "lng": start[1]} if start else None, "maps_url": maps,
        "note": "Order is nearest-next by straight-line distance; roads may differ.",
    }


def add_to_visits(db: Session, client_id: str, find_ids: list[int], *, by: str = "operator") -> list[ShopVisitLog]:
    """Put shops on the visit list (shop_visits, status planned). Already planned shops are kept as they are."""
    cid = require_active(db, client_id)
    out: list[ShopVisitLog] = []
    for fid in dict.fromkeys(int(i) for i in find_ids):
        f = _shop(db, cid, fid)
        visit = visit_for_find(db, cid, f)
        if visit is None:
            raw = dict(f.raw_json or {})
            visit = ShopVisitLog(
                client_id=cid, shop_name=f.title[:200], category=str(raw.get("category") or "Retail Store")[:80], area=str(raw.get("address") or raw.get("area") or "")[:160],
                phone_or_whatsapp=str(raw.get("phone") or "")[:64], has_website=bool(raw.get("website")), visit_status="planned",
                notes=f"Added from Shop Finder by {by} (shop #{f.id}, score {raw.get('rule_score')}).",
            )
            db.add(visit)
            db.flush()
            raw["visit_id"] = visit.id
            f.raw_json = raw
        out.append(visit)
    db.flush()
    return out


def latest_runs(db: Session, client_id: str, limit: int = 5) -> list[dict[str, Any]]:
    rows = db.scalars(scoped_select(RunRecord, client_id, RunRecord.workflow.like("offline_%")).order_by(RunRecord.id.desc()).limit(limit)).all()
    return [{"id": r.id, "workflow": r.workflow, "status": r.status, "summary": r.summary, "counts": r.counts_json or {}, "warnings": r.warnings_json or [], "started_at": iso(as_utc(r.started_at))} for r in rows]
