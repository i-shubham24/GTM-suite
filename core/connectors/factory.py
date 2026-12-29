"""Connector factory resolving Practice vs. Real connector based on client Settings -> Connections."""

from __future__ import annotations

from sqlalchemy.orm import Session

from core.connectors.base import BaseConnector
from core.connectors.practice.client import PracticeConnector
from core.connectors.real import (
    ApolloRealConnector,
    Crawl4AIWebsiteReader,
    EmailVerifierRealConnector,
    FreelancerRealConnector,
    GeMRealConnector,
    InstantlyRealConnector,
    PlacesRealConnector,
    PostizRealConnector,
    TelegramRealConnector,
    UpworkRealConnector,
    WebSearchRealConnector,
    YouTubeRealConnector,
)
from core.connectors.registry import _resolve_secret, check_connection_health, sync_client_connections
from core.db.models import ConnectionRecord
from core.models.scope import require_client_id, scoped_select


def resolve_connector(db: Session, client_id: str, service: str) -> BaseConnector:
    """Return Real connector when mode=='real' and key is healthy; otherwise Practice stand-in."""
    cid = require_client_id(client_id)
    sync_client_connections(db, cid)
    row = db.scalars(scoped_select(ConnectionRecord, cid, ConnectionRecord.service == service)).first()
    if row is None:
        return PracticeConnector(service)

    health = check_connection_health(db, client_id=cid, service=service)
    if row.mode != "real" or not health.healthy:
        return PracticeConnector(service, display_name=row.display_name, category=row.category)

    cfg = row.config_json or {}
    if service == "apollo":
        return ApolloRealConnector(_resolve_secret("APOLLO_API_KEY", cfg))
    if service == "email_verifier":
        return EmailVerifierRealConnector(_resolve_secret("HUNTER_API_KEY", cfg))
    if service == "crawl4ai":
        return Crawl4AIWebsiteReader()
    if service == "instantly":
        return InstantlyRealConnector(
            api_key=_resolve_secret("INSTANTLY_API_KEY", cfg),
            webhook_url=_resolve_secret("OUTBOUND_WEBHOOK_URL", cfg),
        )
    if service == "freelancer":
        return FreelancerRealConnector(_resolve_secret("FREELANCER_OAUTH_TOKEN", cfg))
    if service == "upwork":
        return UpworkRealConnector(
            _resolve_secret("UPWORK_CLIENT_ID", cfg),
            _resolve_secret("UPWORK_ALERT_WEBHOOK_URL", cfg),
        )
    if service == "search_api":
        return WebSearchRealConnector(
            brave_key=_resolve_secret("BRAVE_SEARCH_API_KEY", cfg),
            tavily_key=_resolve_secret("TAVILY_API_KEY", cfg),
        )
    if service == "gem_apify":
        return GeMRealConnector(_resolve_secret("APIFY_API_TOKEN", cfg))
    if service == "places":
        return PlacesRealConnector(_resolve_secret("GOOGLE_PLACES_API_KEY", cfg))
    if service == "youtube":
        return YouTubeRealConnector(_resolve_secret("YOUTUBE_API_KEY", cfg))
    if service == "postiz":
        return PostizRealConnector(
            _resolve_secret("POSTIZ_API_URL", cfg),
            _resolve_secret("POSTIZ_API_KEY", cfg),
        )
    if service == "telegram":
        return TelegramRealConnector(
            _resolve_secret("TELEGRAM_BOT_TOKEN", cfg),
            _resolve_secret("TELEGRAM_CHAT_ID", cfg),
        )
    return PracticeConnector(service, display_name=row.display_name, category=row.category)
