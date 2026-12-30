from __future__ import annotations

import base64
import json
from email import message_from_bytes, policy
from pathlib import Path

import httpx
import pytest

from core.integrations import gmail_client as gm
from core.integrations.google_auth import GoogleCredentials, GoogleTokenProvider


def _provider(access: str = "tok-1", expiry: float = 9e12) -> GoogleTokenProvider:
    creds = GoogleCredentials(client_id="c", client_secret="s", refresh_token="r", access_token=access, expiry=expiry)
    return GoogleTokenProvider(creds)


def _raw_of(path: Path) -> str:
    return base64.urlsafe_b64encode(path.read_bytes()).decode().rstrip("=")


# --------------------------------------------------------------------------- parsing


def test_parse_multipart_quoted_printable(fixtures_dir: Path) -> None:
    raw = (fixtures_dir / "emails" / "upwork_alert_multi.eml").read_bytes()
    assert b"quoted-printable" in raw and b"=3D" in raw  # really QP-encoded on disk
    msg = gm.parse_rfc822(raw, message_id="m1", labels=["INBOX"])
    assert msg.subject == 'New jobs for your saved search "wordpress website"'
    assert msg.from_email == "donotreply@upwork.com"
    assert msg.date == "2026-12-29T09:00:00+00:00"
    assert "?source=email" in msg.text_body  # =3D decoded
    assert "–" in msg.html_body or "&ndash;" in msg.html_body
    assert "<h3>" in msg.html_body
    assert msg.as_dict()["from"].startswith("Upwork")
    assert msg.message_id == "<upwork_alert_multi@mail.example.test>"


def test_parse_base64_text_only(fixtures_dir: Path) -> None:
    msg = gm.parse_rfc822((fixtures_dir / "emails" / "upwork_alert_text_only.eml").read_bytes())
    assert "Build a Gmail-to-Sheets lead tracker" in msg.text_body
    assert msg.html_body == ""
    assert msg.date.endswith("+05:30")


def test_parse_rfc2047_subject_latin1_body_and_attachment() -> None:
    raw = (
        b"From: =?UTF-8?B?UHJpecOkIFPDtg==?= <p@example.test>\r\n"
        b"To: a@example.test\r\n"
        b"Subject: =?UTF-8?Q?Caf=C3=A9_lead_=E2=80=93_new?=\r\n"
        b"Date: Mon, 28 Dec 2026 10:00:00 +0000\r\n"
        b"MIME-Version: 1.0\r\n"
        b'Content-Type: multipart/mixed; boundary="B"\r\n\r\n'
        b"--B\r\n"
        b"Content-Type: text/plain; charset=iso-8859-1\r\n"
        b"Content-Transfer-Encoding: quoted-printable\r\n\r\n"
        b"Caf=E9 needs a website. Long line that is soft=\r\n wrapped.\r\n"
        b"--B\r\n"
        b'Content-Type: application/pdf; name="brief.pdf"\r\n'
        b'Content-Disposition: attachment; filename="brief.pdf"\r\n'
        b"Content-Transfer-Encoding: base64\r\n\r\n"
        b"JVBERi0xLjQK\r\n"
        b"--B--\r\n"
    )
    msg = gm.parse_rfc822(raw)
    assert msg.subject == "Café lead – new"
    assert "Priyä" in msg.from_
    assert msg.text_body.startswith("Café needs a website. Long line that is soft wrapped.")
    assert msg.attachments == ["brief.pdf"]


def test_parse_full_payload_handles_qp_and_plain() -> None:
    qp_body = base64.urlsafe_b64encode(b"Price =3D $500 and a soft=\r\nbreak").decode().rstrip("=")
    html_body = base64.urlsafe_b64encode("<p>Hello – world</p>".encode()).decode().rstrip("=")
    api = {
        "id": "abc",
        "threadId": "t1",
        "labelIds": ["INBOX", "UNREAD"],
        "snippet": "Price",
        "payload": {
            "mimeType": "multipart/alternative",
            "headers": [
                {"name": "From", "value": "Client <c@example.test>"},
                {"name": "Subject", "value": "Hi"},
                {"name": "Date", "value": "Mon, 28 Dec 2026 10:00:00 +0000"},
            ],
            "parts": [
                {
                    "mimeType": "text/plain",
                    "headers": [
                        {"name": "Content-Type", "value": 'text/plain; charset="UTF-8"'},
                        {"name": "Content-Transfer-Encoding", "value": "quoted-printable"},
                    ],
                    "body": {"data": qp_body},
                },
                {"mimeType": "text/html", "headers": [], "body": {"data": html_body}},
                {"mimeType": "application/pdf", "filename": "a.pdf", "body": {"attachmentId": "x"}},
            ],
        },
    }
    msg = gm.parse_full_payload(api)
    assert msg.text_body == "Price = $500 and a softbreak"
    assert msg.html_body == "<p>Hello – world</p>"
    assert msg.labels == ["INBOX", "UNREAD"] and msg.thread_id == "t1"
    assert msg.attachments == ["a.pdf"]


def test_build_mime_validation_and_header_injection() -> None:
    with pytest.raises(ValueError):
        gm.build_mime("not-an-email", "s", "b")
    mime = gm.build_mime("a@example.test", "Hello\r\nBcc: evil@example.test", "body", in_reply_to="<x@y>")
    assert mime["Bcc"] is None
    assert "\n" not in str(mime["Subject"])
    assert mime["In-Reply-To"] == "<x@y>" and mime["References"] == "<x@y>"


# --------------------------------------------------------------------------- real client (mocked)


def test_list_messages_paginates_and_sends_label_params(recorder_factory) -> None:
    pages = {
        "": {"messages": [{"id": "1", "threadId": "t1"}, {"id": "2", "threadId": "t2"}], "nextPageToken": "p2"},
        "p2": {"messages": [{"id": "3", "threadId": "t3"}]},
    }

    def route(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bearer tok-1"
        assert request.url.path == "/gmail/v1/users/me/messages"
        return httpx.Response(200, json=pages[request.url.params.get("pageToken", "")])

    rec = recorder_factory(route)
    client = gm.GmailClient(_provider(), http=rec.client())
    refs = client.list_messages("from:upwork.com newer_than:1d", label=["INBOX", "Label_7"], max_results=10)
    assert [r["id"] for r in refs] == ["1", "2", "3"]
    first = rec.requests[0].url.params
    assert first.get_list("labelIds") == ["INBOX", "Label_7"]
    assert first["q"] == "from:upwork.com newer_than:1d"


def test_get_message_raw_and_401_refresh(fixtures_dir: Path, recorder_factory) -> None:
    raw = _raw_of(fixtures_dir / "emails" / "fiverr_brief.eml")
    calls = {"n": 0}

    def route(request: httpx.Request) -> httpx.Response:
        if request.url.host == "oauth2.googleapis.com":
            return httpx.Response(200, json={"access_token": "tok-2", "expires_in": 3600})
        calls["n"] += 1
        if request.headers["Authorization"] == "Bearer tok-1":
            return httpx.Response(401, json={"error": {"message": "Invalid Credentials"}})
        assert request.url.params["format"] == "raw"
        return httpx.Response(200, json={"id": "m9", "threadId": "t9", "labelIds": ["INBOX"], "raw": raw})

    rec = recorder_factory(route)
    provider = _provider()
    provider._http = rec.client()  # token refresh goes through the same mock
    client = gm.GmailClient(provider, http=rec.client())
    msg = client.get_message("m9")
    assert calls["n"] == 2
    assert msg.id == "m9" and msg.thread_id == "t9" and msg.labels == ["INBOX"]
    assert "Landing page for a SaaS waitlist" in msg.html_body


def test_errors_are_plain_and_redacted(recorder_factory) -> None:
    rec = recorder_factory(lambda r: httpx.Response(403, json={"error": {"message": "Request had insufficient authentication scopes."}}))
    client = gm.GmailClient(_provider(), http=rec.client())
    with pytest.raises(gm.IntegrationError) as info:
        client.list_messages()
    assert "missing permission" in str(info.value) and info.value.status_code == 403
    assert "tok-1" not in str(info.value)
    assert gm.GmailClient(None).health().status == "missing_key"


def test_labels_and_mark_read(recorder_factory) -> None:
    rec = recorder_factory(lambda r: httpx.Response(200, json={"id": "1", "labelIds": ["INBOX", "Label_1"]}))
    client = gm.GmailClient(_provider(), http=rec.client())
    assert client.add_label("1", "Label_1") == ["INBOX", "Label_1"]
    client.mark_read("1")
    bodies = rec.bodies()
    assert bodies[0] == {"addLabelIds": ["Label_1"], "removeLabelIds": []}
    assert bodies[1] == {"addLabelIds": [], "removeLabelIds": ["UNREAD"]}
    assert all(r.url.path.endswith("/messages/1/modify") for r in rec.requests)


def _send_router(recorder_factory):
    def route(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/drafts"):
            return httpx.Response(200, json={"id": "d1", "message": {"id": "m1"}})
        if request.url.path.endswith("/messages/send"):
            return httpx.Response(200, json={"id": "sent1", "threadId": "t1"})
        return httpx.Response(404)

    return recorder_factory(route)


@pytest.mark.parametrize(
    ("kwargs", "reason"),
    [
        ({}, "sending is off"),
        ({"allow_send": True}, "no 'Stop all sending' check"),
        ({"allow_send": True, "is_sending_stopped": lambda: True}, "'Stop all sending' is on"),
        ({"allow_send": True, "is_sending_stopped": lambda: 1 / 0}, "could not be read"),
    ],
)
def test_send_is_blocked_and_saved_as_draft(recorder_factory, kwargs, reason) -> None:
    rec = _send_router(recorder_factory)
    client = gm.GmailClient(_provider(), http=rec.client())
    result = client.send_message("lead@example.test", "Re: your project", "Thanks!", thread_id="t1", **kwargs)
    assert result.send_mode == "not_sent" and not result.confirmed
    assert reason in result.detail
    assert result.draft_id == "d1"
    assert all(not r.url.path.endswith("/messages/send") for r in rec.requests)


def test_send_when_explicitly_allowed(recorder_factory) -> None:
    rec = _send_router(recorder_factory)
    client = gm.GmailClient(_provider(), http=rec.client())
    result = client.send_message(
        "lead@example.test",
        "Re: your project",
        "Thanks!",
        thread_id="t1",
        in_reply_to="<orig@x>",
        allow_send=True,
        is_sending_stopped=lambda: False,
    )
    assert result.send_mode == "api" and result.confirmed and result.external_id == "sent1"
    body = rec.bodies()[-1]
    assert body["threadId"] == "t1"
    mime = message_from_bytes(gm.b64url_decode(body["raw"]), policy=policy.default)
    assert mime["In-Reply-To"] == "<orig@x>" and mime["To"] == "lead@example.test"


def test_duplicate_key_blocks_send_without_draft(recorder_factory) -> None:
    rec = _send_router(recorder_factory)
    client = gm.GmailClient(_provider(), http=rec.client())
    result = client.send_message(
        "lead@example.test", "s", "b",
        allow_send=True, is_sending_stopped=lambda: False,
        idempotency_key="lead1:camp1:step1", already_sent=lambda key: key == "lead1:camp1:step1",
    )  # fmt: skip
    assert result.send_mode == "not_sent" and "already sent" in result.detail
    assert rec.requests == []


def test_create_draft_payload(recorder_factory) -> None:
    rec = _send_router(recorder_factory)
    client = gm.GmailClient(_provider(), http=rec.client())
    draft = client.create_draft("a@example.test", "Subj", "Body", thread_id="t5", html_body="<p>Body</p>")
    assert draft["id"] == "d1"
    body = rec.bodies()[0]
    assert body["message"]["threadId"] == "t5"
    mime = message_from_bytes(gm.b64url_decode(body["message"]["raw"]), policy=policy.default)
    assert mime.get_content_type() == "multipart/alternative"


# --------------------------------------------------------------------------- practice client


def test_practice_client_reads_folder_and_filters(fixtures_dir: Path) -> None:
    client = gm.PracticeGmailClient(fixtures_dir / "emails")
    assert client.health().status == "practice"
    all_refs = client.list_messages(max_results=100)
    assert len(all_refs) == 10
    upwork = client.list_messages("from:upwork.com", max_results=100)
    assert {r["id"] for r in upwork} >= {"upwork_alert_multi", "upwork_payment"}
    assert "fiverr_brief" not in {r["id"] for r in upwork}
    assert [r["id"] for r in client.list_messages('subject:"payment received"')] == ["upwork_payment"]
    client.mark_read("upwork_payment")
    assert "upwork_payment" not in {r["id"] for r in client.list_messages("is:unread", max_results=100)}
    client.add_label("fiverr_brief", "GTM/Leads")
    assert [r["id"] for r in client.list_messages(label="GTM/Leads")] == ["fiverr_brief"]
    with pytest.raises(gm.IntegrationError):
        client.get_message("nope")


def test_practice_client_json_formats(tmp_path: Path, fixtures_dir: Path) -> None:
    (tmp_path / "simple.json").write_text(
        json.dumps({"from": "Buyer <b@example.test>", "subject": "Need a site", "text_body": "Hi", "date": "2026-12-28T10:00:00+00:00"}),
        encoding="utf-8",
    )
    (tmp_path / "raw.json").write_text(
        json.dumps({"id": "r1", "raw": _raw_of(fixtures_dir / "emails" / "fiverr_message.eml"), "labelIds": ["INBOX"]}),
        encoding="utf-8",
    )
    client = gm.PracticeGmailClient(tmp_path)
    simple = client.get_message("simple")
    assert simple.from_email == "b@example.test" and simple.labels == ["INBOX", "UNREAD"]
    assert "techstartup_ana" in client.get_message("r1").subject


def test_practice_send_guard(fixtures_dir: Path) -> None:
    client = gm.PracticeGmailClient(fixtures_dir / "emails")
    blocked = client.send_message("x@example.test", "s", "b")
    assert blocked.send_mode == "not_sent" and blocked.draft_id == "practice-draft-1"
    assert client.sent == [] and len(client.drafts) == 1
    sent = client.send_message("x@example.test", "s", "b", allow_send=True, is_sending_stopped=lambda: False)
    assert sent.send_mode == "practice" and sent.confirmed and len(client.sent) == 1
