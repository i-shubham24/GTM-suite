"""Direct SMTP / Google Workspace mailbox dispatch connector (invoked only via inbox_service)."""

from __future__ import annotations

import smtplib
from email.message import EmailMessage

from core.config import get_settings


def smtp_mailbox_configured() -> bool:
    s = get_settings()
    return bool(s.smtp_host and s.smtp_user and s.smtp_password)


def send_via_smtp_mailbox(*, to_email: str, subject: str, body: str) -> tuple[bool, str, str]:
    """Send 1 approved email via configured SMTP / Google Workspace mailbox. Returns (ok, msg_id, error)."""
    s = get_settings()
    if not smtp_mailbox_configured():
        return False, "", "SMTP mailbox is not configured."
    sender = (s.smtp_from_email or s.smtp_user).strip()
    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = to_email.strip()
    msg["Subject"] = subject.strip() or "Quick question"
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
        return True, f"smtp:{to_email.strip()}", ""
    except Exception as exc:  # noqa: BLE001
        return False, "", f"SMTP send failed: {str(exc)[:160]}"
