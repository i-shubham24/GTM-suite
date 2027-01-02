"""Direct SMTP / Google Workspace mailbox connector.

Sending is invoked only via inbox_service (after approval and every safety check). Reading
(IMAP) is read-only: it fetches recent inbox messages with BODY.PEEK so nothing is marked read,
and returns plain data for the outbound Reply Sorter to match against emails we sent. All raw
mail transport (smtplib / imaplib) stays in this module.
"""

from __future__ import annotations

import email
import imaplib
import re
import smtplib
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from email import policy
from email.message import EmailMessage, Message
from email.utils import getaddresses, make_msgid, parseaddr

from core.config import get_settings


def smtp_mailbox_configured() -> bool:
    s = get_settings()
    return bool(s.smtp_host and s.smtp_user and s.smtp_password)


def smtp_sending_enabled(client_id: str = "") -> bool:
    """Real SMTP sends need credentials, SMTP_SEND_ENABLED=true, and the mailbox to belong to this brand.

    The mailbox is one brand's (SMTP_CLIENT_ID): Humble Solutions mail must never go out from the
    AssignXperts address, or the reverse.
    """
    s = get_settings()
    owner = (s.smtp_client_id or "").strip()
    return smtp_mailbox_configured() and bool(s.smtp_send_enabled) and bool(owner) and owner == (client_id or "").strip()


def send_via_smtp_mailbox(*, to_email: str, subject: str, body: str, in_reply_to: str = "") -> tuple[bool, str, str]:
    """Send 1 approved email via configured SMTP / Google Workspace mailbox. Returns (ok, msg_id, error)."""
    s = get_settings()
    if not smtp_mailbox_configured():
        return False, "", "SMTP mailbox is not configured."
    sender = (s.smtp_from_email or s.smtp_user).strip()
    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = to_email.strip()
    msg["Subject"] = subject.strip() or "Quick question"
    # A real Message-ID lets the IMAP poller match replies through In-Reply-To / References.
    domain = sender.rsplit("@", 1)[-1] if "@" in sender else None
    message_id = make_msgid(domain=domain)
    msg["Message-ID"] = message_id
    if in_reply_to:
        msg["In-Reply-To"] = in_reply_to
        msg["References"] = in_reply_to
    # One-click opt-out: an "unsubscribe" reply is caught by the Reply Sorter and suppressed.
    msg["List-Unsubscribe"] = f"<mailto:{sender}?subject=unsubscribe>"
    msg.set_content(body)

    try:
        if int(s.smtp_port) == 465:
            with smtplib.SMTP_SSL(s.smtp_host, int(s.smtp_port), timeout=15) as server:
                server.login(s.smtp_user, s.smtp_password)
                server.send_message(msg)
        else:
            with smtplib.SMTP(s.smtp_host, int(s.smtp_port), timeout=15) as server:
                server.ehlo()
                server.starttls()
                server.ehlo()
                server.login(s.smtp_user, s.smtp_password)
                server.send_message(msg)
        return True, message_id, ""
    except Exception as exc:  # noqa: BLE001
        return False, "", f"SMTP send failed: {str(exc)[:160]}"


# ---------------------------------------------------------------------------
# Inbound (IMAP) - read-only reply polling
# ---------------------------------------------------------------------------

MAX_BODY_CHARS = 4000
BOUNCE_SENDERS = ("mailer-daemon@", "postmaster@")
_QUOTE_START = re.compile(r"^(On .{4,200} wrote:|-{2,}\s*Original Message\s*-{2,}|From: .+)$", re.IGNORECASE)
_DSN_RECIPIENT = re.compile(r"(?:Final|Original)-Recipient:\s*rfc822;\s*<?([^\s<>;]+@[^\s<>;]+)>?", re.IGNORECASE)


@dataclass
class InboundEmail:
    """One received message, reduced to what the Reply Sorter needs (no attachments)."""

    message_id: str
    sender_email: str
    subject: str
    text: str
    received_at: datetime | None
    in_reply_to: str = ""
    references: list[str] = field(default_factory=list)
    is_bounce: bool = False
    bounced_recipient: str = ""


def imap_host() -> str:
    s = get_settings()
    if s.imap_host:
        return s.imap_host.strip()
    smtp = (s.smtp_host or "").strip().lower()
    if smtp == "smtp.gmail.com":
        return "imap.gmail.com"
    if smtp.startswith("smtp."):
        return "imap." + smtp[len("smtp."):]
    return ""


def imap_configured() -> bool:
    s = get_settings()
    return bool(imap_host() and s.smtp_user and s.smtp_password)


def normalize_message_id(value: str) -> str:
    v = (value or "").strip()
    if not v:
        return ""
    return v if v.startswith("<") else f"<{v.strip('<>')}>"


def _plain_text(msg: Message) -> str:
    """Prefer text/plain; fall back to text/html stripped of tags. Skips attachments."""
    html = ""
    for part in msg.walk() if msg.is_multipart() else [msg]:
        if part.get_content_maintype() == "multipart" or part.get_filename():
            continue
        ctype = part.get_content_type()
        try:
            payload = part.get_content()
        except Exception:  # noqa: BLE001 - undecodable part
            continue
        if not isinstance(payload, str):
            continue
        if ctype == "text/plain":
            return payload
        if ctype == "text/html" and not html:
            html = payload
    if html:
        html = re.sub(r"(?is)<(script|style).*?</\1>", " ", html)
        html = re.sub(r"(?i)<br\s*/?>|</p>", "\n", html)
        return re.sub(r"<[^>]+>", " ", html)
    return ""


def strip_quoted(text: str) -> str:
    """Keep only the new part of a reply: drop '>' quoted lines and everything after 'On ... wrote:'."""
    kept: list[str] = []
    for line in (text or "").replace("\r\n", "\n").split("\n"):
        if _QUOTE_START.match(line.strip()):
            break
        if line.lstrip().startswith(">"):
            continue
        kept.append(line.rstrip())
    out = "\n".join(kept).strip()
    return re.sub(r"\n{3,}", "\n\n", out)[:MAX_BODY_CHARS]


def parse_inbound(raw: bytes) -> InboundEmail | None:
    msg = email.message_from_bytes(raw, policy=policy.default)
    message_id = normalize_message_id(str(msg.get("Message-ID") or ""))
    sender = parseaddr(str(msg.get("From") or ""))[1].strip().lower()
    if not message_id or not sender:
        return None
    subject = str(msg.get("Subject") or "").strip()
    refs = [normalize_message_id(r) for r in re.findall(r"<[^>]+>", str(msg.get("References") or ""))]
    try:
        received = email.utils.parsedate_to_datetime(str(msg.get("Date"))) if msg.get("Date") else None
    except (TypeError, ValueError):
        received = None
    body = _plain_text(msg)
    is_bounce = sender.startswith(BOUNCE_SENDERS) or msg.get_content_type() == "multipart/report"
    bounced = ""
    if is_bounce:
        failed = str(msg.get("X-Failed-Recipients") or "").strip()
        if failed:
            bounced = getaddresses([failed])[0][1].lower()
        else:
            m = _DSN_RECIPIENT.search(msg.as_string())
            bounced = m.group(1).lower() if m else ""
    return InboundEmail(
        message_id=message_id,
        sender_email=sender,
        subject=subject[:300],
        text=body[:MAX_BODY_CHARS] if is_bounce else strip_quoted(body),
        received_at=received,
        in_reply_to=normalize_message_id(str(msg.get("In-Reply-To") or "")),
        references=refs,
        is_bounce=is_bounce,
        bounced_recipient=bounced,
    )


def fetch_recent_inbound(*, since_days: int = 3, limit: int = 200, timeout: float = 20.0) -> tuple[list[InboundEmail], str]:
    """Read the newest inbox messages from the last `since_days` days. Returns (messages, error).

    Read-only: uses BODY.PEEK so messages stay unread in Gmail. Never raises on mail errors.
    """
    s = get_settings()
    if not imap_configured():
        return [], "IMAP mailbox is not configured (needs SMTP_USER, SMTP_PASSWORD and an IMAP host)."
    since = (datetime.now(UTC) - timedelta(days=max(1, since_days))).strftime("%d-%b-%Y")
    out: list[InboundEmail] = []
    try:
        with imaplib.IMAP4_SSL(imap_host(), int(s.imap_port or 993), timeout=timeout) as box:
            box.login(s.smtp_user, s.smtp_password)
            box.select(s.imap_folder or "INBOX", readonly=True)
            status, data = box.uid("search", None, f"(SINCE {since})")
            if status != "OK":
                return [], f"IMAP search failed: {status}"
            uids = (data[0] or b"").split()[-max(1, limit):]
            for uid in reversed(uids):
                status, parts = box.uid("fetch", uid, "(BODY.PEEK[])")
                if status != "OK" or not parts or not isinstance(parts[0], tuple):
                    continue
                parsed = parse_inbound(parts[0][1])
                if parsed is not None:
                    out.append(parsed)
        return out, ""
    except (imaplib.IMAP4.error, OSError) as exc:
        return out, f"IMAP read failed: {str(exc)[:160]}"
