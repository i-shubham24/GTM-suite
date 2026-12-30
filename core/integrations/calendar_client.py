"""Google Calendar REST client (read-only) plus a practice stand-in.

Used for: bookings -> pre-call brief, reminders, matching meetings to deals by
attendee email domain (Gate 1). Scope needed: ``calendar.readonly``.
"""

from __future__ import annotations

import json
import re
from abc import ABC, abstractmethod
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import httpx
from pydantic import BaseModel, Field

from core.integrations.google_auth import GoogleTokenProvider
from core.integrations.types import DEFAULT_TIMEOUT_SECONDS, IntegrationError, IntegrationHealth, redact

CALENDAR_API_BASE = "https://www.googleapis.com/calendar/v3"
SERVICE = "google_calendar"

_MEETING_LINK_RE = re.compile(
    r"https?://(?:meet\.google\.com/[a-z0-9-]+|[\w.-]*zoom\.us/j/[\w?=&.-]+|teams\.microsoft\.com/l/meetup-join/[^\s\"'<>]+"
    r"|teams\.live\.com/meet/[^\s\"'<>]+|cal\.com/[^\s\"'<>]+|app\.cal\.com/video/[^\s\"'<>]+)",
    re.I,
)


class Attendee(BaseModel):
    email: str = ""
    name: str = ""
    response_status: str = ""  # needsAction | accepted | declined | tentative
    organizer: bool = False
    is_self: bool = False

    @property
    def domain(self) -> str:
        return self.email.rsplit("@", 1)[-1].lower() if "@" in self.email else ""


class CalendarEvent(BaseModel):
    id: str
    summary: str = ""
    description: str = ""
    location: str = ""
    start: str = ""  # ISO 8601 (date only for all-day events)
    end: str = ""
    all_day: bool = False
    status: str = ""
    organizer_email: str = ""
    attendees: list[Attendee] = Field(default_factory=list)
    meet_link: str = ""
    other_links: list[str] = Field(default_factory=list)
    html_link: str = ""

    def external_attendees(self, own_domains: list[str]) -> list[Attendee]:
        """Attendees whose domain is not one of ours (the prospect side)."""
        own = {d.lower().lstrip("@") for d in own_domains}
        return [a for a in self.attendees if a.email and not a.is_self and a.domain not in own]


def extract_meeting_links(text: str) -> list[str]:
    seen: list[str] = []
    for match in _MEETING_LINK_RE.findall(text or ""):
        link = match.rstrip(").,;")
        if link not in seen:
            seen.append(link)
    return seen


def parse_event(data: dict[str, Any]) -> CalendarEvent:
    start = data.get("start") or {}
    end = data.get("end") or {}
    all_day = "date" in start and "dateTime" not in start
    meet = str(data.get("hangoutLink") or "")
    if not meet:
        for entry in (data.get("conferenceData") or {}).get("entryPoints") or []:
            if entry.get("entryPointType") == "video" and entry.get("uri"):
                meet = str(entry["uri"])
                break
    description = str(data.get("description") or "")
    links = [link for link in extract_meeting_links(description + " " + str(data.get("location") or "")) if link != meet]
    if not meet and links:
        meet = links.pop(0)
    attendees = [
        Attendee(
            email=str(a.get("email", "")).lower(),
            name=str(a.get("displayName", "")),
            response_status=str(a.get("responseStatus", "")),
            organizer=bool(a.get("organizer", False)),
            is_self=bool(a.get("self", False)),
        )
        for a in data.get("attendees") or []
        if not a.get("resource")
    ]
    return CalendarEvent(
        id=str(data.get("id", "")),
        summary=str(data.get("summary", "")),
        description=description,
        location=str(data.get("location", "")),
        start=str(start.get("dateTime") or start.get("date") or ""),
        end=str(end.get("dateTime") or end.get("date") or ""),
        all_day=all_day,
        status=str(data.get("status", "")),
        organizer_email=str((data.get("organizer") or {}).get("email", "")).lower(),
        attendees=attendees,
        meet_link=meet,
        other_links=links,
        html_link=str(data.get("htmlLink", "")),
    )


def _rfc3339(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class CalendarReader(ABC):
    mode: str = "practice"

    @abstractmethod
    def list_upcoming(self, *, days: int = 7, max_results: int = 50, now: datetime | None = None) -> list[CalendarEvent]:
        """Events starting between ``now`` and ``now + days``, soonest first."""

    @abstractmethod
    def get_event(self, event_id: str) -> CalendarEvent:
        """One event by id."""

    @abstractmethod
    def health(self) -> IntegrationHealth:
        """Report configuration / connectivity."""


class CalendarClient(CalendarReader):
    mode = "real"

    def __init__(
        self,
        token_provider: GoogleTokenProvider | None,
        *,
        calendar_id: str = "primary",
        http: httpx.Client | None = None,
        base_url: str = CALENDAR_API_BASE,
    ) -> None:
        self.tokens = token_provider
        self.calendar_id = calendar_id
        self._http = http
        self.base_url = base_url.rstrip("/")

    def _client(self) -> httpx.Client:
        if self._http is None:
            self._http = httpx.Client(timeout=DEFAULT_TIMEOUT_SECONDS)
        return self._http

    def _get(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        if self.tokens is None:
            raise IntegrationError("Google Calendar is not connected. Add a Google token file first.")
        url = f"{self.base_url}/calendars/{self.calendar_id}/{path.lstrip('/')}"
        for attempt in range(2):
            try:
                resp = self._client().get(url, params=params, headers=self.tokens.auth_headers(), timeout=DEFAULT_TIMEOUT_SECONDS)
            except httpx.HTTPError as exc:
                raise IntegrationError(f"Could not reach Google Calendar: {redact(str(exc))}") from exc
            if resp.status_code == 401 and attempt == 0:
                self.tokens.refresh()
                continue
            if resp.status_code >= 400:
                try:
                    message = str(resp.json().get("error", {}).get("message", ""))
                except (ValueError, AttributeError):
                    message = ""
                raise IntegrationError(
                    redact(f"Google Calendar request failed (HTTP {resp.status_code}). {message}".strip()),
                    status_code=resp.status_code,
                )
            try:
                data = resp.json()
            except ValueError as exc:
                raise IntegrationError("Google Calendar returned a response that is not JSON.") from exc
            return data if isinstance(data, dict) else {}
        raise IntegrationError("Google Calendar rejected the saved Google sign-in.", status_code=401)  # pragma: no cover

    def health(self) -> IntegrationHealth:
        base = {"service": SERVICE, "display_name": "Google Calendar", "category": "team_backbone", "mode": "real"}
        if self.tokens is None:
            return IntegrationHealth(
                **base,
                healthy=False,
                status="missing_key",
                detail="Google Calendar is not connected yet.",
                requires_env_vars=["GOOGLE_TOKEN_FILE", "GOOGLE_CLIENT_SECRETS_FILE"],
            )
        try:
            self._get("events", {"maxResults": 1})
        except IntegrationError as exc:
            return IntegrationHealth(**base, healthy=False, status="error", detail=str(exc))
        return IntegrationHealth(**base, healthy=True, status="healthy", detail="Connected.")

    def list_upcoming(self, *, days: int = 7, max_results: int = 50, now: datetime | None = None) -> list[CalendarEvent]:
        start = now or datetime.now(timezone.utc)
        out: list[CalendarEvent] = []
        page_token = ""
        while len(out) < max_results:
            params: dict[str, Any] = {
                "timeMin": _rfc3339(start),
                "timeMax": _rfc3339(start + timedelta(days=days)),
                "singleEvents": "true",
                "orderBy": "startTime",
                "maxResults": min(250, max_results - len(out)),
            }
            if page_token:
                params["pageToken"] = page_token
            data = self._get("events", params)
            out.extend(parse_event(item) for item in data.get("items") or [] if item.get("status") != "cancelled")
            page_token = str(data.get("nextPageToken") or "")
            if not page_token:
                break
        return out[:max_results]

    def get_event(self, event_id: str) -> CalendarEvent:
        return parse_event(self._get(f"events/{event_id}"))


def _parse_iso(value: str) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


class PracticeCalendarClient(CalendarReader):
    """Reads Calendar API event JSON from a file (``{"items": [...]}`` or a list) or a folder of files."""

    mode = "practice"

    def __init__(self, source: str | Path | list[dict[str, Any]]) -> None:
        self._events: list[CalendarEvent] = []
        if isinstance(source, list):
            raw_items = source
        else:
            raw_items = []
            path = Path(source)
            files = sorted(path.glob("*.json")) if path.is_dir() else ([path] if path.exists() else [])
            for file in files:
                data = json.loads(file.read_text(encoding="utf-8"))
                raw_items.extend(data.get("items", []) if isinstance(data, dict) else data)
        self._events = [parse_event(item) for item in raw_items if item.get("status") != "cancelled"]

    def health(self) -> IntegrationHealth:
        return IntegrationHealth(
            service=SERVICE,
            display_name="Google Calendar (practice)",
            category="team_backbone",
            detail=f"Practice calendar with {len(self._events)} sample events.",
        )

    def list_upcoming(self, *, days: int = 7, max_results: int = 50, now: datetime | None = None) -> list[CalendarEvent]:
        start = now or datetime.now(timezone.utc)
        if start.tzinfo is None:
            start = start.replace(tzinfo=timezone.utc)
        end = start + timedelta(days=days)
        hits = []
        for event in self._events:
            when = _parse_iso(event.start)
            if when is not None and start <= when < end:
                hits.append((when, event))
        hits.sort(key=lambda pair: pair[0])
        return [event.model_copy(deep=True) for _, event in hits[:max_results]]

    def get_event(self, event_id: str) -> CalendarEvent:
        for event in self._events:
            if event.id == event_id:
                return event.model_copy(deep=True)
        raise IntegrationError(f"Practice event {event_id} not found.", status_code=404)
