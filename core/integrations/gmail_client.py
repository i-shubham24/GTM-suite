"""Gmail REST client (httpx) plus a practice stand-in with the same interface.

Read side: ``list_messages`` -> ids, ``get_message`` -> :class:`GmailMessage`
(subject, from, to, date, text and HTML bodies, labels). Messages are fetched
in ``format=raw`` and parsed with Python's ``email`` package, so multipart /
alternative, quoted-printable, base64 and RFC 2047 headers are all decoded the
standard way. ``parse_full_payload`` also handles ``format=full`` JSON.

Write side: labels, mark-as-read and drafts. **Sending is off by default.**
``send_message`` sends only when the caller passes ``allow_send=True`` *and* a
``is_sending_stopped`` callable that returns ``False`` (the global "Stop all
sending" switch). In every other case a draft is saved for a person instead.
If the switch cannot be read, the client fails closed (no send).

Scopes: read = ``gmail.readonly``; labels / mark read = ``gmail.modify``;
drafts = ``gmail.compose``; real sending = ``gmail.send`` (or compose).
"""

from __future__ import annotations

import base64
import copy
import json
import quopri
import re
import shlex
from abc import ABC, abstractmethod
from collections.abc import Callable, Iterable
from email import message_from_bytes, policy
from email.message import EmailMessage, Message
from email.utils import getaddresses, parsedate_to_datetime
from pathlib import Path
from typing import Any

import httpx
from pydantic import BaseModel, ConfigDict, Field

from core.integrations.google_auth import GoogleTokenProvider
from core.integrations.types import (
    DEFAULT_TIMEOUT_SECONDS,
    IntegrationError,
    IntegrationHealth,
    IntegrationSendResult,
    redact,
)

GMAIL_API_BASE = "https://gmail.googleapis.com/gmail/v1"
SERVICE = "gmail"
MAX_PAGE_SIZE = 500


class GmailMessage(BaseModel):
    """A parsed email. ``as_dict()`` uses the key ``from`` (not ``from_``)."""

    model_config = ConfigDict(populate_by_name=True)

    id: str
    thread_id: str = ""
    from_: str = Field(default="", alias="from")
    to: str = ""
    cc: str = ""
    subject: str = ""
    date: str = ""  # ISO 8601 when the Date header parses, else the raw header
    message_id: str = ""  # RFC 5322 Message-ID, used for In-Reply-To
    references: str = ""
    text_body: str = ""
    html_body: str = ""
    labels: list[str] = Field(default_factory=list)
    snippet: str = ""
    attachments: list[str] = Field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return self.model_dump(by_alias=True)

    @property
    def from_email(self) -> str:
        pairs = getaddresses([self.from_])
        return pairs[0][1].lower() if pairs and pairs[0][1] else ""


# ---------------------------------------------------------------------------
# Decoding helpers
# ---------------------------------------------------------------------------


def b64url_decode(data: str) -> bytes:
    """Decode base64url (Gmail drops the ``=`` padding)."""
    cleaned = re.sub(r"\s+", "", data or "")
    cleaned += "=" * (-len(cleaned) % 4)
    return base64.urlsafe_b64decode(cleaned.encode("ascii"))


def b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _iso_date(raw: str) -> str:
    if not raw:
        return ""
    try:
        return parsedate_to_datetime(raw).isoformat()
    except (TypeError, ValueError, IndexError):
        return raw


def _decode_bytes(payload: bytes, charset: str | None) -> str:
    for cs in (charset, "utf-8"):
        if not cs:
            continue
        try:
            return payload.decode(cs)
        except (LookupError, UnicodeDecodeError):
            continue
    return payload.decode("utf-8", errors="replace")


def _part_text(part: Message) -> str:
    try:
        content = part.get_content()  # type: ignore[attr-defined]
        if isinstance(content, bytes):
            return _decode_bytes(content, part.get_content_charset())
        return str(content)
    except (LookupError, UnicodeError, KeyError, AttributeError, ValueError):
        payload = part.get_payload(decode=True) or b""
        if isinstance(payload, str):
            return payload
        return _decode_bytes(payload, part.get_content_charset())


def parse_rfc822(
    raw: bytes,
    *,
    message_id: str = "",
    thread_id: str = "",
    labels: Iterable[str] | None = None,
    snippet: str = "",
) -> GmailMessage:
    """Parse a full RFC 822 message (``.eml`` bytes or Gmail ``format=raw``)."""
    msg = message_from_bytes(raw, policy=policy.default)
    text_body = ""
    html_body = ""
    attachments: list[str] = []
    for part in msg.walk():
        if part.is_multipart():
            continue
        disposition = (part.get_content_disposition() or "").lower()
        ctype = part.get_content_type()
        if disposition == "attachment":
            attachments.append(part.get_filename() or ctype)
            continue
        if ctype == "text/plain" and not text_body:
            text_body = _part_text(part)
        elif ctype == "text/html" and not html_body:
            html_body = _part_text(part)
    return GmailMessage(
        id=message_id,
        thread_id=thread_id,
        **{"from": str(msg.get("From", "") or "")},
        to=str(msg.get("To", "") or ""),
        cc=str(msg.get("Cc", "") or ""),
        subject=str(msg.get("Subject", "") or ""),
        date=_iso_date(str(msg.get("Date", "") or "")),
        message_id=str(msg.get("Message-ID", "") or ""),
        references=str(msg.get("References", "") or ""),
        text_body=text_body,
        html_body=html_body,
        labels=list(labels or []),
        snippet=snippet,
        attachments=attachments,
    )


_QP_SIGNS = re.compile(rb"=(?:\r?\n|[0-9A-F]{2})")
_CHARSET_RE = re.compile(r'charset="?([A-Za-z0-9._-]+)"?', re.I)


def _headers_map(headers: list[dict[str, str]] | None) -> dict[str, str]:
    out: dict[str, str] = {}
    for header in headers or []:
        name = str(header.get("name", "")).lower()
        if name and name not in out:
            out[name] = str(header.get("value", ""))
    return out


def _decode_full_part_body(part: dict[str, Any]) -> str:
    headers = _headers_map(part.get("headers"))
    data = (part.get("body") or {}).get("data") or ""
    if not data:
        return ""
    payload = b64url_decode(data)
    # Gmail normally returns already-decoded bytes; decode QP only when the
    # part declares it *and* the bytes still look QP-encoded.
    if headers.get("content-transfer-encoding", "").lower() == "quoted-printable" and _QP_SIGNS.search(payload):
        payload = quopri.decodestring(payload)
    match = _CHARSET_RE.search(headers.get("content-type", ""))
    return _decode_bytes(payload, match.group(1) if match else None)


def parse_full_payload(api_message: dict[str, Any]) -> GmailMessage:
    """Parse a Gmail API ``format=full`` message JSON."""
    payload = api_message.get("payload") or {}
    headers = _headers_map(payload.get("headers"))
    text_body = ""
    html_body = ""
    attachments: list[str] = []
    stack = [payload]
    while stack:
        part = stack.pop(0)
        children = part.get("parts") or []
        if children:
            stack = list(children) + stack
            continue
        mime = str(part.get("mimeType", "")).lower()
        filename = str(part.get("filename") or "")
        if filename or (part.get("body") or {}).get("attachmentId"):
            attachments.append(filename or mime)
            continue
        if mime == "text/plain" and not text_body:
            text_body = _decode_full_part_body(part)
        elif mime == "text/html" and not html_body:
            html_body = _decode_full_part_body(part)
    return GmailMessage(
        id=str(api_message.get("id", "")),
        thread_id=str(api_message.get("threadId", "")),
        **{"from": headers.get("from", "")},
        to=headers.get("to", ""),
        cc=headers.get("cc", ""),
        subject=headers.get("subject", ""),
        date=_iso_date(headers.get("date", "")),
        message_id=headers.get("message-id", ""),
        references=headers.get("references", ""),
        text_body=text_body,
        html_body=html_body,
        labels=[str(x) for x in api_message.get("labelIds") or []],
        snippet=str(api_message.get("snippet", "")),
        attachments=attachments,
    )


def _clean_header(value: str | None) -> str:
    return re.sub(r"[\r\n]+", " ", value or "").strip()


def build_mime(
    to: str,
    subject: str,
    body: str,
    *,
    from_addr: str = "",
    cc: str = "",
    in_reply_to: str = "",
    references: str = "",
    html_body: str = "",
) -> EmailMessage:
    """Build a MIME message. Rejects obviously bad recipients."""
    to_clean = _clean_header(to)
    addresses = [addr for _, addr in getaddresses([to_clean]) if addr]
    if not addresses or any("@" not in a for a in addresses):
        raise ValueError("A valid recipient email address is required.")
    mime = EmailMessage()
    mime["To"] = to_clean
    if from_addr:
        mime["From"] = _clean_header(from_addr)
    if cc:
        mime["Cc"] = _clean_header(cc)
    mime["Subject"] = _clean_header(subject)
    if in_reply_to:
        mime["In-Reply-To"] = _clean_header(in_reply_to)
        mime["References"] = _clean_header(references) or _clean_header(in_reply_to)
    elif references:
        mime["References"] = _clean_header(references)
    mime.set_content(body or "")
    if html_body:
        mime.add_alternative(html_body, subtype="html")
    return mime


# ---------------------------------------------------------------------------
# Shared interface + guarded send
# ---------------------------------------------------------------------------


class MailboxClient(ABC):
    """Common interface for :class:`GmailClient` and :class:`PracticeGmailClient`."""

    mode: str = "practice"

    @abstractmethod
    def list_messages(self, query: str = "", label: str | list[str] | None = None, max_results: int = 20) -> list[dict[str, str]]:
        """Return ``[{"id", "threadId"}]`` newest first."""

    @abstractmethod
    def get_message(self, message_id: str) -> GmailMessage:
        """Fetch and parse one message."""

    @abstractmethod
    def modify_labels(self, message_id: str, add: list[str] | None = None, remove: list[str] | None = None) -> list[str]:
        """Add/remove label ids; returns the message's labels afterwards."""

    @abstractmethod
    def _create_draft_mime(self, mime: EmailMessage, thread_id: str = "") -> dict[str, Any]:
        """Store a draft; returns ``{"id": draft_id, "message": {...}}``."""

    @abstractmethod
    def _send_mime(self, mime: EmailMessage, thread_id: str = "") -> dict[str, Any]:
        """Actually send. Only ever called by :meth:`send_message` after all checks pass."""

    @abstractmethod
    def health(self) -> IntegrationHealth:
        """Report configuration / connectivity."""

    # -- conveniences -----------------------------------------------------

    def fetch_messages(self, query: str = "", label: str | list[str] | None = None, max_results: int = 20) -> list[GmailMessage]:
        return [self.get_message(ref["id"]) for ref in self.list_messages(query, label, max_results)]

    def add_label(self, message_id: str, label_id: str) -> list[str]:
        return self.modify_labels(message_id, add=[label_id])

    def mark_read(self, message_id: str) -> list[str]:
        return self.modify_labels(message_id, remove=["UNREAD"])

    def create_draft(
        self,
        to: str,
        subject: str,
        body: str,
        *,
        thread_id: str = "",
        in_reply_to: str = "",
        references: str = "",
        html_body: str = "",
        cc: str = "",
        from_addr: str = "",
    ) -> dict[str, Any]:
        mime = build_mime(
            to,
            subject,
            body,
            from_addr=from_addr,
            cc=cc,
            in_reply_to=in_reply_to,
            references=references,
            html_body=html_body,
        )
        return self._create_draft_mime(mime, thread_id)

    def send_message(
        self,
        to: str,
        subject: str,
        body: str,
        *,
        thread_id: str = "",
        in_reply_to: str = "",
        references: str = "",
        html_body: str = "",
        cc: str = "",
        from_addr: str = "",
        allow_send: bool = False,
        is_sending_stopped: Callable[[], bool] | None = None,
        idempotency_key: str = "",
        already_sent: Callable[[str], bool] | None = None,
    ) -> IntegrationSendResult:
        """Send only when explicitly allowed; otherwise save a draft.

        ``is_sending_stopped`` is the global kill switch: it must be supplied
        and must return ``False`` for a real send. ``already_sent`` lets the
        caller block duplicates by ``idempotency_key`` (lead+campaign+step).
        """
        try:
            mime = build_mime(
                to,
                subject,
                body,
                from_addr=from_addr,
                cc=cc,
                in_reply_to=in_reply_to,
                references=references,
                html_body=html_body,
            )
        except ValueError as exc:
            return IntegrationSendResult(service=SERVICE, send_mode="not_sent", error=str(exc))

        if idempotency_key and already_sent is not None:
            try:
                duplicate = bool(already_sent(idempotency_key))
            except Exception:  # noqa: BLE001 - fail closed
                duplicate = True
            if duplicate:
                return IntegrationSendResult(
                    service=SERVICE,
                    send_mode="not_sent",
                    detail="Not sent: this message was already sent (or the duplicate check failed).",
                )

        block_reason = ""
        if not allow_send:
            block_reason = "Not sent: sending is off for this call. Saved as a draft for a person to review."
        elif is_sending_stopped is None:
            block_reason = "Not sent: no 'Stop all sending' check was supplied. Saved as a draft."
        else:
            try:
                stopped = bool(is_sending_stopped())
            except Exception:  # noqa: BLE001 - fail closed
                stopped = True
                block_reason = "Not sent: the 'Stop all sending' switch could not be read. Saved as a draft."
            if stopped and not block_reason:
                block_reason = "Not sent: 'Stop all sending' is on. Saved as a draft."

        if block_reason:
            try:
                draft = self._create_draft_mime(mime, thread_id)
            except IntegrationError as exc:
                return IntegrationSendResult(
                    service=SERVICE, send_mode="not_sent", detail=block_reason, error=f"Draft not saved: {exc}"
                )
            return IntegrationSendResult(
                service=SERVICE, send_mode="not_sent", detail=block_reason, draft_id=str(draft.get("id", ""))
            )

        try:
            sent = self._send_mime(mime, thread_id)
        except IntegrationError as exc:
            return IntegrationSendResult(service=SERVICE, send_mode="not_sent", error=str(exc))
        return IntegrationSendResult(
            service=SERVICE,
            send_mode="api" if self.mode == "real" else "practice",
            confirmed=bool(sent.get("id")),
            external_id=str(sent.get("id", "")),
            detail="Sent." if self.mode == "real" else "Practice send recorded (nothing left this computer).",
        )


# ---------------------------------------------------------------------------
# Real client
# ---------------------------------------------------------------------------


class GmailClient(MailboxClient):
    mode = "real"

    def __init__(
        self,
        token_provider: GoogleTokenProvider | None,
        *,
        user_id: str = "me",
        http: httpx.Client | None = None,
        base_url: str = GMAIL_API_BASE,
    ) -> None:
        self.tokens = token_provider
        self.user_id = user_id
        self._http = http
        self.base_url = base_url.rstrip("/")

    def _client(self) -> httpx.Client:
        if self._http is None:
            self._http = httpx.Client(timeout=DEFAULT_TIMEOUT_SECONDS)
        return self._http

    def _url(self, path: str) -> str:
        return f"{self.base_url}/users/{self.user_id}/{path.lstrip('/')}"

    def _request(self, method: str, path: str, *, params: Any = None, json_body: Any = None) -> dict[str, Any]:
        if self.tokens is None:
            raise IntegrationError("Gmail is not connected. Add a Google token file first.")
        for attempt in range(2):
            headers = self.tokens.auth_headers()
            try:
                resp = self._client().request(
                    method,
                    self._url(path),
                    params=params,
                    json=json_body,
                    headers=headers,
                    timeout=DEFAULT_TIMEOUT_SECONDS,
                )
            except httpx.HTTPError as exc:
                raise IntegrationError(f"Could not reach Gmail: {redact(str(exc))}") from exc
            if resp.status_code == 401 and attempt == 0:
                self.tokens.refresh()
                continue
            if resp.status_code >= 400:
                raise IntegrationError(self._error_text(resp), status_code=resp.status_code)
            if not resp.content:
                return {}
            try:
                data = resp.json()
            except ValueError as exc:
                raise IntegrationError("Gmail returned a response that is not JSON.") from exc
            return data if isinstance(data, dict) else {"items": data}
        raise IntegrationError("Gmail rejected the saved Google sign-in.", status_code=401)  # pragma: no cover

    @staticmethod
    def _error_text(resp: httpx.Response) -> str:
        try:
            message = str(resp.json().get("error", {}).get("message", ""))
        except (ValueError, AttributeError):
            message = ""
        if resp.status_code == 403:
            hint = "Gmail refused the request (missing permission/scope or API not enabled)."
        elif resp.status_code == 404:
            hint = "Gmail could not find that item."
        elif resp.status_code == 429:
            hint = "Gmail rate limit reached; try again shortly."
        elif resp.status_code >= 500:
            hint = "Gmail is having problems; try again shortly."
        else:
            hint = f"Gmail request failed (HTTP {resp.status_code})."
        return redact(f"{hint} {message}".strip())

    def health(self) -> IntegrationHealth:
        base = {"service": SERVICE, "display_name": "Gmail", "category": "team_backbone", "mode": "real"}
        if self.tokens is None:
            return IntegrationHealth(
                **base,
                healthy=False,
                status="missing_key",
                detail="Gmail is not connected yet.",
                requires_env_vars=["GOOGLE_TOKEN_FILE", "GOOGLE_CLIENT_SECRETS_FILE"],
            )
        try:
            profile = self._request("GET", "profile")
        except IntegrationError as exc:
            return IntegrationHealth(**base, healthy=False, status="error", detail=str(exc))
        return IntegrationHealth(
            **base, healthy=True, status="healthy", detail=f"Connected as {profile.get('emailAddress', 'unknown')}."
        )

    def list_messages(self, query: str = "", label: str | list[str] | None = None, max_results: int = 20) -> list[dict[str, str]]:
        labels = [label] if isinstance(label, str) else list(label or [])
        out: list[dict[str, str]] = []
        page_token = ""
        while len(out) < max_results:
            params: list[tuple[str, str]] = [("maxResults", str(min(MAX_PAGE_SIZE, max_results - len(out))))]
            if query:
                params.append(("q", query))
            params.extend(("labelIds", lab) for lab in labels)
            if page_token:
                params.append(("pageToken", page_token))
            data = self._request("GET", "messages", params=params)
            for ref in data.get("messages") or []:
                out.append({"id": str(ref.get("id", "")), "threadId": str(ref.get("threadId", ""))})
            page_token = str(data.get("nextPageToken") or "")
            if not page_token:
                break
        return out[:max_results]

    def get_message(self, message_id: str) -> GmailMessage:
        data = self._request("GET", f"messages/{message_id}", params={"format": "raw"})
        raw = data.get("raw")
        if raw:
            return parse_rfc822(
                b64url_decode(str(raw)),
                message_id=str(data.get("id", message_id)),
                thread_id=str(data.get("threadId", "")),
                labels=[str(x) for x in data.get("labelIds") or []],
                snippet=str(data.get("snippet", "")),
            )
        return parse_full_payload(data)

    def list_labels(self) -> list[dict[str, str]]:
        data = self._request("GET", "labels")
        return [{"id": str(x.get("id", "")), "name": str(x.get("name", ""))} for x in data.get("labels") or []]

    def find_label_id(self, name: str) -> str:
        for label in self.list_labels():
            if label["name"].lower() == name.lower():
                return label["id"]
        return ""

    def create_label(self, name: str) -> str:
        data = self._request(
            "POST",
            "labels",
            json_body={"name": name, "labelListVisibility": "labelShow", "messageListVisibility": "show"},
        )
        return str(data.get("id", ""))

    def modify_labels(self, message_id: str, add: list[str] | None = None, remove: list[str] | None = None) -> list[str]:
        data = self._request(
            "POST",
            f"messages/{message_id}/modify",
            json_body={"addLabelIds": list(add or []), "removeLabelIds": list(remove or [])},
        )
        return [str(x) for x in data.get("labelIds") or []]

    def _create_draft_mime(self, mime: EmailMessage, thread_id: str = "") -> dict[str, Any]:
        message: dict[str, Any] = {"raw": b64url_encode(mime.as_bytes())}
        if thread_id:
            message["threadId"] = thread_id
        return self._request("POST", "drafts", json_body={"message": message})

    def _send_mime(self, mime: EmailMessage, thread_id: str = "") -> dict[str, Any]:
        body: dict[str, Any] = {"raw": b64url_encode(mime.as_bytes())}
        if thread_id:
            body["threadId"] = thread_id
        return self._request("POST", "messages/send", json_body=body)


# ---------------------------------------------------------------------------
# Practice stand-in
# ---------------------------------------------------------------------------


def _parse_query(query: str) -> list[tuple[str, str]]:
    try:
        tokens = shlex.split(query)
    except ValueError:
        tokens = query.split()
    out: list[tuple[str, str]] = []
    for token in tokens:
        if ":" in token and not token.startswith("http"):
            key, _, value = token.partition(":")
            out.append((key.lower(), value.lower()))
        else:
            out.append(("text", token.lower()))
    return out


class PracticeGmailClient(MailboxClient):
    """Reads sample ``.eml`` / ``.json`` messages from a folder. Never touches the network.

    JSON files may be Gmail API messages (``format=raw`` with ``raw`` or
    ``format=full`` with ``payload``) or a simple dict with the
    :class:`GmailMessage` keys (``from``, ``subject``, ``text_body``, ...).
    ``.eml`` files get the labels ``INBOX`` and ``UNREAD``.

    Supported query terms: ``from:``, ``to:``, ``subject:``, ``label:``,
    ``is:unread``, ``is:read`` and free words. Other operators are ignored.
    """

    mode = "practice"

    def __init__(self, folder: str | Path) -> None:
        self.folder = Path(folder)
        self._messages: dict[str, GmailMessage] = {}
        self.drafts: list[dict[str, Any]] = []
        self.sent: list[dict[str, Any]] = []
        self._load()

    def _load(self) -> None:
        if not self.folder.is_dir():
            return
        for path in sorted(self.folder.iterdir()):
            suffix = path.suffix.lower()
            if suffix == ".eml":
                msg = parse_rfc822(path.read_bytes(), message_id=path.stem, thread_id=path.stem, labels=["INBOX", "UNREAD"])
            elif suffix == ".json":
                msg = self._from_json(path)
            else:
                continue
            self._messages[msg.id] = msg

    @staticmethod
    def _from_json(path: Path) -> GmailMessage:
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("raw"):
            return parse_rfc822(
                b64url_decode(str(data["raw"])),
                message_id=str(data.get("id") or path.stem),
                thread_id=str(data.get("threadId") or path.stem),
                labels=[str(x) for x in data.get("labelIds") or ["INBOX", "UNREAD"]],
                snippet=str(data.get("snippet", "")),
            )
        if data.get("payload"):
            parsed = parse_full_payload(data)
            return parsed.model_copy(update={"id": parsed.id or path.stem})
        simple = dict(data)
        simple.setdefault("id", path.stem)
        simple.setdefault("thread_id", simple["id"])
        simple.setdefault("labels", ["INBOX", "UNREAD"])
        return GmailMessage.model_validate(simple)

    def health(self) -> IntegrationHealth:
        return IntegrationHealth(
            service=SERVICE,
            display_name="Gmail (practice)",
            category="team_backbone",
            mode="practice",
            healthy=True,
            status="practice",
            detail=f"Practice mailbox with {len(self._messages)} sample emails from {self.folder}.",
        )

    def _matches(self, msg: GmailMessage, terms: list[tuple[str, str]], labels: list[str]) -> bool:
        msg_labels = {lab.lower() for lab in msg.labels}
        if any(lab.lower() not in msg_labels for lab in labels):
            return False
        haystack = " ".join([msg.from_, msg.to, msg.subject, msg.text_body, msg.html_body]).lower()
        for key, value in terms:
            if key == "from" and value not in msg.from_.lower():
                return False
            if key == "to" and value not in msg.to.lower():
                return False
            if key == "subject" and value not in msg.subject.lower():
                return False
            if key == "label" and value not in msg_labels:
                return False
            if key == "is" and value == "unread" and "unread" not in msg_labels:
                return False
            if key == "is" and value == "read" and "unread" in msg_labels:
                return False
            if key == "text" and value not in haystack:
                return False
        return True

    def list_messages(self, query: str = "", label: str | list[str] | None = None, max_results: int = 20) -> list[dict[str, str]]:
        labels = [label] if isinstance(label, str) else list(label or [])
        terms = _parse_query(query)
        ordered = sorted(self._messages.values(), key=lambda m: m.date, reverse=True)
        hits = [m for m in ordered if self._matches(m, terms, labels)]
        return [{"id": m.id, "threadId": m.thread_id} for m in hits[:max_results]]

    def get_message(self, message_id: str) -> GmailMessage:
        if message_id not in self._messages:
            raise IntegrationError(f"Practice email {message_id} not found.", status_code=404)
        return self._messages[message_id].model_copy(deep=True)

    def modify_labels(self, message_id: str, add: list[str] | None = None, remove: list[str] | None = None) -> list[str]:
        if message_id not in self._messages:
            raise IntegrationError(f"Practice email {message_id} not found.", status_code=404)
        msg = self._messages[message_id]
        labels = [lab for lab in msg.labels if lab not in set(remove or [])]
        for lab in add or []:
            if lab not in labels:
                labels.append(lab)
        msg.labels = labels
        return list(labels)

    def _create_draft_mime(self, mime: EmailMessage, thread_id: str = "") -> dict[str, Any]:
        draft = {
            "id": f"practice-draft-{len(self.drafts) + 1}",
            "message": {"threadId": thread_id, "raw": b64url_encode(mime.as_bytes())},
            "to": str(mime["To"]),
            "subject": str(mime["Subject"]),
        }
        self.drafts.append(copy.deepcopy(draft))
        return draft

    def _send_mime(self, mime: EmailMessage, thread_id: str = "") -> dict[str, Any]:
        record = {
            "id": f"practice-sent-{len(self.sent) + 1}",
            "threadId": thread_id,
            "to": str(mime["To"]),
            "subject": str(mime["Subject"]),
        }
        self.sent.append(record)
        return record
