"""Real Discovery connectors across Jobs (Freelancer/Upwork), Communities (Brave/Tavily), GeM, and Places."""

from __future__ import annotations

from typing import Any

import httpx

from core.connectors.base import (
    BaseConnector,
    ConnectorFetchResult,
    ConnectorHealth,
    ConnectorSendResult,
)
from core.connectors.live_health import not_configured, probe


class FreelancerRealConnector(BaseConnector):
    service = "freelancer"
    display_name = "Freelancer.com API"
    category = "discovery"

    def __init__(self, oauth_token: str) -> None:
        self.token = oauth_token

    def health(self) -> ConnectorHealth:
        env = ["FREELANCER_OAUTH_TOKEN"]
        if not self.token:
            # Project search is public: check it works, and say what a token would add.
            return probe(
                service=self.service, display_name=self.display_name, category=self.category, env_vars=[],
                method="GET", url="https://www.freelancer.com/api/projects/0.1/projects/active/",
                params={"limit": 1, "compact": "true"},
                success_detail="Freelancer.com public job search works (no token). Add FREELANCER_OAUTH_TOKEN to see client country, payment status and hire history.",
            )
        return probe(
            service=self.service, display_name=self.display_name, category=self.category, env_vars=env,
            method="GET", url="https://www.freelancer.com/api/users/0.1/self/",
            headers={"freelancer-oauth-v1": self.token},
            success_detail="Freelancer.com token verified with a live call.",
        )

    def fetch(self, *, client_id: str, params: dict[str, Any] | None = None) -> ConnectorFetchResult:  # noqa: ARG002
        p = params or {}
        query = str(p.get("query", "shopify nextjs website")).strip()
        limit = int(p.get("limit", 15))
        items: list[dict[str, Any]] = []
        warnings: list[str] = []
        try:
            headers = {"freelancer-oauth-v1": self.token} if self.token else {}
            with httpx.Client(timeout=12.0, headers=headers) as client:
                resp = client.get(
                    "https://www.freelancer.com/api/projects/0.1/projects/active/",
                    params={"query": query, "limit": limit, "compact": "true"},
                )
                resp.raise_for_status()
                projects = resp.json().get("result", {}).get("projects", [])
                for proj in projects[:limit]:
                    seo_url = proj.get("seo_url") or ""
                    items.append({
                        "external_id": f"fl-{proj.get('id')}",
                        "platform": "freelancer",
                        "title": proj.get("title") or "Freelancer Project",
                        "body": proj.get("preview_description") or "",
                        "url": f"https://www.freelancer.com/projects/{seo_url}" if seo_url else "https://www.freelancer.com",
                        "region": "global",
                        "origin": "live",
                    })
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"Freelancer API error: {exc}")
        return ConnectorFetchResult(service=self.service, origin="live", items=items, warnings=warnings, raw_count=len(items))

    def send(self, *, client_id: str, payload: dict[str, Any]) -> ConnectorSendResult:  # noqa: ARG002
        return ConnectorSendResult(
            service=self.service,
            send_mode="manual",
            confirmed=False,
            detail="Automated bidding disabled for platform safety; submit manually.",
        )


class UpworkRealConnector(BaseConnector):
    service = "upwork"
    display_name = "Upwork GraphQL / Alerts"
    category = "discovery"

    def __init__(self, client_id_token: str = "", alert_feed_url: str = "", *, gmail_label: str = "", gmail_token: str = "") -> None:
        self.token = client_id_token
        self.alert_feed_url = alert_feed_url
        self.gmail_label = gmail_label.strip()
        self.gmail_token = gmail_token.strip()

    def health(self) -> ConnectorHealth:
        """Healthy ONLY when the Upwork alert source (a Gmail label) is configured AND reachable."""
        env = ["UPWORK_ALERT_GMAIL_LABEL", "GMAIL_ACCESS_TOKEN"]
        if not self.gmail_label or not self.gmail_token:
            return not_configured(
                self.service, self.display_name, self.category, env,
                "Upwork has no alert source: set UPWORK_ALERT_GMAIL_LABEL (the Gmail label your saved-search alerts land in) and connect Gmail.",
            )
        label = self.gmail_label.lower()

        def _label_found(resp: httpx.Response) -> bool:
            if resp.status_code >= 300:
                return False
            try:
                labels = resp.json().get("labels", [])
            except ValueError:
                return False
            return any(str(lb.get("name", "")).lower() == label for lb in labels)

        res = probe(
            service=self.service, display_name=self.display_name, category=self.category, env_vars=env,
            method="GET", url="https://gmail.googleapis.com/gmail/v1/users/me/labels",
            headers={"Authorization": f"Bearer {self.gmail_token}"}, ok=_label_found,
            success_detail=f"Gmail label '{self.gmail_label}' reachable; Upwork alerts can be read (bids stay manual).",
        )
        if not res.healthy:
            return not_configured(
                self.service, self.display_name, self.category, env,
                f"Upwork alert source not reachable: {res.detail} Check that Gmail is connected and the label '{self.gmail_label}' exists.",
            )
        return res

    def fetch(self, *, client_id: str, params: dict[str, Any] | None = None) -> ConnectorFetchResult:  # noqa: ARG002
        # Never scrape Upwork; returns ingested email-alert / webhook payloads if provided
        alerts = list((params or {}).get("email_alerts", []))
        return ConnectorFetchResult(
            service=self.service,
            origin="live" if alerts else "manual",
            items=alerts,
            warnings=[] if alerts else ["Upwork RSS ended Aug 2024; forward saved-search email alerts or apply for GraphQL API."],
            raw_count=len(alerts),
        )

    def send(self, *, client_id: str, payload: dict[str, Any]) -> ConnectorSendResult:  # noqa: ARG002
        return ConnectorSendResult(
            service=self.service,
            send_mode="manual",
            confirmed=False,
            detail="Copy proposal from Inbox and submit manually on Upwork.",
        )


class WebSearchRealConnector(BaseConnector):
    service = "search_api"
    display_name = "Web Search API (Communities)"
    category = "discovery"

    def __init__(self, brave_key: str = "", tavily_key: str = "") -> None:
        bk = (brave_key or "").strip()
        tk = (tavily_key or "").strip()
        if bk.startswith("tvly-"):
            self.brave_key = ""
            self.tavily_key = tk or bk
        else:
            self.brave_key = bk
            self.tavily_key = tk

    def health(self) -> ConnectorHealth:
        env = ["TAVILY_API_KEY"] if (self.tavily_key and not self.brave_key) else ["BRAVE_SEARCH_API_KEY"]
        if self.brave_key:
            return probe(
                service=self.service, display_name=self.display_name, category=self.category, env_vars=env,
                method="GET", url="https://api.search.brave.com/res/v1/web/search",
                headers={"X-Subscription-Token": self.brave_key, "Accept": "application/json"},
                params={"q": "health check", "count": 1},
                success_detail="Brave Search key verified with a 1-result live call.",
            )
        if self.tavily_key:
            return probe(
                service=self.service, display_name=self.display_name, category=self.category, env_vars=env,
                method="POST", url="https://api.tavily.com/search",
                json_body={"api_key": self.tavily_key, "query": "health check", "max_results": 1},
                success_detail="Tavily key verified with a 1-result live call.",
            )
        return ConnectorHealth(service=self.service, display_name=self.display_name, category=self.category, mode="real", healthy=False, status="missing_key", detail="BRAVE_SEARCH_API_KEY missing.", requires_env_vars=env)

    def fetch(self, *, client_id: str, params: dict[str, Any] | None = None) -> ConnectorFetchResult:  # noqa: ARG002
        p = params or {}
        query = str(p.get("query", "shopify developer OR white label agency")).strip()
        sites = p.get("sites") or ["reddit.com", "quora.com", "linkedin.com/posts", "indiehackers.com"]
        site_filter = " OR ".join(f"site:{s}" for s in sites)
        full_query = f"({site_filter}) {query}"
        limit = int(p.get("limit", 10))
        items: list[dict[str, Any]] = []
        warnings: list[str] = []

        try:
            with httpx.Client(timeout=12.0) as client:
                if self.brave_key:
                    resp = client.get(
                        "https://api.search.brave.com/res/v1/web/search",
                        params={"q": full_query, "count": min(20, limit), "freshness": "pw"},
                        headers={"X-Subscription-Token": self.brave_key, "Accept": "application/json"},
                    )
                    resp.raise_for_status()
                    results = resp.json().get("web", {}).get("results", [])
                    for idx, r in enumerate(results[:limit]):
                        url = r.get("url", "")
                        plat = "reddit" if "reddit.com" in url else ("quora" if "quora.com" in url else ("linkedin" if "linkedin.com" in url else "web"))
                        items.append({
                            "external_id": f"search-{idx}-{abs(hash(url)) % 100000}",
                            "platform": plat,
                            "channel_label": plat.title(),
                            "title": r.get("title", ""),
                            "body": r.get("description", ""),
                            "url": url,
                            "origin": "live",
                        })
                elif self.tavily_key:
                    resp = client.post(
                        "https://api.tavily.com/search",
                        json={"api_key": self.tavily_key, "query": full_query, "max_results": min(15, limit)},
                    )
                    resp.raise_for_status()
                    for idx, r in enumerate(resp.json().get("results", [])[:limit]):
                        url = r.get("url", "")
                        plat = "reddit" if "reddit.com" in url else ("quora" if "quora.com" in url else "web")
                        items.append({
                            "external_id": f"tav-{idx}-{abs(hash(url)) % 100000}",
                            "platform": plat,
                            "channel_label": plat.title(),
                            "title": r.get("title", ""),
                            "body": r.get("content", ""),
                            "url": url,
                            "origin": "live",
                        })
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"Search API error: {exc}")
        return ConnectorFetchResult(service=self.service, origin="live", items=items, warnings=warnings, raw_count=len(items))

    def send(self, *, client_id: str, payload: dict[str, Any]) -> ConnectorSendResult:  # noqa: ARG002
        return ConnectorSendResult(service=self.service, send_mode="manual", confirmed=False, detail="Open thread & post manually.")


class GeMRealConnector(BaseConnector):
    service = "gem_apify"
    display_name = "GeM & CPPP Tenders Scraper"
    category = "discovery"

    def __init__(self, apify_token: str) -> None:
        self.token = apify_token

    def health(self) -> ConnectorHealth:
        env = ["APIFY_API_TOKEN"]
        if not self.token:
            return ConnectorHealth(service=self.service, display_name=self.display_name, category=self.category, mode="real", healthy=False, status="missing_key", detail="APIFY_API_TOKEN missing.", requires_env_vars=env)
        return probe(
            service=self.service, display_name=self.display_name, category=self.category, env_vars=env,
            method="GET", url="https://api.apify.com/v2/users/me", params={"token": self.token},
            success_detail="Apify token verified with a live call.",
        )

    def fetch(self, *, client_id: str, params: dict[str, Any] | None = None) -> ConnectorFetchResult:  # noqa: ARG002
        p = params or {}
        query = str(p.get("query", "website development AMC")).strip()
        actor = str(p.get("actor_id", "automatic~gem-tenders-scraper"))
        limit = int(p.get("limit", 10))
        items: list[dict[str, Any]] = []
        warnings: list[str] = []
        try:
            with httpx.Client(timeout=25.0) as client:
                resp = client.post(
                    f"https://api.apify.com/v2/acts/{actor}/run-sync-get-dataset-items",
                    params={"token": self.token},
                    json={"keyword": query, "maxItems": limit},
                )
                resp.raise_for_status()
                for row in resp.json()[:limit]:
                    bid_no = str(row.get("bidNumber") or row.get("bid_number") or "")
                    if not bid_no:
                        continue
                    items.append({
                        "external_id": bid_no,
                        "bid_number": bid_no,
                        "department": row.get("department", "GeM Department"),
                        "title": row.get("title") or row.get("itemCategory") or bid_no,
                        "state": row.get("state", "IN"),
                        "deadline": row.get("endDate") or row.get("deadline") or "",
                        "url": row.get("url") or "https://bidplus.gem.gov.in/",
                        "origin": "live",
                    })
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"GeM Apify scraper warning (verify captcha/actor access): {exc}")
        return ConnectorFetchResult(service=self.service, origin="live", items=items, warnings=warnings, raw_count=len(items))

    def send(self, *, client_id: str, payload: dict[str, Any]) -> ConnectorSendResult:  # noqa: ARG002
        return ConnectorSendResult(service=self.service, send_mode="manual", confirmed=False, detail="Submit GeM bid manually with DSC.")


class PlacesRealConnector(BaseConnector):
    service = "places"
    display_name = "Google Places API"
    category = "discovery"

    def __init__(self, api_key: str) -> None:
        self.api_key = api_key

    def health(self) -> ConnectorHealth:
        env = ["GOOGLE_PLACES_API_KEY"]
        if not self.api_key:
            return ConnectorHealth(service=self.service, display_name=self.display_name, category=self.category, mode="real", healthy=False, status="missing_key", detail="GOOGLE_PLACES_API_KEY missing.", requires_env_vars=env)
        return probe(
            service=self.service, display_name=self.display_name, category=self.category, env_vars=env,
            method="POST", url="https://places.googleapis.com/v1/places:searchText",
            headers={"X-Goog-Api-Key": self.api_key, "X-Goog-FieldMask": "places.id"},
            json_body={"textQuery": "cafe", "maxResultCount": 1},
            success_detail="Google Places key verified with an IDs-only live call.",
        )

    def fetch(self, *, client_id: str, params: dict[str, Any] | None = None) -> ConnectorFetchResult:  # noqa: ARG002
        p = params or {}
        query = str(p.get("query", "grocery stores in Chandigarh")).strip()
        limit = int(p.get("limit", 10))
        items: list[dict[str, Any]] = []
        warnings: list[str] = []
        try:
            with httpx.Client(timeout=12.0) as client:
                resp = client.post(
                    "https://places.googleapis.com/v1/places:searchText",
                    headers={
                        "X-Goog-Api-Key": self.api_key,
                        "X-Goog-FieldMask": "places.id,places.displayName,places.formattedAddress,places.websiteUri,places.rating,places.userRatingCount",
                    },
                    json={"textQuery": query, "maxResultCount": min(20, limit)},
                )
                resp.raise_for_status()
                for place in resp.json().get("places", [])[:limit]:
                    has_site = bool(place.get("websiteUri"))
                    items.append({
                        "external_id": f"place-{place.get('id', '')}",
                        "shop_name": (place.get("displayName") or {}).get("text", "Local Store"),
                        "category": query,
                        "area": place.get("formattedAddress", ""),
                        "has_website": has_site,
                        "google_rating": place.get("rating", 0),
                        "review_count": place.get("userRatingCount", 0),
                        "expected_score": 5 if has_site else 8,
                        "pitch": "GBP setup + WhatsApp catalog + QR loyalty cards",
                        "origin": "live",
                    })
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"Google Places error: {exc}")
        return ConnectorFetchResult(service=self.service, origin="live", items=items, warnings=warnings, raw_count=len(items))

    def send(self, *, client_id: str, payload: dict[str, Any]) -> ConnectorSendResult:  # noqa: ARG002
        return ConnectorSendResult(service=self.service, send_mode="manual", confirmed=False, detail="Log physical store visit in Offline tab.")
