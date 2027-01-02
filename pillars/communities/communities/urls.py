"""URL canonicalisation, dedupe keys and honest platform labels (derived from the domain only)."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

# Query parameters that never change which page you land on.
TRACKING_PARAMS: frozenset[str] = frozenset({
    "fbclid", "gclid", "dclid", "msclkid", "mc_cid", "mc_eid", "igshid", "si", "ref", "ref_src", "ref_url",
    "share_id", "rdt", "context", "sort", "trk", "trackingid", "lipi", "original_referer", "_ga", "s", "src",
    "utm_name", "share", "sh", "rcm", "feature", "amp",
})

PLATFORM_LABELS: dict[str, str] = {
    "reddit": "Reddit",
    "quora": "Quora",
    "linkedin": "LinkedIn",
    "indiehackers": "Indie Hackers",
    "hackernews": "Hacker News",
    "stackoverflow": "Stack Overflow",
    "substack": "Substack",
    "discord": "Discord",
    "facebook": "Facebook",
    "x": "X",
    "news": "News",
    "web": "Web",
    "manual": "Pasted text",
}

NEWS_DOMAINS: frozenset[str] = frozenset({
    "techcrunch.com", "theverge.com", "bbc.com", "bbc.co.uk", "nytimes.com", "reuters.com", "forbes.com",
    "bloomberg.com", "cnbc.com", "wsj.com", "theguardian.com", "businessinsider.com", "wired.com",
    "venturebeat.com", "zdnet.com", "engadget.com", "arstechnica.com", "economictimes.indiatimes.com",
    "timesofindia.indiatimes.com", "livemint.com", "inc.com", "entrepreneur.com", "searchengineland.com",
    "searchenginejournal.com", "thenextweb.com", "axios.com", "cnn.com", "apnews.com",
})

STACK_SITES: frozenset[str] = frozenset({"stackoverflow.com", "superuser.com", "serverfault.com", "askubuntu.com", "stackexchange.com"})

_HOST_PREFIXES = ("www.", "m.", "mobile.", "old.", "new.", "np.", "i.", "amp.", "in.", "uk.")


@dataclass(frozen=True)
class CanonicalUrl:
    url: str
    platform: str
    platform_label: str
    dedupe_key: str
    community: str = ""


def _host(netloc: str) -> str:
    host = netloc.lower().split("@")[-1].split(":")[0].strip(".")
    changed = True
    while changed:
        changed = False
        for pre in _HOST_PREFIXES:
            # Keep real subdomains such as "<pub>.substack.com" or "<site>.stackexchange.com".
            if host.startswith(pre) and host.count(".") >= 2:
                host = host[len(pre):]
                changed = True
    return host


def _domain_is(host: str, domain: str) -> bool:
    return host == domain or host.endswith("." + domain)


def platform_for_host(host: str) -> str:
    h = _host(host)
    if _domain_is(h, "reddit.com") or h == "redd.it":
        return "reddit"
    if _domain_is(h, "quora.com"):
        return "quora"
    if _domain_is(h, "linkedin.com") or h == "lnkd.in":
        return "linkedin"
    if _domain_is(h, "indiehackers.com"):
        return "indiehackers"
    if h == "news.ycombinator.com":
        return "hackernews"
    if any(_domain_is(h, s) for s in STACK_SITES):
        return "stackoverflow"
    if _domain_is(h, "substack.com"):
        return "substack"
    if _domain_is(h, "discord.com") or _domain_is(h, "discordapp.com") or h == "discord.gg":
        return "discord"
    if _domain_is(h, "facebook.com") or h in ("fb.com", "fb.me"):
        return "facebook"
    if _domain_is(h, "twitter.com") or _domain_is(h, "x.com"):
        return "x"
    if any(_domain_is(h, d) for d in NEWS_DOMAINS):
        return "news"
    return "web"


def platform_label(platform: str) -> str:
    return PLATFORM_LABELS.get(platform, platform.title() or "Web")


def _short_hash(value: str, n: int = 16) -> str:
    return hashlib.sha1(value.encode("utf-8")).hexdigest()[:n]


def canonicalize(raw_url: str) -> CanonicalUrl:
    """Strip tracking, normalise hosts (old.reddit, m.quora ...), collapse answer/comment URLs to the thread."""
    text = (raw_url or "").strip()
    if not text:
        return CanonicalUrl(url="", platform="manual", platform_label=PLATFORM_LABELS["manual"], dedupe_key="")
    if "://" not in text:
        text = "https://" + text
    parsed = urlparse(text)
    host = _host(parsed.netloc)
    platform = platform_for_host(host)
    path = re.sub(r"/{2,}", "/", parsed.path or "/")
    query_pairs = [
        (k, v) for k, v in parse_qsl(parsed.query, keep_blank_values=False)
        if not k.lower().startswith("utm_") and k.lower() not in TRACKING_PARAMS
    ]
    community = ""
    key = ""

    if platform == "reddit":
        host = "reddit.com"
        query_pairs = []
        m = re.match(r"^/r/([^/]+)/comments/([a-z0-9]+)", path, re.IGNORECASE)
        if m:
            community = f"r/{m.group(1)}"
            path = f"/r/{m.group(1)}/comments/{m.group(2).lower()}/"
            key = f"reddit:{m.group(2).lower()}"
        else:
            short = _host(parsed.netloc) == "redd.it"
            m2 = re.match(r"^/(?:comments/)?([a-z0-9]{5,8})/?$", path, re.IGNORECASE)
            if m2 and (short or path.startswith("/comments/")):
                path = f"/comments/{m2.group(1).lower()}/"
                key = f"reddit:{m2.group(1).lower()}"
            m3 = re.match(r"^/r/([^/]+)", path, re.IGNORECASE)
            if m3:
                community = f"r/{m3.group(1)}"
    elif platform == "quora":
        qhost = _host(parsed.netloc)
        host = qhost if re.match(r"^[a-z0-9-]+\.quora\.com$", qhost) else "quora.com"
        query_pairs = []
        # /What-is-X/answer/Jane-Doe -> /What-is-X ; /What-is-X/answers/123 -> /What-is-X
        path = re.sub(r"/(answer|answers|log|comment|comments)/.*$", "", path, flags=re.IGNORECASE)
        if host != "quora.com":
            community = host.split(".")[0]
        elif path.startswith("/q/"):
            community = path.split("/")[2] if len(path.split("/")) > 2 else ""
    elif platform == "hackernews":
        item = dict(query_pairs).get("id", "")
        query_pairs = [("id", item)] if item else []
        key = f"hackernews:{item}" if item else ""
        community = "Hacker News"
    elif platform == "stackoverflow":
        m = re.match(r"^/(?:questions|q)/(\d+)", path)
        if m:
            path = f"/questions/{m.group(1)}"
            key = f"stackoverflow:{host}:{m.group(1)}"
        query_pairs = []
        community = host
    elif platform == "linkedin":
        query_pairs = []
        m = re.search(r"(activity[:-])(\d{10,})", path)
        if m:
            key = f"linkedin:{m.group(2)}"
        g = re.match(r"^/groups/([^/]+)", path)
        if g:
            community = f"group {g.group(1)}"
    elif platform == "indiehackers":
        query_pairs = []
        m = re.match(r"^/(?:post|forum)/([^/]+)", path)
        if m:
            key = f"indiehackers:{m.group(1).lower()}"
        g = re.match(r"^/group/([^/]+)", path)
        if g:
            community = g.group(1)
    elif platform == "substack":
        query_pairs = []
        community = host.split(".")[0] if host.count(".") >= 2 else ""
        path = re.sub(r"/comment/\d+.*$", "", path)
    elif platform == "facebook":
        query_pairs = [(k, v) for k, v in query_pairs if k in ("story_fbid", "id")]
        g = re.match(r"^/groups/([^/]+)", path)
        if g:
            community = f"group {g.group(1)}"
    elif platform == "x":
        host = "x.com"
        query_pairs = []
        m = re.match(r"^/([^/]+)/status/(\d+)", path, re.IGNORECASE)
        if m:
            path = f"/{m.group(1)}/status/{m.group(2)}"
            key = f"x:{m.group(2)}"

    if len(path) > 1:
        path = path.rstrip("/") + ("/" if platform == "reddit" else "")
    canon = urlunparse(("https", host, path or "/", "", urlencode(sorted(query_pairs)), ""))
    if not key:
        key = f"{platform}:{_short_hash(canon)}"
    return CanonicalUrl(url=canon, platform=platform, platform_label=platform_label(platform), dedupe_key=key, community=community)


def text_dedupe_key(text: str) -> str:
    norm = re.sub(r"\s+", " ", (text or "").strip().lower())
    return f"manual:{_short_hash(norm)}"
