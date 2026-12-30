"""Real Outbound & Enrichment connectors (Apollo, Email Verifier, Website Reader, Instantly/Smartlead)."""

from __future__ import annotations

import re
from typing import Any

import httpx

from core.connectors.base import (
    BaseConnector,
    ConnectorFetchResult,
    ConnectorHealth,
    ConnectorSendResult,
)
from core.connectors.live_health import probe, unverifiable


class ApolloRealConnector(BaseConnector):
    service = "apollo"
    display_name = "Apollo Lead Data"
    category = "discovery"

    def __init__(self, api_key: str) -> None:
        self.api_key = api_key

    def health(self) -> ConnectorHealth:
        env = ["APOLLO_API_KEY"]
        if not self.api_key:
            return ConnectorHealth(service=self.service, display_name=self.display_name, category=self.category, mode="real", healthy=False, status="missing_key", detail="APOLLO_API_KEY missing.", requires_env_vars=env)
        return probe(
            service=self.service, display_name=self.display_name, category=self.category, env_vars=env,
            method="GET", url="https://api.apollo.io/v1/auth/health", headers={"X-Api-Key": self.api_key},
            ok=lambda r: r.status_code < 300 and bool((r.json() or {}).get("is_logged_in", True)),
            success_detail="Apollo key verified with a live auth check.",
        )

    def fetch(self, *, client_id: str, params: dict[str, Any] | None = None) -> ConnectorFetchResult:
        p = params or {}
        query = str(p.get("query", "")).strip() or "operations manager"
        limit = int(p.get("limit", 10))
        headers = {"Content-Type": "application/json", "Cache-Control": "no-cache", "X-Api-Key": self.api_key}
        body = {
            "q_keywords": query,
            "page": 1,
            "per_page": min(25, limit),
            "person_locations": p.get("regions") or ["United States", "United Kingdom", "Canada", "Australia"],
        }
        items: list[dict[str, Any]] = []
        warnings: list[str] = []
        try:
            with httpx.Client(timeout=15.0) as client:
                resp = client.post("https://api.apollo.io/api/v1/mixed_people/search", json=body, headers=headers)
                resp.raise_for_status()
                people = resp.json().get("people", [])
                for person in people[:limit]:
                    org = person.get("organization") or {}
                    email = person.get("email") or ""
                    items.append({
                        "external_id": f"apollo-{person.get('id', '')}",
                        "company_name": org.get("name") or person.get("organization_name") or "Unknown Company",
                        "website": org.get("website_url") or "",
                        "contact_name": person.get("name") or "",
                        "contact_email": email,
                        "email_verified": person.get("email_status") == "verified",
                        "region": person.get("country") or "US",
                        "industry": org.get("industry") or "",
                        "notes": f"Title: {person.get('title', '')} | Apollo status: {person.get('email_status', 'unknown')}",
                        "origin": "live",
                    })
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"Apollo live search error ({client_id}): {exc}")
        return ConnectorFetchResult(service=self.service, origin="live", items=items, warnings=warnings, raw_count=len(items))

    def send(self, *, client_id: str, payload: dict[str, Any]) -> ConnectorSendResult:  # noqa: ARG002
        return ConnectorSendResult(service=self.service, send_mode="not_sent", confirmed=False, error="Apollo is read-only.")


class EmailVerifierRealConnector(BaseConnector):
    service = "email_verifier"
    display_name = "Email Verifier"
    category = "discovery"

    def __init__(self, api_key: str) -> None:
        self.api_key = api_key

    def health(self) -> ConnectorHealth:
        env = ["HUNTER_API_KEY"]
        if not self.api_key:
            return ConnectorHealth(service=self.service, display_name=self.display_name, category=self.category, mode="real", healthy=False, status="missing_key", detail="HUNTER_API_KEY missing.", requires_env_vars=env)
        return probe(
            service=self.service, display_name=self.display_name, category=self.category, env_vars=env,
            method="GET", url="https://api.hunter.io/v2/account", params={"api_key": self.api_key},
            success_detail="Hunter key verified with a live account call.",
        )

    def fetch(self, *, client_id: str, params: dict[str, Any] | None = None) -> ConnectorFetchResult:  # noqa: ARG002
        email = str((params or {}).get("email", "")).strip()
        if not email:
            return ConnectorFetchResult(service=self.service, origin="live", items=[], warnings=["No email supplied"])
        warnings: list[str] = []
        items: list[dict[str, Any]] = []
        try:
            with httpx.Client(timeout=12.0) as client:
                resp = client.get(
                    "https://api.hunter.io/v2/email-verifier",
                    params={"email": email, "api_key": self.api_key},
                )
                resp.raise_for_status()
                data = resp.json().get("data", {})
                status = str(data.get("status", "unknown"))
                items.append({
                    "email": email,
                    "deliverable": status in ("valid", "accept_all") and int(data.get("score", 0)) >= 70,
                    "status": status,
                    "score": data.get("score", 0),
                })
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"Hunter verify error: {exc}")
        return ConnectorFetchResult(service=self.service, origin="live", items=items, warnings=warnings, raw_count=len(items))

    def send(self, *, client_id: str, payload: dict[str, Any]) -> ConnectorSendResult:  # noqa: ARG002
        return ConnectorSendResult(service=self.service, send_mode="not_sent", confirmed=False, error="Verifier is read-only.")


class Crawl4AIWebsiteReader(BaseConnector):
    service = "crawl4ai"
    display_name = "Website Reader"
    category = "discovery"

    def health(self) -> ConnectorHealth:
        return ConnectorHealth(
            service=self.service,
            display_name=self.display_name,
            category=self.category,
            mode="real",
            healthy=True,
            status="healthy",
            detail="Live website reader active (HTTP + stack detector).",
            requires_env_vars=[],
        )

    def fetch(self, *, client_id: str, params: dict[str, Any] | None = None) -> ConnectorFetchResult:  # noqa: ARG002
        url = str((params or {}).get("url", "")).strip()
        if not url:
            return ConnectorFetchResult(service=self.service, origin="live", items=[], warnings=["No URL provided"])
        warnings: list[str] = []
        items: list[dict[str, Any]] = []
        try:
            with httpx.Client(timeout=10.0, follow_redirects=True, headers={"User-Agent": "GTMSuiteSiteReader/1.0"}) as client:
                resp = client.get(url)
                html = resp.text[:40000]
                title_m = re.search(r"<title[^>]*>(.*?)</title>", html, re.I | re.S)
                title = re.sub(r"\s+", " ", title_m.group(1)).strip() if title_m else url
                stack = [
                    name
                    for name, sig in (
                        ("Shopify", "cdn.shopify.com"),
                        ("WordPress", "wp-content"),
                        ("Next.js", "__NEXT_DATA__"),
                        ("HubSpot", "js.hs-scripts.com"),
                        ("Cal.com", "cal.com"),
                    )
                    if sig.lower() in html.lower()
                ]
                plain = re.sub(r"<script.*?</script>|<style.*?</style>|<[^>]+>", " ", html, flags=re.I | re.S)
                plain = re.sub(r"\s+", " ", plain).strip()[:1200]
                items.append({"url": url, "title": title, "stack": stack, "excerpt": plain, "status_code": resp.status_code})
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"Site read failed: {exc}")
        return ConnectorFetchResult(service=self.service, origin="live", items=items, warnings=warnings, raw_count=len(items))

    def send(self, *, client_id: str, payload: dict[str, Any]) -> ConnectorSendResult:  # noqa: ARG002
        return ConnectorSendResult(service=self.service, send_mode="not_sent", confirmed=False, error="Site reader is read-only.")


class InstantlyRealConnector(BaseConnector):
    service = "instantly"
    display_name = "Cold Email Sender (Instantly/Smartlead)"
    category = "delivery"

    def __init__(self, api_key: str = "", webhook_url: str = "") -> None:
        self.api_key = api_key
        self.url = webhook_url

    def health(self) -> ConnectorHealth:
        env = ["INSTANTLY_API_KEY"]
        if self.api_key:
            return probe(
                service=self.service, display_name=self.display_name, category=self.category, env_vars=env,
                method="GET", url="https://api.instantly.ai/api/v2/campaigns",
                headers={"Authorization": f"Bearer {self.api_key}"}, params={"limit": 1},
                success_detail="Instantly v2 key verified with a live call.",
            )
        if self.url:
            return unverifiable(self.service, self.display_name, self.category, env, "Outbound webhook saved; a webhook cannot be tested without sending. Add INSTANTLY_API_KEY for a live check.")
        return ConnectorHealth(service=self.service, display_name=self.display_name, category=self.category, mode="real", healthy=False, status="missing_key", detail="INSTANTLY_API_KEY missing.", requires_env_vars=env)

    def fetch(self, *, client_id: str, params: dict[str, Any] | None = None) -> ConnectorFetchResult:  # noqa: ARG002
        return ConnectorFetchResult(service=self.service, origin="live", items=[], warnings=[])

    def send(self, *, client_id: str, payload: dict[str, Any]) -> ConnectorSendResult:
        try:
            with httpx.Client(timeout=12.0) as client:
                if self.api_key:
                    resp = client.post(
                        "https://api.instantly.ai/api/v2/leads",
                        headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
                        json={
                            "campaign": payload.get("campaign_id") or payload.get("channel_label") or "",
                            "email": payload.get("recipient_email") or payload.get("channel_label") or "",
                            "company_name": payload.get("company_name") or payload.get("title") or "",
                            "custom_variables": {"body": payload.get("text", ""), "client_id": client_id},
                        },
                    )
                    resp.raise_for_status()
                    body = resp.json() if "json" in resp.headers.get("content-type", "") else {}
                    ext_id = str(body.get("id") or body.get("lead_id") or f"instantly-{resp.status_code}")
                    return ConnectorSendResult(
                        service=self.service,
                        send_mode="api",
                        confirmed=True,
                        external_id=ext_id,
                        detail="Added approved lead to Instantly v2 campaign.",
                    )

                resp = client.post(self.url, json={"client_id": client_id, **payload})
                resp.raise_for_status()
                body = resp.json() if "json" in resp.headers.get("content-type", "") else {}
                ext_id = str(body.get("id") or body.get("campaign_lead_id") or f"sent-{resp.status_code}")
                return ConnectorSendResult(
                    service=self.service,
                    send_mode="api",
                    confirmed=True,
                    external_id=ext_id,
                    detail="Pushed to external warmed sending tool.",
                )
        except Exception as exc:  # noqa: BLE001
            return ConnectorSendResult(service=self.service, send_mode="not_sent", confirmed=False, error=str(exc))
