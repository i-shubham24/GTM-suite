"""Competitor watch: per-channel median of the last 20 videos, outliers at 2.5x or more, format decode.

Sources, in order:
* YouTube with a healthy YOUTUBE_API_KEY connection: Data API (real views, last 20 uploads).
* YouTube with ``use_rss=True`` and a channel id: the public feed (last 15 uploads, real views).
* Instagram / TikTok: videos pasted by hand (``add_manual_videos``), labelled ``manual``.
* Otherwise: recorded practice channels (labelled ``sample``).

The median is computed per channel from its own recent videos; it is never a fixed number. A channel
with fewer than 5 videos is not judged (too little data), so the watch cannot flag 8 of 8.
"""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy.orm import Session

from core.ai.runner import HelperRunner
from core.connectors.factory import resolve_connector
from core.connectors.real.delivery_media import YouTubeRealConnector
from core.db.models import ContentCompetitor, ContentOutlier, FindRecord
from core.models.scope import require_client_id, scoped_select, verify_client_record
from pillars.content.studio import youtube_client as yt
from pillars.content.studio.common import (
    MEDIAN_WINDOW,
    OUTLIER_MULTIPLIER,
    PILLAR,
    WATCH_RUN,
    channel_median,
    clean_copy,
    finish_run,
    iso,
    parse_iso,
    platform_label,
    start_run,
)

MIN_VIDEOS_FOR_MEDIAN = 5
MANUAL_PLATFORMS = ("instagram", "tiktok", "linkedin", "x", "facebook")


# ---------------------------------------------------------------- competitors CRUD


def competitor_dict(c: ContentCompetitor) -> dict[str, Any]:
    return {
        "id": c.id,
        "platform": c.platform,
        "platform_label": platform_label(c.platform),
        "profile_handle": c.profile_handle,
        "profile_url": c.profile_url,
        "median_views": int(c.median_views_24h or 0),
        "notes": c.notes,
        "created_at": iso(c.created_at),
    }


def list_competitors(db: Session, client_id: str) -> list[dict[str, Any]]:
    cid = require_client_id(client_id)
    rows = db.scalars(scoped_select(ContentCompetitor, cid).order_by(ContentCompetitor.id)).all()
    return [competitor_dict(c) for c in rows]


def add_competitor(db: Session, client_id: str, payload: dict[str, Any]) -> ContentCompetitor:
    cid = require_client_id(client_id)
    platform = str(payload.get("platform") or "youtube").lower().strip()
    handle = str(payload.get("profile_handle") or payload.get("handle") or "").strip()
    url = str(payload.get("profile_url") or "").strip()
    if not handle and url:
        handle = yt.handle_from(url) or url.rstrip("/").rsplit("/", 1)[-1]
    if not handle:
        raise ValueError("Add the competitor's handle or profile link.")
    exists = db.scalars(
        scoped_select(ContentCompetitor, cid, ContentCompetitor.platform == platform, ContentCompetitor.profile_handle == handle)
    ).first()
    if exists:
        return exists
    if not url and platform == "youtube" and handle.startswith("@"):
        url = f"https://www.youtube.com/{handle}"
    # median starts at 0 = "not measured yet" (never a made-up default)
    row = ContentCompetitor(entity_id=cid, platform=platform, profile_handle=handle[:128], profile_url=url[:1024], median_views_24h=0, notes=str(payload.get("notes") or "")[:2000])
    db.add(row)
    db.flush()
    return row


def delete_competitor(db: Session, client_id: str, competitor_id: int) -> int:
    row = verify_client_record(db, ContentCompetitor, competitor_id, require_client_id(client_id))
    if row is None:
        raise KeyError("Competitor not found.")
    db.delete(row)
    db.flush()
    return competitor_id


# ---------------------------------------------------------------- video storage


def _store_videos(db: Session, cid: str, comp: ContentCompetitor, videos: list[dict[str, Any]], origin: str) -> int:
    stored = 0
    for v in videos:
        vid = str(v.get("video_id") or v.get("url") or "").strip()
        if not vid:
            continue
        ext = f"video:{comp.platform}:{vid}"[:256]
        row = db.scalars(scoped_select(FindRecord, cid, FindRecord.platform == comp.platform, FindRecord.external_id == ext)).first()
        raw = {
            "kind": "competitor_video",
            "competitor_id": comp.id,
            "handle": comp.profile_handle,
            "views": int(v.get("views") or 0),
            "published_at": str(v.get("published_at") or ""),
            "published_days_ago": v.get("published_days_ago"),
        }
        if row is None:
            row = FindRecord(client_id=cid, pillar=PILLAR, platform=comp.platform, external_id=ext, url=str(v.get("url") or "")[:1024], title=str(v.get("title") or "")[:512], origin=origin, raw_json=raw)
            db.add(row)
            stored += 1
        else:
            row.raw_json = {**(row.raw_json or {}), **raw}
            row.title = str(v.get("title") or row.title)[:512]
    db.flush()
    return stored


def add_manual_videos(db: Session, client_id: str, competitor_id: int, rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Paste recent posts for Instagram / TikTok (no allowed API): title, url, views, posted date."""
    cid = require_client_id(client_id)
    comp = verify_client_record(db, ContentCompetitor, competitor_id, cid)
    if comp is None:
        raise KeyError("Competitor not found.")
    clean: list[dict[str, Any]] = []
    for r in rows:
        url = str(r.get("url") or "").strip()
        try:
            views = int(str(r.get("views") or "0").replace(",", "").strip() or 0)
        except ValueError as exc:
            raise ValueError(f"Views must be a number (got '{r.get('views')}').") from exc
        if not url:
            raise ValueError("Each pasted video needs its link.")
        clean.append({"video_id": url, "url": url, "title": str(r.get("title") or url)[:512], "views": views, "published_at": str(r.get("published_at") or "")})
    stored = _store_videos(db, cid, comp, clean, "manual")
    return {"competitor_id": comp.id, "added": stored, "pasted": len(clean)}


def parse_pasted_videos(text: str) -> list[dict[str, Any]]:
    """One video per line: ``link, views, title`` (tabs or commas). Lines without a link are skipped."""
    out: list[dict[str, Any]] = []
    for line in (text or "").splitlines():
        parts = [p.strip() for p in re.split(r"\t|,(?=\s*\S)", line) if p.strip()]
        url = next((p for p in parts if p.startswith("http")), "")
        if not url:
            continue
        nums = [p for p in parts if re.fullmatch(r"[\d,\.]+[kKmM]?", p)]
        views = 0
        if nums:
            n = nums[0].replace(",", "")
            mult = 1000 if n[-1:] in "kK" else 1_000_000 if n[-1:] in "mM" else 1
            views = int(float(n.rstrip("kKmM")) * mult)
        title = next((p for p in parts if p != url and p not in nums), url)
        out.append({"url": url, "views": views, "title": title})
    return out


def _stored_videos(db: Session, cid: str, comp: ContentCompetitor) -> list[dict[str, Any]]:
    rows = db.scalars(scoped_select(FindRecord, cid, FindRecord.pillar == PILLAR, FindRecord.platform == comp.platform)).all()
    vids = []
    for r in rows:
        raw = r.raw_json or {}
        if raw.get("kind") != "competitor_video" or raw.get("competitor_id") != comp.id:
            continue
        posted = parse_iso(raw.get("published_at")) or r.created_at
        vids.append({"video_id": r.external_id, "url": r.url, "title": r.title, "views": int(raw.get("views") or 0), "posted": posted, "origin": r.origin})
    vids.sort(key=lambda v: v["posted"].timestamp() if v["posted"] else 0, reverse=True)
    return vids


# ---------------------------------------------------------------- source selection


def _fetch_for_competitor(db: Session, cid: str, comp: ContentCompetitor, *, use_rss: bool) -> tuple[list[dict[str, Any]], str, list[str]]:
    """Return (videos newest first, origin, warnings)."""
    warnings: list[str] = []
    if comp.platform == "youtube":
        conn = resolve_connector(db, cid, "youtube")
        if isinstance(conn, YouTubeRealConnector):
            try:
                return yt.fetch_channel_videos_api(conn.api_key, comp.profile_url or comp.profile_handle, limit=MEDIAN_WINDOW), "live", warnings
            except yt.YouTubeReadError as exc:
                warnings.append(f"{comp.profile_handle}: {exc}")
        if use_rss:
            target_ref = comp.profile_url or comp.profile_handle
            if yt.channel_id_from(target_ref) or yt.handle_from(target_ref):
                try:
                    return yt.fetch_channel_videos_rss(target_ref), "live", warnings
                except yt.YouTubeReadError as exc:
                    warnings.append(f"{comp.profile_handle}: {exc}")
        practice = conn if not isinstance(conn, YouTubeRealConnector) else None
        if practice is None:
            from core.connectors.practice.client import PracticeConnector

            practice = PracticeConnector("youtube")
        res = practice.fetch(client_id=cid, params={"limit": 50})
        for ch in res.items:
            if str(ch.get("profile_handle", "")).lower() == comp.profile_handle.lower():
                vids = sorted(ch.get("videos") or [], key=lambda v: int(v.get("published_days_ago") or 0))
                return vids, "sample", warnings + ["Practice: recorded channel stats, not live."]
        return [], "sample", warnings + [f"{comp.profile_handle}: no live key and no recorded practice data for this channel."]
    # Instagram / TikTok / others: only what the team pasted
    return [], "manual", warnings


# ---------------------------------------------------------------- decode


def _decode_rules(title: str) -> tuple[str, str]:
    t = title.lower()
    if "?" in title or t.startswith(("why", "how", "what", "should")):
        hook = "Question hook: opens on the exact question the viewer has."
    elif re.search(r"\b\d+\b", t):
        hook = "Number hook: a specific count or result in the first line."
    elif any(w in t for w in ("mistake", "wrong", "stop", "never", "avoid")):
        hook = "Warning hook: names a mistake the viewer is probably making."
    elif any(w in t for w in ("teardown", "breakdown", "inside", "behind")):
        hook = "Teardown hook: promises a look inside a real example."
    else:
        hook = "Direct claim hook: states the outcome up front."
    fmt = "Short talking head with on-screen text; one idea, proof shown on screen, clear next step."
    if any(w in t for w in ("teardown", "breakdown", "episode")):
        fmt = "Series format: same structure each episode, screen recording with voice over."
    return hook, fmt


def decode_outlier(
    db: Session,
    cid: str,
    *,
    title: str,
    handle: str,
    platform: str,
    multiplier: float,
    transcript: str = "",
    prefer_real: bool = True,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "title": title,
        "handle": handle,
        "channel": platform,
        "outlier_multiplier": multiplier,
        "task": "Decode the hook and format of this above-median video.",
    }
    if transcript:
        payload["transcript_excerpt"] = transcript[:1500]
    out, ai_mode, warnings = HelperRunner(db, cid).run_with_meta(
        "competitor_watcher",
        payload,
        prefer_real=prefer_real,
    )
    items = out.get("items") or []
    hook, fmt = _decode_rules(title)
    if items and isinstance(items[0], dict) and (items[0].get("hook_pattern") or items[0].get("format_notes")):
        hook = str(items[0].get("hook_pattern") or hook)
        fmt = str(items[0].get("format_notes") or fmt)
        source = ai_mode
    else:
        source = "rules"  # practice helper returned no decode: plain rules from the title
    return {"hook_pattern": clean_copy(hook), "format_notes": clean_copy(fmt), "ai_mode": ai_mode if source != "rules" else "practice", "warnings": warnings}


# ---------------------------------------------------------------- outliers


def find_outliers(videos: list[dict[str, Any]], *, multiplier: float = OUTLIER_MULTIPLIER, window: int = MEDIAN_WINDOW) -> tuple[float, list[dict[str, Any]], str]:
    """Pure: (median, outliers, note). Videos newest first; only the last ``window`` are judged."""
    recent = videos[:window]
    if len(recent) < MIN_VIDEOS_FOR_MEDIAN:
        return 0.0, [], f"Only {len(recent)} video(s); need at least {MIN_VIDEOS_FOR_MEDIAN} to judge against the channel median."
    med = channel_median([int(v.get("views") or 0) for v in recent], window)
    if med <= 0:
        return med, [], "Channel median is zero; nothing to compare."
    hits = []
    for v in recent:
        ratio = round(int(v.get("views") or 0) / med, 2)
        if ratio >= multiplier:
            hits.append({**v, "multiplier": ratio})
    return med, hits, ""


def watch_competitor(db: Session, client_id: str, comp: ContentCompetitor, *, use_rss: bool = False, prefer_real: bool = True) -> dict[str, Any]:
    cid = require_client_id(client_id)
    fetched, origin, warnings = _fetch_for_competitor(db, cid, comp, use_rss=use_rss)
    if fetched:
        _store_videos(db, cid, comp, fetched, origin)
        videos = fetched
    else:
        videos = _stored_videos(db, cid, comp)
        if videos:
            origin = videos[0].get("origin") or origin
    med, hits, note = find_outliers(videos)
    if note:
        warnings.append(f"{comp.profile_handle}: {note}")
    if med > 0:
        comp.median_views_24h = round(med)
    saved: list[dict[str, Any]] = []
    for h in hits:
        url = str(h.get("url") or "")
        row = db.scalars(scoped_select(ContentOutlier, cid, ContentOutlier.video_url == url)).first() if url else None
        if row is None:
            transcript, why = (
                yt.fetch_video_transcript_with_reason(str(h.get("video_id") or url), max_chars=1500)
                if origin == "live" and comp.platform == "youtube"
                else ("", "")
            )
            if why:
                msg = f"{comp.profile_handle}: transcript unavailable ({why}); decoded from the title only."
                if msg not in warnings:
                    warnings.append(msg)
            dec = decode_outlier(
                db,
                cid,
                title=str(h.get("title") or ""),
                handle=comp.profile_handle,
                platform=comp.platform,
                multiplier=h["multiplier"],
                transcript=transcript,
                prefer_real=prefer_real,
            )
            row = ContentOutlier(
                entity_id=cid, profile_handle=comp.profile_handle, platform=comp.platform, video_title=str(h.get("title") or "")[:512],
                video_url=url[:1024], views_24h=int(h.get("views") or 0), outlier_multiplier=h["multiplier"],
                hook_pattern=dec["hook_pattern"], format_notes=f"{dec['format_notes']}\n[source:{origin}] [decode:{dec['ai_mode']}]",
            )
            db.add(row)
        else:
            row.views_24h = int(h.get("views") or 0)
            row.outlier_multiplier = h["multiplier"]
        db.flush()
        saved.append(outlier_dict(row))
    return {
        "competitor_id": comp.id,
        "handle": comp.profile_handle,
        "platform": comp.platform,
        "origin": origin,
        "videos_checked": min(len(videos), MEDIAN_WINDOW),
        "median_views": round(med),
        "outliers": saved,
        "warnings": warnings,
    }


def run_competitor_watch(db: Session, client_id: str, *, use_rss: bool = False, prefer_real: bool = True, trigger: str = "button") -> dict[str, Any]:
    cid = require_client_id(client_id)
    run = start_run(db, cid, WATCH_RUN, trigger)
    comps = db.scalars(scoped_select(ContentCompetitor, cid).order_by(ContentCompetitor.id)).all()
    per: list[dict[str, Any]] = []
    warnings: list[str] = []
    checked = outliers = 0
    for comp in comps:
        res = watch_competitor(db, cid, comp, use_rss=use_rss, prefer_real=prefer_real)
        per.append(res)
        warnings += res["warnings"]
        checked += res["videos_checked"]
        outliers += len(res["outliers"])
    summary = f"Checked {checked} videos across {len(comps)} channel(s); {outliers} beat their own channel median by {OUTLIER_MULTIPLIER}x or more."
    if not comps:
        summary = "No competitors yet. Add a channel to watch."
    finish_run(run, counts={"found": checked, "qualified": outliers, "channels": len(comps)}, warnings=warnings, summary=summary)
    return {"run_id": run.id, "summary": summary, "channels": per, "warnings": warnings, "counts": run.counts_json}


def outlier_dict(o: ContentOutlier) -> dict[str, Any]:
    notes = o.format_notes or ""
    src = re.search(r"\[source:(\w+)\]", notes)
    dec = re.search(r"\[decode:(\w+)\]", notes)
    return {
        "id": o.id,
        "profile_handle": o.profile_handle,
        "platform": o.platform,
        "platform_label": platform_label(o.platform),
        "video_title": o.video_title,
        "video_url": o.video_url,
        "views": o.views_24h,
        "multiplier": o.outlier_multiplier,
        "hook_pattern": o.hook_pattern,
        "format_notes": re.sub(r"\s*\[(source|decode):\w+\]", "", notes).strip(),
        "origin": src.group(1) if src else "sample",
        "ai_mode": dec.group(1) if dec else "practice",
        "created_at": iso(o.created_at),
    }


def list_outliers(db: Session, client_id: str, limit: int = 50) -> list[dict[str, Any]]:
    cid = require_client_id(client_id)
    rows = db.scalars(scoped_select(ContentOutlier, cid).order_by(ContentOutlier.outlier_multiplier.desc(), ContentOutlier.id.desc()).limit(limit)).all()
    return [outlier_dict(o) for o in rows]


def add_practice_competitors(db: Session, client_id: str) -> list[dict[str, Any]]:
    """Add the recorded practice channels for this client (labelled practice) so the flow can be seen."""
    from core.connectors.practice.client import PracticeConnector

    cid = require_client_id(client_id)
    res = PracticeConnector("youtube").fetch(client_id=cid, params={"limit": 50})
    added = []
    for ch in res.items:
        row = add_competitor(db, cid, {"platform": "youtube", "profile_handle": ch.get("profile_handle"), "profile_url": ch.get("profile_url", ""), "notes": "Practice channel (recorded stats)"})
        added.append(competitor_dict(row))
    return added


OEMBED_MAX_LOOKUPS = 10

_SUGGEST_SITES: dict[str, list[str]] = {
    "youtube": ["youtube.com"],
    "x": ["x.com"],
    "linkedin": ["linkedin.com"],
    "instagram": ["instagram.com"],
    "tiktok": ["tiktok.com"],
}


def _resolve_youtube_oembed(url: str) -> tuple[str, str, str]:
    """Turn a YouTube watch/shorts URL into (handle_or_url_slug, author_url, author_name) via free oEmbed."""
    try:
        import urllib.parse
        import httpx

        api_url = "https://www.youtube.com/oembed?url=" + urllib.parse.quote(url, safe="") + "&format=json"
        with httpx.Client(timeout=3.5, follow_redirects=True) as client:
            resp = client.get(api_url)
            if resp.status_code != 200:
                return "", "", ""
            data = resp.json()
            author_url = str(data.get("author_url") or "").strip()
            author_name = str(data.get("author_name") or "").strip()
            if "@" in author_url:
                return "@" + author_url.split("@", 1)[1].strip("/"), author_url, author_name
            if "/channel/" in author_url:
                cid_part = author_url.split("/channel/", 1)[1].strip("/")
                return cid_part, author_url, author_name
    except Exception:  # noqa: BLE001
        return "", "", ""
    return "", "", ""


def _extract_handle_and_url(platform: str, url: str, title: str, snippet: str = "") -> tuple[str, str]:
    u = (url or "").strip()
    if platform == "youtube":
        m = re.search(r"(https?://(?:www\.)?youtube\.com/@[A-Za-z0-9._-]+)", u)
        if m:
            h = "@" + m.group(1).split("@", 1)[1]
            return h, m.group(1)
        m2 = re.search(r"(https?://(?:www\.)?youtube\.com/channel/(UC[0-9A-Za-z_-]{22}))", u)
        if m2:
            return m2.group(2), m2.group(1)
        return "", ""  # watch/shorts links are resolved in parallel by suggest_competitors
    if platform == "x":
        m = re.search(r"https?://(?:www\.)?(?:x|twitter)\.com/([A-Za-z0-9_]{2,30})(?:/|$)", u)
        if m and m.group(1).lower() not in ("home", "explore", "search", "i", "intent"):
            return f"@{m.group(1)}", f"https://x.com/{m.group(1)}"
        return "", ""
    if platform == "linkedin":
        m = re.search(r"(https?://(?:www\.)?linkedin\.com/(?:in|company)/[A-Za-z0-9_-]+)", u)
        if m:
            slug = m.group(1).rstrip("/").rsplit("/", 1)[-1]
            return slug, m.group(1)
        mp = re.search(r"https?://(?:www\.)?linkedin\.com/posts/([A-Za-z0-9-]+?)_", u)
        if mp:
            slug = mp.group(1)
            return slug, f"https://www.linkedin.com/in/{slug}"
        return "", ""
    if platform == "instagram":
        m = re.search(r"https?://(?:www\.)?instagram\.com/([A-Za-z0-9._]{2,30})(?:/|$)", u)
        if m and m.group(1).lower() not in ("p", "reel", "reels", "explore", "stories", "popular", "accounts", "about", "directory"):
            return f"@{m.group(1)}", f"https://www.instagram.com/{m.group(1)}"
        mh = re.search(r"@([A-Za-z0-9._]{2,30})", f"{title} {snippet}")
        if mh and mh.group(1).lower() not in ("popular", "instagram"):
            return f"@{mh.group(1)}", f"https://www.instagram.com/{mh.group(1)}"
        return "", ""
    if platform == "tiktok":
        m = re.search(r"(https?://(?:www\.)?tiktok\.com/@[A-Za-z0-9._]+)", u)
        if m:
            h = "@" + m.group(1).split("@", 1)[1]
            return h, m.group(1)
        return "", ""
    slug = re.sub(r"[^a-zA-Z0-9_]+", "-", title).strip("-").lower()[:32]
    return slug, u


def suggest_competitors(
    db: Session,
    client_id: str,
    *,
    platform: str = "youtube",
    topic: str = "",
    limit: int = 8,
) -> dict[str, Any]:
    """Discover real competitor channels/creators for this client via Web Search API (or practice fallback)."""
    from pillars.communities.communities.search import resolve_backend, search_real
    from pillars.content.studio.common import client_brief
    from pillars.communities.communities.watchlists import SearchQuery

    cid = require_client_id(client_id)
    plat = (platform or "youtube").lower().strip()
    existing = {
        str(c["profile_handle"]).lower()
        for c in list_competitors(db, cid)
        if c.get("platform") == plat
    }
    brief = client_brief(cid)
    raw_topic = (topic or "").strip()
    queries = [raw_topic] if raw_topic else (brief["services"][:2] or [brief["tagline"] or brief["brand"]])
    if plat == "youtube":
        queries = [f"{queries[0]} youtube channel", queries[0]]

    backend = resolve_backend(db, cid)
    warnings: list[str] = []
    suggestions: list[dict[str, Any]] = []
    seen_handles: set[str] = set(existing)

    if backend.mode == "real":
        domains = (
            ["site:linkedin.com/in", "site:linkedin.com/company"]
            if plat == "linkedin"
            else [f"site:{d}" for d in _SUGGEST_SITES.get(plat, ["youtube.com"])]
        )
        hits: list[Any] = []
        for q_text in queries:
            sq = SearchQuery(q=q_text, keyword=q_text, sites=domains, freshness_days=365)
            found, w = search_real(backend, sq, limit=12)
            warnings.extend(w)
            hits.extend(found)
        resolved: dict[str, tuple[str, str]] = {}
        if plat == "youtube":
            watch_urls = list(dict.fromkeys(h.url for h in hits if ("/watch" in h.url or "/shorts/" in h.url)))[:OEMBED_MAX_LOOKUPS]
            if watch_urls:
                from concurrent.futures import ThreadPoolExecutor

                with ThreadPoolExecutor(max_workers=6) as pool:
                    for url, (h_name, auth_url, _n) in zip(watch_urls, pool.map(_resolve_youtube_oembed, watch_urls), strict=True):
                        if h_name:
                            resolved[url] = (h_name, auth_url)
        for h in hits:
            handle, prof_url = resolved.get(h.url) or _extract_handle_and_url(plat, h.url, h.title, h.snippet)
            if not handle or handle.lower() in seen_handles:
                continue
            seen_handles.add(handle.lower())
            suggestions.append({
                "platform": plat,
                "platform_label": platform_label(plat),
                "profile_handle": handle,
                "profile_url": prof_url,
                "title": h.title[:120],
                "notes": (h.snippet or h.title)[:180],
                "origin": "live",
            })
            if len(suggestions) >= limit:
                break
        return {"mode": "real", "platform": plat, "suggestions": suggestions, "warnings": warnings}

    # Practice fallback when Web Search API is not connected. Sample channels exist only for YouTube;
    # for other platforms return nothing rather than YouTube channels under the wrong platform.
    if plat != "youtube":
        warnings.append(
            f"Web search is not connected, so {platform_label(plat)} creators cannot be found. Add a Tavily key in Settings > Connections."
        )
        return {"mode": "practice", "platform": plat, "suggestions": [], "warnings": warnings}
    from core.connectors.practice.client import PracticeConnector

    res = PracticeConnector("youtube").fetch(client_id=cid, params={"limit": 20})
    for ch in res.items:
        h_name = str(ch.get("profile_handle") or "").strip()
        if not h_name or h_name.lower() in seen_handles:
            continue
        seen_handles.add(h_name.lower())
        suggestions.append({
            "platform": "youtube",
            "platform_label": "YouTube",
            "profile_handle": h_name,
            "profile_url": str(ch.get("profile_url") or ""),
            "title": h_name,
            "notes": "Sample competitor channel (connect Web Search API for live discovery)",
            "origin": "sample",
        })
        if len(suggestions) >= limit:
            break
    warnings.append("Web search is not connected, so these are recorded sample channels, not live results. Add a Tavily key in Settings > Connections.")
    return {"mode": "practice", "platform": plat, "suggestions": suggestions, "warnings": warnings}
