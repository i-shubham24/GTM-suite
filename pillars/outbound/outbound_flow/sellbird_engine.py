"""Sellbird-inspired zero-cost outbound helpers:

1. 3-page company website reader (/, /about, /contact) for facts, signals, and public emails ($0, no LLM).
2. Free DNS MX + optional Reoon email verifier (no Hunter paid key required).
3. Web company discovery via Tavily + site reader feeding directly into pull_and_verify_leads.
"""

from __future__ import annotations

import html as html_lib
import os
import re
from typing import Any
from urllib.parse import urlparse

import httpx
from sqlalchemy.orm import Session

from core.models.scope import require_client_id
from pillars.outbound.outbound_flow.icp import get_icp, list_icps
from pillars.outbound.outbound_flow.leads import extract_clean_facts, pull_and_verify_leads

# Patched in tests if needed.
HttpClient = httpx.Client

_TAG_RE = re.compile(r"<!--[\s\S]*?-->|<(?P<tag>script|style|noscript|svg|template)\b[\s\S]*?</(?P=tag)>|<[^>]+>", re.I)
_TITLE_RE = re.compile(r"<title[^>]*>([\s\S]*?)</title>", re.I)
_EMAIL_FIND_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_BLOCKED_DOMAINS = frozenset({
    "linkedin.com", "facebook.com", "twitter.com", "x.com", "instagram.com", "youtube.com",
    "clutch.co", "g2.com", "capterra.com", "goodfirms.co", "sortlist.com", "wikipedia.org",
    "reddit.com", "quora.com", "medium.com", "forbes.com", "techcrunch.com", "indeed.com",
})
_IGNORE_EMAIL_SUBSTR = ("sentry", "wixpress", "example.com", "example.org", "noreply", "no-reply", "donotreply", ".png", ".jpg", ".webp", ".svg")
_SIGNAL_WORDS = ("hiring", "careers", "react", "shopify", "wordpress", "next.js", "mobile app", "saas", "agency", "remote", "book a demo", "contact us")


def _clean_html_text(raw_html: str) -> str:
    txt = html_lib.unescape(_TAG_RE.sub(" ", raw_html or ""))
    return re.sub(r"\s+", " ", txt).strip()


def _extract_domain(url: str) -> str:
    parsed = urlparse(url if "://" in url else f"https://{url}")
    host = (parsed.netloc or parsed.path.split("/")[0]).lower().split(":")[0]
    return host.removeprefix("www.")


def verify_email_mx_free(email: str) -> tuple[bool, str, dict[str, Any]]:
    """Verify email syntax + live DNS MX record (+ optional Reoon free-tier check)."""
    clean = (email or "").strip().lower()
    if not clean or "@" not in clean or "." not in clean.split("@")[-1]:
        return False, "invalid_syntax", {"detail": "Malformed email"}
    domain = clean.split("@", 1)[1]

    reoon_key = os.environ.get("REOON_API_KEY", "").strip()
    if reoon_key:
        try:
            with HttpClient(timeout=8.0) as client:
                r = client.get(
                    "https://emailverifier.reoon.com/api/v1/verify",
                    params={"email": clean, "key": reoon_key, "mode": "quick"},
                )
                if r.status_code == 200:
                    data = r.json() or {}
                    st = str(data.get("status") or "").lower()
                    if st in ("safe", "valid", "role_account"):
                        return True, "verified", {"mode": "reoon", "status": st}
                    if st in ("invalid", "disposable", "spamtrap"):
                        return False, st, {"mode": "reoon", "status": st}
        except Exception:  # noqa: BLE001
            pass

    try:
        import dns.resolver  # type: ignore[import-not-found]

        answers = dns.resolver.resolve(domain, "MX", lifetime=4.0)
        mx_hosts = [str(rdata.exchange).rstrip(".") for rdata in answers]
        if mx_hosts:
            return True, "verified", {"mode": "mx_free", "mx": mx_hosts[:3]}
        return False, "no_mx", {"mode": "mx_free"}
    except Exception as exc:  # noqa: BLE001
        return False, "mx_lookup_failed", {"mode": "mx_free", "error": str(exc)[:100]}


MAX_PAGE_BYTES = 150_000
_EMAIL_JUNK_PREFIX = re.compile(r"^(?:u00[0-9a-f]{2}|%[0-9a-f]{2}|x3[ce])+", re.IGNORECASE)
_ASSET_SUFFIX = re.compile(r"\.(?:png|jpe?g|gif|webp|avif|svg|ico|bmp|css|js)$", re.IGNORECASE)


def _guard_public_request(request: httpx.Request) -> None:
    from core.browser.crawler import _validate_public_url

    _validate_public_url(str(request.url))


def _read_html(client: httpx.Client, url: str, headers: dict[str, str]) -> str | None:
    """GET an HTML page, reading at most MAX_PAGE_BYTES. None for errors and non-HTML responses."""
    with client.stream("GET", url, headers=headers) as resp:
        if resp.status_code >= 400:
            return None
        ctype = resp.headers.get("content-type", "").lower()
        if ctype and "html" not in ctype and "text" not in ctype:
            return None
        chunks: list[bytes] = []
        size = 0
        for chunk in resp.iter_bytes():
            chunks.append(chunk)
            size += len(chunk)
            if size >= MAX_PAGE_BYTES:
                break
        return b"".join(chunks)[:MAX_PAGE_BYTES].decode(resp.encoding or "utf-8", errors="replace")


def _same_site(host: str, domain: str) -> bool:
    host, domain = (host or "").lower().strip("."), (domain or "").lower().strip(".")
    return bool(host and domain) and (host == domain or host.endswith("." + domain))


def _clean_email(raw: str) -> str:
    low = _EMAIL_JUNK_PREFIX.sub("", (raw or "").strip().lower())
    return "" if _ASSET_SUFFIX.search(low) else low


def read_company_site(website_url: str, *, timeout: float = 4.5) -> dict[str, Any]:
    """Sellbird-style 3-page lightweight reader (/, /about, /contact): $0, zero LLM calls."""
    domain = _extract_domain(website_url)
    if not domain:
        return {"domain": "", "title": "", "facts": [], "signals": [], "emails": []}
    base = f"https://{domain}"
    pages = [base, f"{base}/about", f"{base}/contact"]
    headers = {"User-Agent": "GTM-Suite/1.0 (company site reader)"}

    titles: list[str] = []
    facts: list[str] = []
    signals: list[str] = []
    emails: list[str] = []
    seen_emails: set[str] = set()

    try:
        # Every request, including each redirect hop, must go to a public host: search results
        # are untrusted and a redirect to 169.254.169.254 or gtm-db must never be followed.
        with HttpClient(
            timeout=timeout, follow_redirects=True, max_redirects=3, event_hooks={"request": [_guard_public_request]}
        ) as client:
            for page_url in pages:
                try:
                    body = _read_html(client, page_url, headers)
                    if body is None:
                        continue
                    tm = _TITLE_RE.search(body)
                    if tm and not titles:
                        t = re.sub(r"\s+", " ", html_lib.unescape(tm.group(1))).strip()[:140]
                        if t:
                            titles.append(t)

                    for em in _EMAIL_FIND_RE.findall(body):
                        low = _clean_email(em)
                        if not low or any(bad in low for bad in _IGNORE_EMAIL_SUBSTR):
                            continue
                        # Only the company's own addresses: a store page also shows support@shopify.com,
                        # which would set the lead's domain to the platform and block every other store.
                        if _same_site(low.rsplit("@", 1)[-1], domain) and low not in seen_emails:
                            seen_emails.add(low)
                            emails.append(low)

                    clean = _clean_html_text(body)
                    for kw in _SIGNAL_WORDS:
                        if kw in clean.lower() and kw not in signals:
                            signals.append(kw)
                    if clean and len(facts) < 2:
                        for sent in extract_clean_facts(html_lib.unescape(body), max_facts=2):
                            if sent not in facts:
                                facts.append(sent)
                                if len(facts) >= 2:
                                    break
                except Exception:  # noqa: BLE001
                    continue
    except Exception:  # noqa: BLE001
        pass

    return {
        "domain": domain,
        "title": titles[0] if titles else domain,
        "facts": facts[:3],
        "signals": signals[:6],
        "emails": emails[:4],
    }


def discover_companies_web(
    db: Session,
    client_id: str,
    *,
    icp_id: int | None = None,
    limit: int = 8,
    prefer_real_ai: bool = True,
) -> dict[str, Any]:
    """Find real target companies matching ICP via Tavily, read their sites, MX-verify emails, and score."""
    from pillars.communities.communities.search import resolve_backend, search_real
    from pillars.communities.communities.watchlists import SearchQuery

    cid = require_client_id(client_id)
    icp = get_icp(db, cid, icp_id) if icp_id is not None else next(
        (x for x in list_icps(db, cid) if x.get("active")),
        (list_icps(db, cid) or [None])[0],
    )

    backend = resolve_backend(db, cid)
    if backend.mode != "real":
        raise ValueError("Web Search API (Tavily/Brave) is not connected. Add TAVILY_API_KEY or use Import / Paste leads.")

    industries = list((icp or {}).get("industries") or ["SaaS", "ecommerce"])[:2]
    signals = list((icp or {}).get("signals") or ["web app", "Shopify"])[:2]
    regions = list((icp or {}).get("regions") or ["United States"])[:1]
    queries = [
        f'"{industries[0]}" {signals[0]} company {regions[0]} contact',
        f'"{industries[-1]}" hiring engineering OR website agency {regions[0]}',
    ]

    discovered: list[dict[str, Any]] = []
    seen_domains: set[str] = set()
    warnings: list[str] = []

    for q in queries:
        hits, w = search_real(backend, SearchQuery(q=q, keyword=q, sites=[], freshness_days=365), limit=max(8, limit * 2))
        warnings.extend(w)
        for h in hits:
            dom = _extract_domain(h.url)
            if not dom or dom in seen_domains or any(_same_site(dom, b) for b in _BLOCKED_DOMAINS):
                continue
            seen_domains.add(dom)
            site = read_company_site(h.url)
            emails = site.get("emails") or []
            best_email = ""
            email_ok = False
            ver_status = "missing"
            for candidate in emails:
                ok, st, _ = verify_email_mx_free(candidate)
                if ok:
                    best_email = candidate
                    email_ok = True
                    ver_status = st
                    break
            if not best_email:
                # Keep company row skipped with clear missing email reason rather than guessing fake emails
                ver_status = "missing"

            fact_list = site.get("facts") or ([h.snippet[:160]] if h.snippet else [])
            sig_list = site.get("signals") or []
            discovered.append({
                "company_name": (site.get("title") or h.title or dom).split("|")[0].split("-")[0].strip()[:120],
                "website": f"https://{dom}",
                "domain": dom,
                "contact_name": "",
                "title": "Team / Decision Maker",
                "email": best_email,
                "email_verified": email_ok,
                "email_status": ver_status if email_ok else "unverified",
                "industry": industries[0],
                "country": regions[0],
                "signals": "; ".join(fact_list[:2] + sig_list[:3])[:400],
                "facts": fact_list,
                "origin": "live",
            })
            if len(discovered) >= limit:
                break
        if len(discovered) >= limit:
            break

    res = pull_and_verify_leads(
        db,
        cid,
        icp_id=icp["id"] if icp else None,
        prospects=discovered,
        limit=limit,
        trigger="web_discover",
        prefer_real_ai=prefer_real_ai,
    )
    res["discovered_sites"] = len(discovered)
    res["warnings"] = list(res.get("warnings") or []) + warnings
    return res
