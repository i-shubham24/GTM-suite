"""Standalone app integrations (Google, Telegram) for the GTM suite.

Nothing in this package is wired into routes, the connector registry or the DB
yet. Each module exposes a small, typed client plus a *practice* stand-in with
the same interface so workflows can be built and tested offline.

Modules:
    google_auth      OAuth2 user credentials + token refresh (pure httpx).
    gmail_client     Gmail REST client (read, label, draft; guarded send).
    calendar_client  Google Calendar REST client (read-only).
    telegram_bot     Signed Approve / Fix / Skip / Stop-all buttons + sender.
    types            Result models that mirror core.connectors.base.

Safety defaults: nothing is ever sent unless a caller passes an explicit
``allow_send=True`` *and* a kill-switch check that says sending is allowed.

Imports are intentionally lazy (import the submodule you need) so that a
missing optional dependency in one integration never breaks another.
"""

from __future__ import annotations

__all__ = [
    "calendar_client",
    "gmail_client",
    "google_auth",
    "telegram_bot",
    "types",
]
