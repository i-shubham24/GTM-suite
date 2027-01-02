"""IMAP reply polling: parsing, matching replies to our sends, dedupe and client isolation (offline)."""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from core.connectors.real import mailbox as mb
from core.db.models import InboxItemRecord, ProcessedInboundEmail, SendRecord
from pillars.outbound.outbound_flow import mailbox_replies as mr

OUR_ID = "<abc123@assignxperts.test>"


def _raw(*, frm: str, msg_id: str, body: str, in_reply_to: str = "", subject: str = "Re: Quick question", extra: str = "") -> bytes:
    headers = [f"From: Prospect <{frm}>", "To: sales@assignxperts.test", f"Subject: {subject}", f"Message-ID: {msg_id}",
               "Date: Fri, 01 Jan 2027 10:00:00 +0000", "Content-Type: text/plain; charset=utf-8"]
    if in_reply_to:
        headers.append(f"In-Reply-To: {in_reply_to}")
    if extra:
        headers.append(extra)
    return ("\r\n".join(headers) + "\r\n\r\n" + body).encode("utf-8")


def _sent(db: Session, client_id: str, to: str, message_id: str = "") -> SendRecord:
    item = InboxItemRecord(client_id=client_id, pillar="outbound", platform="email", channel_label=to, title="t",
                           draft_text="hi", decision="sent", send_mode="api", source_ref=f"test:{to}")
    db.add(item)
    db.flush()
    row = SendRecord(client_id=client_id, inbox_item_id=item.id, pillar="outbound", channel="email", send_mode="api",
                     external_message_id=message_id)
    db.add(row)
    db.flush()
    return row


def test_parse_keeps_only_the_new_part_of_a_reply() -> None:
    msg = mb.parse_inbound(_raw(
        frm="Jane@Acme.io", msg_id="<r1@acme.io>", in_reply_to=OUR_ID,
        body="Yes, interested. Can we talk Tuesday?\n\nOn Thu, Dec 31, 2026 at 9:00 AM Sales wrote:\n> Hi Jane, quick question\n",
    ))
    assert msg is not None
    assert msg.sender_email == "jane@acme.io"
    assert msg.in_reply_to == OUR_ID
    assert msg.text == "Yes, interested. Can we talk Tuesday?"
    assert not msg.is_bounce


def test_parse_detects_bounce_and_failed_recipient() -> None:
    msg = mb.parse_inbound(_raw(
        frm="mailer-daemon@googlemail.com", msg_id="<b1@google>", subject="Delivery Status Notification (Failure)",
        body="Address not found.\nFinal-Recipient: rfc822; gone@acme.io\n",
    ))
    assert msg is not None and msg.is_bounce
    assert msg.bounced_recipient == "gone@acme.io"


def test_imap_host_defaults_from_gmail_smtp(monkeypatch: pytest.MonkeyPatch) -> None:
    s = mb.get_settings().model_copy(update={"smtp_host": "smtp.gmail.com", "imap_host": ""})
    monkeypatch.setattr(mb, "get_settings", lambda: s)
    assert mb.imap_host() == "imap.gmail.com"


def test_match_by_in_reply_to_routes_to_the_sending_client(db: Session) -> None:
    _sent(db, "assignxperts", "jane@acme.io", OUR_ID)
    msg = mb.parse_inbound(_raw(frm="jane@acme.io", msg_id="<r2@acme.io>", in_reply_to=OUR_ID, body="Interested"))
    assert mr.match_reply(db, msg) == ("assignxperts", "jane@acme.io", "in_reply_to")


def test_unrelated_mail_is_ignored_and_remembered_without_body(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    _sent(db, "assignxperts", "jane@acme.io", OUR_ID)
    inbox = [
        mb.parse_inbound(_raw(frm="newsletter@shop.com", msg_id="<n1@shop>", body="50% off!")),
        mb.parse_inbound(_raw(frm="jane@acme.io", msg_id="<r3@acme.io>", in_reply_to=OUR_ID, body="Interested, send details")),
    ]
    _patch_mailbox(monkeypatch, inbox)
    calls: list[dict[str, Any]] = []
    monkeypatch.setattr(mr, "handle_outbound_reply", lambda db, cid, **kw: calls.append({"cid": cid, **kw}) or {"category": "interested"})

    first = mr.poll_mailbox_replies(db, only_client="assignxperts")
    assert first["matched"] == 1 and first["sorted"] == 1
    assert calls[0]["cid"] == "assignxperts" and calls[0]["sender_email"] == "jane@acme.io"
    rows = db.scalars(select(ProcessedInboundEmail)).all()
    assert {r.match_rule for r in rows} == {"none", "in_reply_to"}

    # Second poll: both messages already processed, nothing sorted twice.
    again = mr.poll_mailbox_replies(db, only_client="assignxperts")
    assert again["checked"] == 0 and len(calls) == 1


def test_other_clients_reply_is_left_for_that_client(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    _sent(db, "humble_solutions", "bob@beta.io", "<h1@humble.test>")
    _patch_mailbox(monkeypatch, [mb.parse_inbound(_raw(frm="bob@beta.io", msg_id="<r4@beta>", in_reply_to="<h1@humble.test>", body="Sure"))])
    calls: list[str] = []
    monkeypatch.setattr(mr, "handle_outbound_reply", lambda db, cid, **kw: calls.append(cid) or {"category": "interested"})

    assert mr.poll_mailbox_replies(db, only_client="assignxperts")["matched"] == 0
    assert mr.poll_mailbox_replies(db, only_client="humble_solutions")["matched"] == 1
    assert calls == ["humble_solutions"]


def test_bounce_is_matched_by_failed_recipient(db: Session) -> None:
    _sent(db, "assignxperts", "gone@acme.io")
    msg = mb.parse_inbound(_raw(frm="mailer-daemon@googlemail.com", msg_id="<b2@g>", body="Final-Recipient: rfc822; gone@acme.io"))
    assert mr.match_reply(db, msg) == ("assignxperts", "gone@acme.io", "bounce")


def test_polling_off_without_mailbox_settings(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mr, "imap_configured", lambda: False)
    out = mr.poll_mailbox_replies(db)
    assert out["checked"] == 0 and "off" in out["warnings"][0]


def _patch_mailbox(monkeypatch: pytest.MonkeyPatch, inbox: list[Any]) -> None:
    monkeypatch.setattr(mr, "imap_configured", lambda: True)
    monkeypatch.setattr(mr, "fetch_recent_inbound", lambda **kw: (inbox, ""))
    monkeypatch.setattr(mr, "_mailbox_address", lambda: "sales@assignxperts.test")
    monkeypatch.setattr(mr, "_own_addresses", lambda: {"sales@assignxperts.test"})
