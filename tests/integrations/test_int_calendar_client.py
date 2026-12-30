from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest

from core.integrations import calendar_client as cal
from core.integrations.google_auth import GoogleCredentials, GoogleTokenProvider

NOW = datetime(2026, 12, 30, 0, 0, tzinfo=timezone.utc)


def _provider() -> GoogleTokenProvider:
    return GoogleTokenProvider(
        GoogleCredentials(client_id="c", client_secret="s", refresh_token="r", access_token="tok", expiry=9e12)
    )


def _items(fixtures_dir: Path) -> list[dict]:
    return json.loads((fixtures_dir / "calendar" / "events.json").read_text(encoding="utf-8"))["items"]


def test_parse_event_meet_attendees_and_links(fixtures_dir: Path) -> None:
    first, zoom = cal.parse_event(_items(fixtures_dir)[0]), cal.parse_event(_items(fixtures_dir)[1])
    assert first.meet_link == "https://meet.google.com/abc-defg-hij"
    assert first.organizer_email == "sales@example-agency.test"
    assert [a.email for a in first.attendees] == ["sales@example-agency.test", "dr.lee@brightdental.example"]
    external = first.external_attendees(["example-agency.test"])
    assert [a.domain for a in external] == ["brightdental.example"]
    assert "3 clinics" in first.description
    assert zoom.meet_link.startswith("https://us02web.zoom.us/j/81234567890")
    allday = cal.parse_event(_items(fixtures_dir)[3])
    assert allday.all_day and allday.start == "2027-02-15" and allday.meet_link == ""


def test_list_upcoming_builds_query_and_skips_cancelled(fixtures_dir: Path, recorder_factory) -> None:
    def route(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/calendar/v3/calendars/primary/events"
        assert request.headers["Authorization"] == "Bearer tok"
        return httpx.Response(200, json={"items": _items(fixtures_dir)})

    rec = recorder_factory(route)
    client = cal.CalendarClient(_provider(), http=rec.client())
    events = client.list_upcoming(days=7, now=NOW)
    assert "evt_cancelled" not in [e.id for e in events]
    params = rec.requests[0].url.params
    assert params["timeMin"] == "2026-12-30T00:00:00Z" and params["timeMax"] == "2027-01-06T00:00:00Z"
    assert params["singleEvents"] == "true" and params["orderBy"] == "startTime"


def test_get_event_and_errors(fixtures_dir: Path, recorder_factory) -> None:
    def route(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/events/evt_zoom_2"):
            return httpx.Response(200, json=_items(fixtures_dir)[1])
        return httpx.Response(404, json={"error": {"message": "Not Found"}})

    client = cal.CalendarClient(_provider(), http=recorder_factory(route).client())
    assert client.get_event("evt_zoom_2").summary.startswith("Follow-up")
    with pytest.raises(cal.IntegrationError) as info:
        client.get_event("missing")
    assert info.value.status_code == 404
    assert cal.CalendarClient(None).health().status == "missing_key"


def test_practice_calendar_window(fixtures_dir: Path) -> None:
    practice = cal.PracticeCalendarClient(fixtures_dir / "calendar")
    week = practice.list_upcoming(days=7, now=NOW)
    assert [e.id for e in week] == ["evt_discovery_1", "evt_zoom_2"]
    assert [e.id for e in practice.list_upcoming(days=60, now=NOW)][-1] == "evt_allday_far"
    assert practice.get_event("evt_zoom_2").attendees[0].email == "owner@shopstore.example"
    with pytest.raises(cal.IntegrationError):
        practice.get_event("evt_cancelled")


def test_extract_meeting_links() -> None:
    text = "Teams: https://teams.microsoft.com/l/meetup-join/19%3ameeting_x/0 or https://meet.google.com/xyz-abcd-efg."
    links = cal.extract_meeting_links(text)
    assert links[1] == "https://meet.google.com/xyz-abcd-efg"
    assert links[0].startswith("https://teams.microsoft.com/l/meetup-join/")
