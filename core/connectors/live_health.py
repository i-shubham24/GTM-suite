"""Live health probes: a connector is "healthy" only after a lightweight live test call succeeds.

Every probe uses a free / read-only endpoint (account, "me", model list, auth check) with a short
timeout. Tests mock ``httpx`` so no real or paid endpoint is ever called from the test suite.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import httpx

from core.connectors.base import ConnectorHealth

PROBE_TIMEOUT_S = 8.0
# Module-level alias so tests can swap the HTTP client for probes only (never patch httpx globally).
_HttpClient = httpx.Client


def probe(
    *,
    service: str,
    display_name: str,
    category: str,
    env_vars: list[str],
    method: str,
    url: str,
    headers: dict[str, str] | None = None,
    params: dict[str, Any] | None = None,
    json_body: dict[str, Any] | None = None,
    ok: Callable[[httpx.Response], bool] | None = None,
    success_detail: str = "",
) -> ConnectorHealth:
    """Run one live test call and translate the result into a ConnectorHealth."""

    def _health(healthy: bool, status: str, detail: str) -> ConnectorHealth:
        return ConnectorHealth(
            service=service,
            display_name=display_name,
            category=category,
            mode="real",
            healthy=healthy,
            status=status,
            detail=detail,
            requires_env_vars=env_vars,
        )

    try:
        with _HttpClient(timeout=PROBE_TIMEOUT_S) as client:
            resp = client.request(method, url, headers=headers or {}, params=params, json=json_body)
        good = ok(resp) if ok is not None else resp.status_code < 300
        if good:
            return _health(True, "healthy", success_detail or f"{display_name}: live test call succeeded.")
        if resp.status_code in (401, 403):
            return _health(False, "error", f"{display_name}: key rejected by the service (HTTP {resp.status_code}).")
        return _health(False, "error", f"{display_name}: live test call failed (HTTP {resp.status_code}).")
    except Exception as exc:  # noqa: BLE001
        return _health(False, "error", f"{display_name}: live test call failed ({str(exc)[:120]}).")


def not_configured(service: str, display_name: str, category: str, env_vars: list[str], detail: str) -> ConnectorHealth:
    return ConnectorHealth(
        service=service,
        display_name=display_name,
        category=category,
        mode="real",
        healthy=False,
        status="not_configured",
        detail=detail,
        requires_env_vars=env_vars,
    )


def unverifiable(service: str, display_name: str, category: str, env_vars: list[str], detail: str) -> ConnectorHealth:
    return ConnectorHealth(
        service=service,
        display_name=display_name,
        category=category,
        mode="real",
        healthy=False,
        status="unverified",
        detail=detail,
        requires_env_vars=env_vars,
    )


def _json_ok(resp: httpx.Response, key: str) -> bool:
    if resp.status_code >= 300:
        return False
    try:
        return bool(resp.json().get(key))
    except ValueError:
        return False


def live_health_for(service: str, cfg_secret: Callable[[str], str], display_name: str = "", category: str = "connector") -> ConnectorHealth:
    """Build the right live probe for any catalog service. ``cfg_secret(ENV_VAR)`` resolves a saved key."""
    from core.connectors.real import (
        ApolloRealConnector,
        Crawl4AIWebsiteReader,
        EmailVerifierRealConnector,
        FreelancerRealConnector,
        GeMRealConnector,
        InstantlyRealConnector,
        JobBoardsRealConnector,
        PlacesRealConnector,
        PostizRealConnector,
        TelegramRealConnector,
        UpworkApiRealConnector,
        UpworkRealConnector,
        WebSearchRealConnector,
        YouTubeRealConnector,
    )

    name = display_name or service
    builders: dict[str, Callable[[], Any]] = {
        "apollo": lambda: ApolloRealConnector(cfg_secret("APOLLO_API_KEY")),
        "email_verifier": lambda: EmailVerifierRealConnector(cfg_secret("HUNTER_API_KEY")),
        "crawl4ai": lambda: Crawl4AIWebsiteReader(),
        "instantly": lambda: InstantlyRealConnector(cfg_secret("INSTANTLY_API_KEY"), cfg_secret("OUTBOUND_WEBHOOK_URL")),
        "freelancer": lambda: FreelancerRealConnector(cfg_secret("FREELANCER_OAUTH_TOKEN")),
        "upwork": lambda: UpworkRealConnector(
            cfg_secret("UPWORK_CLIENT_ID"),
            cfg_secret("UPWORK_ALERT_WEBHOOK_URL"),
            gmail_label=cfg_secret("UPWORK_ALERT_GMAIL_LABEL"),
            gmail_token=cfg_secret("GMAIL_ACCESS_TOKEN"),
        ),
        "upwork_api": lambda: UpworkApiRealConnector(cfg_secret("UPWORK_API_ACCESS_TOKEN")),
        "job_boards": lambda: JobBoardsRealConnector(),
        "search_api": lambda: WebSearchRealConnector(cfg_secret("BRAVE_SEARCH_API_KEY"), cfg_secret("TAVILY_API_KEY")),
        "gem_apify": lambda: GeMRealConnector(cfg_secret("APIFY_API_TOKEN")),
        "places": lambda: PlacesRealConnector(cfg_secret("GOOGLE_PLACES_API_KEY")),
        "youtube": lambda: YouTubeRealConnector(cfg_secret("YOUTUBE_API_KEY")),
        "postiz": lambda: PostizRealConnector(cfg_secret("POSTIZ_API_URL"), cfg_secret("POSTIZ_API_KEY")),
        "telegram": lambda: TelegramRealConnector(cfg_secret("TELEGRAM_BOT_TOKEN"), cfg_secret("TELEGRAM_CHAT_ID")),
    }
    if service in builders:
        return builders[service]().health()
    if service in ("gmail", "google_calendar"):
        from core.connectors.real.team_backbone import google_live_health

        return google_live_health(service, cfg_secret("GOOGLE_TOKEN_FILE"), name, category)

    if service == "claude":
        key = cfg_secret("ANTHROPIC_API_KEY")
        return probe(
            service=service, display_name=name, category=category, env_vars=["ANTHROPIC_API_KEY"],
            method="GET", url="https://api.anthropic.com/v1/models",
            headers={"x-api-key": key, "anthropic-version": "2023-06-01"}, params={"limit": 1},
        )
    if service == "gemini":
        return probe(
            service=service, display_name=name, category=category, env_vars=["GEMINI_API_KEY"],
            method="GET", url="https://generativelanguage.googleapis.com/v1beta/models",
            params={"key": cfg_secret("GEMINI_API_KEY"), "pageSize": 1},
        )
    if service == "elevenlabs":
        return probe(
            service=service, display_name=name, category=category, env_vars=["ELEVENLABS_API_KEY"],
            method="GET", url="https://api.elevenlabs.io/v1/user", headers={"xi-api-key": cfg_secret("ELEVENLABS_API_KEY")},
        )
    if service == "heygen":
        return probe(
            service=service, display_name=name, category=category, env_vars=["HEYGEN_API_KEY"],
            method="GET", url="https://api.heygen.com/v2/user/remaining_quota", headers={"X-Api-Key": cfg_secret("HEYGEN_API_KEY")},
        )
    if service == "pexels":
        return probe(
            service=service, display_name=name, category=category, env_vars=["PEXELS_API_KEY"],
            method="GET", url="https://api.pexels.com/v1/curated", headers={"Authorization": cfg_secret("PEXELS_API_KEY")},
            params={"per_page": 1},
        )
    if service == "twenty_crm":
        base = cfg_secret("TWENTY_CRM_URL").rstrip("/")
        return probe(
            service=service, display_name=name, category=category, env_vars=["TWENTY_CRM_URL"],
            method="GET", url=base or "http://invalid.localhost", ok=lambda r: r.status_code < 500,
        )
    if service == "calcom":
        return unverifiable(
            service, name, category, ["CALCOM_WEBHOOK_SECRET"],
            "Webhook secret saved. A secret cannot be tested with a call; this turns healthy after the first signed Cal.com webhook arrives.",
        )
    return unverifiable(service, name, category, [], "No live test is defined for this service yet.")
