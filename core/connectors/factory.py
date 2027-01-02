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
    JobBoardsRealConnector,
    PlacesRealConnector,
    PostizRealConnector,
    TelegramRealConnector,
    UpworkApiRealConnector,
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
    if service in ("gmail", "google_calendar"):
        return _team_backbone_connector(db, cid, service, row)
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
            gmail_label=_resolve_secret("UPWORK_ALERT_GMAIL_LABEL", cfg),
            gmail_token=_resolve_secret("GMAIL_ACCESS_TOKEN", cfg),
        )
    if service == "upwork_api":
        return UpworkApiRealConnector(_resolve_secret("UPWORK_API_ACCESS_TOKEN", cfg))
    if service == "job_boards":
        return JobBoardsRealConnector()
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


def _team_backbone_connector(db: Session, cid: str, service: str, row: ConnectionRecord | None) -> BaseConnector:
    """Gmail / Calendar: practice stand-ins read recorded fixtures; real clients only after a live test passed."""
    from core.connectors.real.team_backbone import (
        CalendarConnector,
        GmailConnector,
        practice_calendar,
        practice_mailbox,
    )
    from core.workflow.accuracy import is_sending_stopped

    def stopped() -> bool:
        return is_sending_stopped(db)

    real = False
    cfg: dict = {}
    if row is not None and row.mode == "real":
        cfg = row.config_json or {}
        real = check_connection_health(db, client_id=cid, service=service).healthy
    if not real:
        if service == "gmail":
            return GmailConnector(practice_mailbox(), is_sending_stopped=stopped)
        return CalendarConnector(practice_calendar())

    from core.integrations.calendar_client import CalendarClient
    from core.integrations.gmail_client import GmailClient
    from core.integrations.google_auth import GoogleTokenProvider, load_credentials

    token_file = _resolve_secret("GOOGLE_TOKEN_FILE", cfg)
    creds = load_credentials(token_file=token_file)
    if creds is None:
        if service == "gmail":
            return GmailConnector(practice_mailbox(), is_sending_stopped=stopped)
        return CalendarConnector(practice_calendar())
    provider = GoogleTokenProvider(creds, token_file=token_file)
    if service == "gmail":
        return GmailConnector(GmailClient(provider), is_sending_stopped=stopped)
    return CalendarConnector(CalendarClient(provider))
