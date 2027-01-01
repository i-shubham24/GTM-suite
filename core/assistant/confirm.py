"""Confirmation tokens for assistant actions that send, approve, post or flip a kill switch.

A token is single use, expires after 10 minutes, and is bound to one client and one user.
Nothing runs until the same user, on the same client, confirms with the token.
"""

from __future__ import annotations

import hashlib
import secrets
import threading
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING, Any, Callable

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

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
    """In-memory store (used by tests). A restart drops the tokens (safe: nothing runs)."""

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
        db: "Session | None" = None,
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

    def consume(self, token: str, *, client_id: str, user: str, db: "Session | None" = None) -> PendingAction:
        """Return the action and burn the token. Mismatched client or user does not burn it."""
        with self._lock:
            action = self._check(token, client_id, user, self.now())
            self._items.pop(token, None)
            return action

    def cancel(self, token: str, *, client_id: str, user: str, db: "Session | None" = None) -> PendingAction:
        return self.consume(token, client_id=client_id, user=user)

    def peek(self, token: str, db: "Session | None" = None) -> PendingAction | None:
        return self._items.get(token)

    def clear(self) -> None:
        with self._lock:
            self._items.clear()



def _hash(token: str) -> str:
    return hashlib.sha256((token or "").encode("utf-8")).hexdigest()


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


class DbPendingActionStore:
    """Database-backed store with the same rules as PendingActionStore.

    Survives API restarts and works with more than one API worker. Every method needs the
    request's DB session (`db=`); the store commits its own small writes.
    """

    def __init__(self, clock: Callable[[], datetime] = _utcnow, ttl: timedelta = TOKEN_TTL) -> None:
        self._clock = clock
        self._ttl = ttl

    def now(self) -> datetime:
        return self._clock()

    @staticmethod
    def _need(db: "Session | None") -> "Session":
        if db is None:
            raise RuntimeError("DbPendingActionStore needs the DB session (db=...).")
        return db

    @staticmethod
    def _to_action(token: str, row: Any) -> PendingAction:
        return PendingAction(
            token=token, tool=row.tool, args=dict(row.args_json or {}), client_id=row.client_id, user=row.user,
            summary=row.summary, effect=row.effect, created_at=_aware(row.created_at), expires_at=_aware(row.expires_at),
            warnings=list(row.warnings_json or []),
        )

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
        db: "Session | None" = None,
    ) -> PendingAction:
        from sqlalchemy import delete

        from core.db.models import AssistantPendingAction

        s = self._need(db)
        now = self.now()
        s.execute(delete(AssistantPendingAction).where(AssistantPendingAction.expires_at <= now))
        token = secrets.token_urlsafe(24)
        row = AssistantPendingAction(
            token_hash=_hash(token), tool=tool, args_json=dict(args), client_id=client_id, user=user,
            summary=summary, effect=effect, warnings_json=list(warnings or []), created_at=now, expires_at=now + self._ttl,
        )
        s.add(row)
        s.commit()
        return self._to_action(token, row)

    def _row(self, s: "Session", token: str):
        from sqlalchemy import select

        from core.db.models import AssistantPendingAction

        return s.scalars(select(AssistantPendingAction).where(AssistantPendingAction.token_hash == _hash(token))).first()

    def consume(self, token: str, *, client_id: str, user: str, db: "Session | None" = None) -> PendingAction:
        """Return the action and burn the token (exactly once, even with two workers racing)."""
        from sqlalchemy import delete

        from core.db.models import AssistantPendingAction

        s = self._need(db)
        row = self._row(s, token)
        if row is None:
            raise PendingActionError("unknown", "This confirmation is not valid any more (already used, cancelled or unknown).")
        if _aware(row.expires_at) <= self.now():
            s.delete(row)
            s.commit()
            raise PendingActionError("expired", "This confirmation expired (10 minute limit). Ask again to get a fresh one.")
        if row.client_id != client_id:
            raise PendingActionError("wrong_client", "This confirmation belongs to a different client.")
        if row.user != user:
            raise PendingActionError("wrong_user", "This confirmation belongs to a different person.")
        action = self._to_action(token, row)
        burned = s.execute(delete(AssistantPendingAction).where(AssistantPendingAction.id == row.id)).rowcount
        s.commit()
        if burned != 1:  # someone else used it a moment ago
            raise PendingActionError("unknown", "This confirmation is not valid any more (already used, cancelled or unknown).")
        return action

    def cancel(self, token: str, *, client_id: str, user: str, db: "Session | None" = None) -> PendingAction:
        return self.consume(token, client_id=client_id, user=user, db=db)

    def peek(self, token: str, db: "Session | None" = None) -> PendingAction | None:
        row = self._row(self._need(db), token)
        return self._to_action(token, row) if row is not None else None

    def clear(self, db: "Session | None" = None) -> None:
        from sqlalchemy import delete

        from core.db.models import AssistantPendingAction

        s = self._need(db)
        s.execute(delete(AssistantPendingAction))
        s.commit()


# Default store: in the database, so Confirm keeps working across restarts and API workers.
pending_store = DbPendingActionStore()
