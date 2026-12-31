"""Confirmation tokens for assistant actions that send, approve, post or flip a kill switch.

A token is single use, expires after 10 minutes, and is bound to one client and one user.
Nothing runs until the same user, on the same client, confirms with the token.
"""

from __future__ import annotations

import secrets
import threading
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

TOKEN_TTL = timedelta(minutes=10)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class PendingActionError(ValueError):
    """Raised when a token cannot be used. `code` is one of: unknown, expired, wrong_client, wrong_user."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass
class PendingAction:
    token: str
    tool: str
    args: dict[str, Any]
    client_id: str
    user: str
    summary: str
    effect: str
    created_at: datetime
    expires_at: datetime
    warnings: list[str] = field(default_factory=list)

    def public(self) -> dict[str, Any]:
        return {
            "token": self.token,
            "tool": self.tool,
            "summary": self.summary,
            "effect": self.effect,
            "client_id": self.client_id,
            "expires_at": self.expires_at.isoformat(),
            "warnings": list(self.warnings),
        }


class PendingActionStore:
    """In-process store. One API process holds the tokens; a restart drops them (safe: nothing runs)."""

    def __init__(self, clock: Callable[[], datetime] = _utcnow, ttl: timedelta = TOKEN_TTL) -> None:
        self._clock = clock
        self._ttl = ttl
        self._items: dict[str, PendingAction] = {}
        self._lock = threading.Lock()

    def now(self) -> datetime:
        return self._clock()

    def _sweep(self, now: datetime) -> None:
        for tok in [t for t, p in self._items.items() if p.expires_at <= now]:
            self._items.pop(tok, None)

    def create(
        self,
        *,
        tool: str,
        args: dict[str, Any],
        client_id: str,
        user: str,
        summary: str,
        effect: str,
        warnings: list[str] | None = None,
    ) -> PendingAction:
        now = self.now()
        action = PendingAction(
            token=secrets.token_urlsafe(24),
            tool=tool,
            args=dict(args),
            client_id=client_id,
            user=user,
            summary=summary,
            effect=effect,
            created_at=now,
            expires_at=now + self._ttl,
            warnings=list(warnings or []),
        )
        with self._lock:
            self._sweep(now)
            self._items[action.token] = action
        return action

    def _check(self, token: str, client_id: str, user: str, now: datetime) -> PendingAction:
        action = self._items.get(token or "")
        if action is None:
            raise PendingActionError("unknown", "This confirmation is not valid any more (already used, cancelled or unknown).")
        if action.expires_at <= now:
            self._items.pop(token, None)
            raise PendingActionError("expired", "This confirmation expired (10 minute limit). Ask again to get a fresh one.")
        if action.client_id != client_id:
            raise PendingActionError("wrong_client", "This confirmation belongs to a different client.")
        if action.user != user:
            raise PendingActionError("wrong_user", "This confirmation belongs to a different person.")
        return action

    def consume(self, token: str, *, client_id: str, user: str) -> PendingAction:
        """Return the action and burn the token. Mismatched client or user does not burn it."""
        with self._lock:
            action = self._check(token, client_id, user, self.now())
            self._items.pop(token, None)
            return action

    def cancel(self, token: str, *, client_id: str, user: str) -> PendingAction:
        return self.consume(token, client_id=client_id, user=user)

    def peek(self, token: str) -> PendingAction | None:
        return self._items.get(token)

    def clear(self) -> None:
        with self._lock:
            self._items.clear()


pending_store = PendingActionStore()
