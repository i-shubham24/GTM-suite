from __future__ import annotations

import httpx
import pytest

from core.integrations import telegram_bot as tg

SECRET = "test-secret-0123456789abcdef"
NOW = 1_767_000_000.0
CHAT = 555123
ITEM = "3f2b1c9e-7a44-4c1e-9d55-0a1b2c3d4e5f"  # UUID, 36 chars


def test_sign_and_verify_round_trip_all_actions() -> None:
    for action in ("approve", "fix", "skip", "stop_all"):
        data = tg.sign_callback(action, ITEM, SECRET, chat_id=CHAT, now=NOW)
        assert len(data.encode()) <= tg.CALLBACK_DATA_MAX_BYTES
        check = tg.verify_callback(data, SECRET, chat_id=CHAT, now=NOW + 60)
        assert check.valid and check.action == action and check.item_id == ITEM


def test_forged_or_tampered_callbacks_rejected() -> None:
    data = tg.sign_callback("skip", ITEM, SECRET, chat_id=CHAT, now=NOW)
    code, item, issued, sig = data.split(":")
    # Change the action but keep the signature.
    forged = ":".join(["a", item, issued, sig])
    assert not tg.verify_callback(forged, SECRET, chat_id=CHAT, now=NOW).valid
    # Change the item id.
    assert not tg.verify_callback(":".join([code, "other-item", issued, sig]), SECRET, chat_id=CHAT, now=NOW).valid
    # Wrong secret.
    assert not tg.verify_callback(data, "another-secret-0123456789", chat_id=CHAT, now=NOW).valid
    # Replayed in another chat.
    other = tg.verify_callback(data, SECRET, chat_id=999, now=NOW)
    assert not other.valid and "another chat" in other.reason
    # Garbage.
    for junk in ("", "a:b", "z:item:abc:sig", "a:bad|id:abc:sig", "a:" + "x" * 41 + ":abc:sig"):
        assert not tg.verify_callback(junk, SECRET, chat_id=CHAT, now=NOW).valid


def test_expiry_and_future_issue_time() -> None:
    data = tg.sign_callback("approve", "item1", SECRET, now=NOW)
    expired = tg.verify_callback(data, SECRET, now=NOW + tg.DEFAULT_MAX_AGE_SECONDS + 1)
    assert not expired.valid and "expired" in expired.reason
    assert tg.verify_callback(data, SECRET, now=NOW + 10**8, max_age_seconds=None).valid
    assert not tg.verify_callback(data, SECRET, now=NOW - 3600).valid


def test_bad_inputs_when_signing() -> None:
    with pytest.raises(tg.TelegramSignatureError):
        tg.sign_callback("approve", ITEM, "short")
    with pytest.raises(tg.TelegramSignatureError):
        tg.sign_callback("approve", "has:colon", SECRET)
    with pytest.raises(tg.TelegramSignatureError):
        tg.sign_callback("approve", "x" * 41, SECRET)
    with pytest.raises(tg.TelegramSignatureError):
        tg.sign_callback("delete", ITEM, SECRET)  # type: ignore[arg-type]
    assert not tg.verify_callback("a:i:1:s", "short").valid


def test_keyboard_and_message_layout() -> None:
    payload = tg.build_approval_message(
        item_id=ITEM,
        title="Reply to <Bright Dental> & co",
        secret=SECRET,
        chat_id=CHAT,
        summary="Draft reply ready" * 400,
        pillar="Inbound",
        confidence=0.87,
        reasons=["Matches FAQ #3"],
        link="https://gtm.example.test/inbox/1",
        now=NOW,
    )
    assert payload["chat_id"] == CHAT and payload["parse_mode"] == "HTML"
    assert len(payload["text"]) <= tg.MESSAGE_MAX_CHARS
    assert "&lt;Bright Dental&gt; &amp; co" in payload["text"]
    rows = payload["reply_markup"]["inline_keyboard"]
    assert [b["text"] for b in rows[0]] == ["✅ Approve", "✏️ Fix", "⏭ Skip"]
    assert rows[1][0]["text"] == "🛑 Stop all sending"
    for row in rows:
        for button in row:
            assert tg.verify_callback(button["callback_data"], SECRET, chat_id=CHAT, now=NOW).valid
    short = tg.build_approval_message(item_id="i1", title="T", secret=SECRET, include_stop_all=False, now=NOW)
    assert len(short["reply_markup"]["inline_keyboard"]) == 1 and "chat_id" not in short
    assert "Confidence" not in short["text"]


def _update(data: str, *, chat: int = CHAT, user: int = 42) -> dict:
    return {
        "update_id": 1,
        "callback_query": {
            "id": "cbq-1",
            "from": {"id": user, "username": "priya"},
            "message": {"message_id": 77, "chat": {"id": chat}},
            "data": data,
        },
    }


def test_parse_callback_update() -> None:
    data = tg.sign_callback("approve", ITEM, SECRET, chat_id=CHAT, now=NOW)
    decision = tg.parse_callback_update(_update(data), SECRET, allowed_user_ids={42}, now=NOW)
    assert decision is not None and decision.valid
    assert (decision.action, decision.item_id, decision.chat_id, decision.message_id) == ("approve", ITEM, CHAT, 77)
    blocked = tg.parse_callback_update(_update(data, user=7), SECRET, allowed_user_ids={42}, now=NOW)
    assert blocked is not None and not blocked.valid and "not allowed" in blocked.reason
    other_chat = tg.parse_callback_update(_update(data, chat=1), SECRET, now=NOW)
    assert other_chat is not None and not other_chat.valid
    assert tg.parse_callback_update({"update_id": 2, "message": {"text": "hi"}}, SECRET) is None


def test_sender_posts_and_redacts_token(recorder_factory) -> None:
    token = "123456:ABCdef_secret-token"

    def route(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/sendMessage"):
            return httpx.Response(200, json={"ok": True, "result": {"message_id": 901}})
        return httpx.Response(400, json={"ok": False, "description": f"Bad Request: bot{token} chat not found"})

    rec = recorder_factory(route)
    sender = tg.TelegramSender(token, http=rec.client())
    payload = tg.build_approval_message(item_id="i1", title="T", secret=SECRET, chat_id=CHAT, now=NOW)
    result = sender.send_approval(payload)
    assert result.confirmed and result.external_id == "901" and result.send_mode == "api"
    sent = rec.bodies()[0]
    assert sent["chat_id"] == CHAT and sent["reply_markup"]["inline_keyboard"]
    assert rec.requests[0].url.path == f"/bot{token}/sendMessage"
    with pytest.raises(tg.IntegrationError) as info:
        sender.clear_buttons(CHAT, 77)
    assert token not in str(info.value) and "ABCdef" not in str(info.value)
    assert sender.send_approval({"text": "x"}).error == "chat_id is required."
    with pytest.raises(tg.IntegrationError):
        tg.TelegramSender("")
