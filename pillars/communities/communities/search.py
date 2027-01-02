"""Web search for the Finder: Brave (primary) / Tavily (fallback) when the connection is real and healthy,
otherwise recorded practice results from ``fixtures/search_results.jsonl``.

We call the search APIs here (instead of ``WebSearchRealConnector.fetch``) because the Finder needs the
exact site-filtered query, the freshness window and each result's date, which that connector drops.
Mode selection still goes through ``core.connectors.factory.resolve_connector`` so the Connections page
stays the single switch between practice and real.
"""

from __future__ import annotations

import json
import html
import re
import urllib.parse
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy.orm import Session

from pillars.communities.communities.common import parse_age, utcnow
from pillars.communities.communities.watchlists import SearchQuery

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"
SEARCH_FIXTURE = FIXTURES_DIR / "search_results.jsonl"

# Tests monkeypatch this to avoid real HTTP.
HttpClient = httpx.Client

_STOP = frozenset({"the", "and", "for", "with", "that", "this", "from", "your", "have", "need", "looking", "recommend", "hire", "site", "com"})


@dataclass
class SearchHit:
    url: str
    title: str
    snippet: str
    published_at: datetime | None
    origin: str  # live | sample
    engine: str  # brave | tavily | practice
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass
class SearchBackend:
    mode: str  # real | practice
    brave_key: str = ""
    tavily_key: str = ""
    detail: str = ""


def resolve_backend(db: Session, client_id: str) -> SearchBackend:
    """Real only when the search_api connection is in real mode, has a key and passed a live check."""
    try:
        from core.connectors.factory import resolve_connector
        from core.connectors.real import WebSearchRealConnector

        conn = resolve_connector(db, client_id, "search_api")
        if isinstance(conn, WebSearchRealConnector) and (conn.brave_key or conn.tavily_key):
            return SearchBackend(mode="real", brave_key=conn.brave_key, tavily_key=conn.tavily_key, detail="Brave" if conn.brave_key else "Tavily")
        return SearchBackend(mode="practice", detail="Search API not connected; using recorded practice threads.")
    except Exception as exc:  # noqa: BLE001
        return SearchBackend(mode="practice", detail=f"Search API check failed ({str(exc)[:80]}); using practice threads.")


# ---------------------------------------------------------------- real


def _brave(client: Any, key: str, query: SearchQuery, limit: int, now: datetime) -> list[SearchHit]:
    resp = client.get(
        "https://api.search.brave.com/res/v1/web/search",
        params={"q": query.q, "count": min(20, limit), "freshness": query.brave_freshness},
        headers={"X-Subscription-Token": key, "Accept": "application/json"},
    )
    resp.raise_for_status()
    hits: list[SearchHit] = []
    for r in (resp.json().get("web", {}) or {}).get("results", [])[:limit]:
        url = str(r.get("url") or "")
        if not url:
            continue
        published = parse_age(r.get("page_age"), now) or parse_age(r.get("age"), now)
        hits.append(SearchHit(url=url, title=str(r.get("title") or ""), snippet=re.sub(r"<[^>]+>", "", str(r.get("description") or "")), published_at=published, origin="live", engine="brave", raw={"age": r.get("age"), "page_age": r.get("page_age")}))
    return hits


def _tavily(client: Any, key: str, query: SearchQuery, limit: int, now: datetime) -> list[SearchHit]:
    include_domains = [
        s.removeprefix("site:").strip("/")
        for s in (query.sites or [])
        if s and s.startswith("site:")
    ]
    clean_query = (query.keyword or query.q or "").strip()
    payload: dict[str, Any] = {
        "api_key": key,
        "query": clean_query,
        "max_results": min(15, limit),
        "time_range": query.tavily_time_range,
        "search_depth": "basic",
    }
    if include_domains:
        payload["include_domains"] = include_domains
    resp = client.post("https://api.tavily.com/search", json=payload)
    resp.raise_for_status()
    hits: list[SearchHit] = []
    for r in resp.json().get("results", [])[:limit]:
        url = str(r.get("url") or "")
        if not url:
            continue
        hits.append(SearchHit(url=url, title=str(r.get("title") or ""), snippet=str(r.get("content") or ""), published_at=parse_age(r.get("published_date"), now), origin="live", engine="tavily", raw={"published_date": r.get("published_date")}))
    return hits


def _reddit_time_window(freshness_days: int | None) -> str:
    days = int(freshness_days or 7)
    return "day" if days <= 1 else "week" if days <= 7 else "month" if days <= 31 else "year"


_REDDIT_TRAILER = re.compile(r"\s*submitted by\s+/u/\S+.*$", re.IGNORECASE)


def _reddit_rss(client: Any, query: SearchQuery, limit: int, now: datetime, warnings: list[str] | None = None) -> list[SearchHit]:
    """Fetch fresh public Reddit Atom RSS posts for reddit.com targets or global search.

    Reddit often answers cloud IPs with 429/403 or an HTML block page; each such failure is added
    to `warnings` so a quiet run is not mistaken for "no Reddit threads".
    """
    warn = warnings if warnings is not None else []
    reddit_sites = [s for s in (query.sites or []) if "reddit.com" in s.lower()]
    if not reddit_sites:
        return []
    window = _reddit_time_window(query.freshness_days)
    kw = (query.keyword or "").strip()
    kw_q = urllib.parse.quote_plus(kw) if kw else ""
    urls: list[str] = []
    for s in reddit_sites[:3]:
        m = re.search(r"reddit\.com/r/([A-Za-z0-9_]+)", s, re.I)
        if m and kw_q:
            sub = m.group(1)
            urls.append(f"https://www.reddit.com/r/{sub}/search.rss?q={kw_q}&restrict_sr=1&sort=new&t={window}")
        elif m:
            urls.append(f"https://www.reddit.com/r/{m.group(1)}/new.rss")
    if not urls and kw_q:
        urls.append(f"https://www.reddit.com/search.rss?q={kw_q}&sort=new&t={window}")

    ns = {"atom": "http://www.w3.org/2005/Atom"}
    hits: list[SearchHit] = []
    seen: set[str] = set()
    headers = {"User-Agent": "GTM-Suite/1.0 (communities monitor)"}
    for rss_url in urls:
        try:
            resp = client.get(rss_url, headers=headers)
            status = getattr(resp, "status_code", 200)
            if status != 200:
                msg = f"Reddit RSS returned {status} (Reddit may be rate-limiting this server); Reddit threads may be missing from this run."
                if msg not in warn:
                    warn.append(msg)
                if status == 429:
                    break  # back off: further feeds in this run would be refused too
                continue
            text = getattr(resp, "text", "") or ""
            if not text.lstrip().startswith("<") or text.lstrip()[:15].lower().startswith(("<!doctype", "<html")):
                msg = "Reddit RSS returned a web page instead of a feed (blocked); Reddit threads may be missing from this run."
                if msg not in warn:
                    warn.append(msg)
                continue
            root = ET.fromstring(text)
            for entry in root.findall("atom:entry", ns)[:limit]:
                link_el = entry.find("atom:link", ns)
                href = str(link_el.attrib.get("href", "") if link_el is not None else "").strip()
                if not href or href in seen:
                    continue
                seen.add(href)
                title = html.unescape((entry.findtext("atom:title", default="", namespaces=ns) or "").strip())
                content = (entry.findtext("atom:content", default="", namespaces=ns) or "").strip()
                snippet = html.unescape(re.sub(r"<[^>]+>", " ", content))
                snippet = re.sub(r"\s+", " ", snippet).strip()
                snippet = _REDDIT_TRAILER.sub("", snippet).strip()[:400]
                updated = (entry.findtext("atom:updated", default="", namespaces=ns) or "").strip()
                hits.append(
                    SearchHit(
                        url=href,
                        title=title,
                        snippet=snippet,
                        published_at=parse_age(updated, now),
                        origin="live",
                        engine="reddit_rss",
                        raw={"updated": updated},
                    )
                )
        except Exception:  # noqa: BLE001
            continue
    return hits[:limit]


def search_real(backend: SearchBackend, query: SearchQuery, *, limit: int = 10, now: datetime | None = None) -> tuple[list[SearchHit], list[str]]:
    cur = now or utcnow()
    warnings: list[str] = []
    hits: list[SearchHit] = []
    with HttpClient(timeout=12.0) as client:
        if backend.brave_key:
            try:
                hits = _brave(client, backend.brave_key, query, limit, cur)
            except Exception as exc:  # noqa: BLE001
                warnings.append(f"Brave search failed: {str(exc)[:120]}")
        if not hits and backend.tavily_key:
            try:
                hits = _tavily(client, backend.tavily_key, query, limit, cur)
            except Exception as exc:  # noqa: BLE001
                warnings.append(f"Tavily search failed: {str(exc)[:120]}")
        rss_hits = _reddit_rss(client, query, limit, cur, warnings)
        if rss_hits:
            seen_urls = {h.url.split("?")[0].rstrip("/") for h in hits}
            for rh in rss_hits:
                if rh.url.split("?")[0].rstrip("/") not in seen_urls:
                    hits.append(rh)
                    seen_urls.add(rh.url.split("?")[0].rstrip("/"))
    return hits[:limit], warnings


# ---------------------------------------------------------------- practice


def load_practice_results() -> list[dict[str, Any]]:
    if not SEARCH_FIXTURE.exists():
        return []
    rows: list[dict[str, Any]] = []
    for line in SEARCH_FIXTURE.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def _site_matches(url: str, site: str) -> bool:
    target = site.removeprefix("site:").lower().strip("/")
    bare = re.sub(r"^https?://", "", url.lower())
    bare = re.sub(r"^(www\.|old\.|m\.)", "", bare)
    host_and_path = bare.split("?")[0]
    if "/" in target:
        return host_and_path.startswith(target)
    host = host_and_path.split("/")[0]
    return host == target or host.endswith("." + target)


def _tokens(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9][a-z0-9.+-]{2,}", text.lower()) if t not in _STOP}


def search_practice(query: SearchQuery, *, limit: int = 10, now: datetime | None = None) -> list[SearchHit]:
    """Recorded threads that match the query's site filter and share a keyword token. Deterministic."""
    cur = now or utcnow()
    kw_tokens = _tokens(query.keyword)
    hits: list[SearchHit] = []
    for row in load_practice_results():
        url = str(row.get("url", ""))
        if query.sites and not any(_site_matches(url, s) for s in query.sites):
            continue
        hay = _tokens(f"{row.get('title', '')} {row.get('snippet', '')}")
        if kw_tokens and not (kw_tokens & hay):
            continue
        age_h = row.get("age_hours")
        published = cur - timedelta(hours=float(age_h)) if age_h is not None else None
        hits.append(SearchHit(url=url, title=str(row.get("title", "")), snippet=str(row.get("snippet", "")), published_at=published, origin="sample", engine="practice", raw={"fixture_id": row.get("id"), "labelled_intent": row.get("expected_intent")}))
        if len(hits) >= limit:
            break
    return hits


def run_search(backend: SearchBackend, query: SearchQuery, *, limit: int = 10, now: datetime | None = None) -> tuple[list[SearchHit], list[str]]:
    if backend.mode == "real":
        return search_real(backend, query, limit=limit, now=now)
    return search_practice(query, limit=limit, now=now), []
