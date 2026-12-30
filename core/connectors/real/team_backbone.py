"""Team backbone connectors (Sprint 2): Gmail and Google Calendar wrapped as BaseConnectors.

The clients live in ``core.integrations`` (Gmail / Calendar REST + practice stand-ins). These wrappers
adapt them to the connector registry. **Sending:** ``GmailConnector.send`` passes ``allow_send`` only
when the caller (``inbox_service.approve_inbox_item``) has already run every check, and always passes the
real "Stop all sending" switch as ``is_sending_stopped``. If the switch cannot be read the client fails
closed and saves a draft instead.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from core.connectors.base import BaseConnector, ConnectorFetchResult, ConnectorHealth, ConnectorSendResult
from core.integrations.calendar_client import CalendarReader, PracticeCalendarClient
from core.integrations.gmail_client import MailboxClient, PracticeGmailClient
from core.integrations.types import IntegrationError, IntegrationHealth

FIXTURES_DIR = Path(__file__).resolve().parents[1] / "practice" / "fixtures"
GMAIL_FIXTURES = FIXTURES_DIR / "gmail"
CALENDAR_FIXTURES = FIXTURES_DIR / "calendar"


def to_connector_health(h: IntegrationHealth, env_vars: list[str] | None = None) -> ConnectorHealth:
    data = h.model_dump()
    if env_vars is not None:
        data["requires_env_vars"] = env_vars
    return ConnectorHealth(**data)


def practice_mailbox() -> PracticeGmailClient:
    return PracticeGmailClient(GMAIL_FIXTURES)


def practice_calendar() -> PracticeCalendarClient:
    return PracticeCalendarClient(CALENDAR_FIXTURES)


class GmailConnector(BaseConnector):
    service = "gmail"
    display_name = "Gmail (team mailboxes)"
    category = "team_backbone"

    def __init__(self, client: MailboxClient, *, is_sending_stopped: Callable[[], bool] | None = None, from_addr: str = "") -> None:
        self.client = client
        self._stopped = is_sending_stopped
        self.from_addr = from_addr

    @property
    def mode(self) -> str:
        return getattr(self.client, "mode", "practice")

    def health(self) -> ConnectorHealth:
        return to_connector_health(self.client.health(), ["GOOGLE_TOKEN_FILE"])

    def fetch(self, *, client_id: str, params: dict[str, Any] | None = None) -> ConnectorFetchResult:  # noqa: ARG002
        p = params or {}
        try:
            msgs = self.client.fetch_messages(str(p.get("query", "")), p.get("label"), int(p.get("limit", 20)))
        except IntegrationError as exc:
            return ConnectorFetchResult(service=self.service, origin="live", items=[], warnings=[f"Gmail error: {exc}"])
        return ConnectorFetchResult(
            service=self.service,
            origin="live" if self.mode == "real" else "sample",
            items=[m.as_dict() for m in msgs],
            raw_count=len(msgs),
        )

    def send(self, *, client_id: str, payload: dict[str, Any]) -> ConnectorSendResult:  # noqa: ARG002
        to = str(payload.get("to") or "").strip()
        if not to and "@" in str(payload.get("channel_label") or ""):
            to = str(payload["channel_label"]).strip()
        if not to:
            return ConnectorSendResult(service=self.service, send_mode="not_sent", error="No recipient email on this item.")
        subject = str(payload.get("subject") or "").strip() or f"Re: {str(payload.get('title') or 'your message')[:150]}"
        res = self.client.send_message(
            to,
            subject,
            str(payload.get("text") or ""),
            thread_id=str(payload.get("thread_id") or ""),
            in_reply_to=str(payload.get("in_reply_to") or ""),
            references=str(payload.get("in_reply_to") or ""),
            from_addr=str(payload.get("from_addr") or self.from_addr or ""),
            allow_send=bool(payload.get("allow_send", False)),
            is_sending_stopped=self._stopped,
        )
        detail = res.detail
        if res.draft_id:
            detail = f"{detail} (Gmail draft {res.draft_id})".strip()
        return ConnectorSendResult(
            service=self.service,
            send_mode=res.send_mode,
            confirmed=res.confirmed,
            external_id=res.external_id,
            live_url=res.live_url,
            detail=detail,
            error=res.error,
        )


class CalendarConnector(BaseConnector):
    service = "google_calendar"
    display_name = "Google Calendar"
    category = "team_backbone"

    def __init__(self, reader: CalendarReader) -> None:
        self.reader = reader

    def health(self) -> ConnectorHealth:
        return to_connector_health(self.reader.health(), ["GOOGLE_TOKEN_FILE"])

    def fetch(self, *, client_id: str, params: dict[str, Any] | None = None) -> ConnectorFetchResult:  # noqa: ARG002
        p = params or {}
        try:
            events = self.reader.list_upcoming(days=int(p.get("days", 7)), max_results=int(p.get("limit", 50)), now=p.get("now"))
        except IntegrationError as exc:
            return ConnectorFetchResult(service=self.service, origin="live", items=[], warnings=[f"Calendar error: {exc}"])
        mode = getattr(self.reader, "mode", "practice")
        return ConnectorFetchResult(
            service=self.service,
            origin="live" if mode == "real" else "sample",
            items=[e.model_dump() for e in events],
            raw_count=len(events),
        )

    def send(self, *, client_id: str, payload: dict[str, Any]) -> ConnectorSendResult:  # noqa: ARG002
        return ConnectorSendResult(service=self.service, send_mode="manual", detail="Calendar is read-only; the tool never books meetings.")


def google_live_health(service: str, token_file: str, display_name: str, category: str) -> ConnectorHealth:
    """Live test for Gmail / Calendar: refresh the OAuth token and make one read-only call."""
    from core.connectors.live_health import not_configured
    from core.integrations.calendar_client import CalendarClient
    from core.integrations.gmail_client import GmailClient
    from core.integrations.google_auth import GoogleTokenProvider, load_credentials

    env = ["GOOGLE_TOKEN_FILE"]
    if not token_file:
        return not_configured(service, display_name, category, env, "Set GOOGLE_TOKEN_FILE (run the one-time Google consent flow).")
    try:
        creds = load_credentials(token_file=token_file)
    except IntegrationError as exc:
        return not_configured(service, display_name, category, env, str(exc))
    if creds is None:
        return not_configured(service, display_name, category, env, "No Google credentials found.")
    provider = GoogleTokenProvider(creds, token_file=token_file)
    client: Any = GmailClient(provider) if service == "gmail" else CalendarClient(provider)
    try:
        h = client.health()
    except Exception as exc:  # noqa: BLE001
        return not_configured(service, display_name, category, env, f"Live test failed: {str(exc)[:160]}")
    out = to_connector_health(h, env)
    out.mode = "real"
    return out
