"""Result models shared by the integrations.

These mirror ``core.connectors.base.ConnectorHealth`` and
``ConnectorSendResult`` field-for-field, so wiring code can convert with
``ConnectorSendResult(**result.model_dump())``. They are redefined here (not
imported) so this package stays importable even while the connectors package
is being changed, and so importing it never pulls in the DB layer.
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field

IntegrationMode = Literal["real", "practice"]

DEFAULT_TIMEOUT_SECONDS = 10.0


class IntegrationHealth(BaseModel):
    service: str
    display_name: str
    category: str = "integration"
    mode: IntegrationMode = "practice"
    healthy: bool = True
    status: str = "practice"  # healthy | practice | missing_key | error
    detail: str = ""
    requires_env_vars: list[str] = Field(default_factory=list)


class IntegrationSendResult(BaseModel):
    service: str
    send_mode: Literal["api", "manual", "practice", "not_sent"] = "not_sent"
    confirmed: bool = False
    external_id: str = ""
    live_url: str = ""
    detail: str = ""
    error: str = ""
    draft_id: str = ""


class IntegrationError(RuntimeError):
    """Raised when a remote API call fails. Messages never contain secrets."""

    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


_SECRET_PATTERNS = [
    # Telegram bot tokens embedded in URLs: /bot123456:AA.../
    re.compile(r"bot\d+:[A-Za-z0-9_-]+"),
    # OAuth tokens / secrets passed as query or form values.
    re.compile(r"(?i)(access_token|refresh_token|client_secret|code)=([^&\s]+)"),
    # Bearer headers.
    re.compile(r"(?i)bearer\s+[A-Za-z0-9._-]+"),
]


def redact(text: str) -> str:
    """Remove anything that looks like a token or secret from ``text``."""
    out = text
    out = _SECRET_PATTERNS[0].sub("bot<redacted>", out)
    out = _SECRET_PATTERNS[1].sub(lambda m: f"{m.group(1)}=<redacted>", out)
    out = _SECRET_PATTERNS[2].sub("Bearer <redacted>", out)
    return out
