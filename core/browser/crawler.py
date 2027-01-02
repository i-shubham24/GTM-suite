"""Safe headless Chromium (Playwright) crawler with SSRF checks and httpx fallback."""

from __future__ import annotations

import ipaddress
import re
import socket
import time
from dataclasses import dataclass, field
from html.parser import HTMLParser
from urllib.parse import urlparse

import httpx

_GATE_PATTERNS = (
    "verify you are human",
    "captcha",
    "cf-turnstile",
    "g-recaptcha",
    "hcaptcha",
    "just a moment...",
    "sign in to view",
    "log in to continue",
    "join linkedin",
)

_STACK_SIGNATURES = {
    "Shopify": ("cdn.shopify.com", "shopify-section", "window.shopify"),
    "Next.js": ("_next/static", "__next_data__", "next-head"),
    "WordPress": ("wp-content/", "wp-includes/", "wp-json"),
    "Webflow": ("webflow.js", "w-webflow-badge"),
    "React": ("data-reactroot", "__react"),
}


class _VisibleTextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self._skip = False
        self._in_title = False
        self.title_parts: list[str] = []
        self.text_parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:  # noqa: ARG002
        t = tag.lower()
        if t in ("script", "style", "noscript", "svg"):
            self._skip = True
        elif t == "title":
            self._in_title = True

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in ("script", "style", "noscript", "svg"):
            self._skip = False
        elif t == "title":
            self._in_title = False

    def handle_data(self, data: str) -> None:
        txt = " ".join(data.split())
        if not txt:
            return
        if self._in_title:
            self.title_parts.append(txt)
        elif not self._skip:
            self.text_parts.append(txt)


@dataclass(slots=True)
class CrawledPage:
    url: str
    title: str
    text: str
    platform_hint: str
    engine: str
    load_ms: int
    detected_stack: list[str] = field(default_factory=list)
    gated: bool = False
    gate_reason: str = ""


def _validate_public_url(raw_url: str) -> str:
    parsed = urlparse((raw_url or "").strip())
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("URL must be a valid http:// or https:// address.")

    host = (parsed.hostname or "").strip().lower()
    if not host or host in ("localhost", "127.0.0.1", "::1") or host.endswith((".local", ".internal", ".localhost")):
        raise ValueError("Blocked local/private host URL.")

    def _non_public(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
        return ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast or ip.is_unspecified

    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None
    if literal is not None:
        if _non_public(literal):
            raise ValueError("Blocked non-public IP target.")
        return parsed.geturl()
    if "." not in host:
        # Single-label names (gtm-api, gtm-db, ...) are Docker/intranet hosts, never company sites.
        raise ValueError("Blocked single-label host.")
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror:
        return parsed.geturl()  # DNS failure: the request itself will fail
    for info in infos:
        if _non_public(ipaddress.ip_address(info[4][0])):
            raise ValueError("Blocked non-public network IP target.")

    return parsed.geturl()


def _detect_platform(url: str) -> str:
    low = url.lower()
    if "reddit.com" in low:
        return "reddit"
    if "linkedin.com" in low:
        return "linkedin"
    if "quora.com" in low:
        return "quora"
    if "facebook.com" in low or "fb.com" in low:
        return "facebook"
    if "substack.com" in low:
        return "substack"
    if "youtube.com" in low or "youtu.be" in low:
        return "youtube"
    if "instagram.com" in low:
        return "instagram"
    if "tiktok.com" in low:
        return "tiktok"
    return "web"


def _analyze_html(html: str, url: str) -> tuple[str, str, list[str], bool, str]:
    parser = _VisibleTextExtractor()
    parser.feed(html[:250_000])
    title = " ".join(parser.title_parts).strip()[:240]
    body_text = re.sub(r"\s{2,}", " ", " ".join(parser.text_parts)).strip()[:4000]
    low = f"{title} {body_text} {html[:20_000]}".lower()
    stacks = [name for name, markers in _STACK_SIGNATURES.items() if any(m in low for m in markers)]
    for gate in _GATE_PATTERNS:
        if gate in low:
            return (
                title or url,
                body_text,
                stacks,
                True,
                f"Page shows a login wall or anti-bot gate ('{gate}'). Copy text manually from your browser.",
            )
    if len(body_text.strip()) < 25:
        return (
            title or url,
            body_text,
            stacks,
            True,
            "Page returned an empty or blocked body. Copy visible text manually from your browser.",
        )
    return title or url, body_text, stacks, False, ""


class InternalBrowserCrawler:
    """Renders public pages using headless Chromium (Playwright) or falls back cleanly to httpx."""

    def fetch_public_page(self, raw_url: str, *, prefer_chromium: bool = True, timeout_sec: float = 15.0) -> CrawledPage:
        url = _validate_public_url(raw_url)
        platform_hint = _detect_platform(url)
        t0 = time.perf_counter()

        if prefer_chromium:
            try:
                from playwright.sync_api import sync_playwright  # type: ignore[import-not-found]

                with sync_playwright() as p:
                    browser = p.chromium.launch(headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"])
                    try:
                        context = browser.new_context(viewport={"width": 1280, "height": 800})
                        page = context.new_page()
                        page.goto(url, wait_until="domcontentloaded", timeout=int(timeout_sec * 1000))
                        html = page.content()
                    finally:
                        browser.close()
                load_ms = int((time.perf_counter() - t0) * 1000)
                title, text, stacks, gated, reason = _analyze_html(html, url)
                return CrawledPage(
                    url=url,
                    title=title,
                    text=text,
                    platform_hint=platform_hint,
                    engine="playwright_chromium",
                    load_ms=load_ms,
                    detected_stack=stacks,
                    gated=gated,
                    gate_reason=reason,
                )
            except Exception:
                # Fall back cleanly when Playwright/Chromium binary is absent in lightweight local/test envs
                pass

        with httpx.Client(timeout=timeout_sec, follow_redirects=True, headers={"User-Agent": "GTMResearchBot/1.0"}) as client:
            resp = client.get(url)
            resp.raise_for_status()
            html = resp.text

        load_ms = int((time.perf_counter() - t0) * 1000)
        title, text, stacks, gated, reason = _analyze_html(html, url)
        return CrawledPage(
            url=url,
            title=title,
            text=text,
            platform_hint=platform_hint,
            engine="httpx_fallback",
            load_ms=load_ms,
            detected_stack=stacks,
            gated=gated,
            gate_reason=reason,
        )
