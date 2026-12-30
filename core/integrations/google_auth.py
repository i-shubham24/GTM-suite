"""Google OAuth2 user credentials for Gmail / Calendar, using plain httpx.

No Google SDK is needed. Credentials come from (first match wins):

1. An explicit ``token_file`` path, or env ``GOOGLE_TOKEN_FILE``. The file uses
   the same "authorized_user" JSON that google-auth writes::

       {"client_id": "...", "client_secret": "...", "refresh_token": "...",
        "token": "<access token, optional>", "expiry": "2026-12-29T10:00:00Z",
        "token_uri": "https://oauth2.googleapis.com/token", "scopes": [...]}

   If ``client_id`` / ``client_secret`` are missing from the token file they
   are read from the OAuth client file (``GOOGLE_CLIENT_SECRETS_FILE``), which
   is the JSON downloaded from Google Cloud Console (``{"installed": {...}}``
   or ``{"web": {...}}``).
2. Env vars ``GOOGLE_CLIENT_ID`` + ``GOOGLE_CLIENT_SECRET`` +
   ``GOOGLE_REFRESH_TOKEN`` (handy for servers / CI secrets).

One-time consent flow (per teammate mailbox, run on a laptop)::

    python -m core.integrations.google_auth consent \
        --client-secrets path/to/client_secret.json \
        --token-out path/to/token_<name>.json \
        --scopes gmail.readonly,gmail.modify,gmail.compose,calendar.readonly

It prints a Google consent URL. Open it, approve, and the browser is sent to
``http://127.0.0.1:8765/?code=...`` (the page itself will fail to load, which
is fine). Paste that full address back into the terminal; the refresh token is
saved to ``--token-out``. Use a *Desktop app* OAuth client. Keep token files
out of git. Ask for ``gmail.send`` only when the team decides to let the tool
send (drafts need only ``gmail.compose``).
"""

from __future__ import annotations

import json
import os
import time
from collections.abc import Callable, Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlencode, urlparse

import httpx
from pydantic import BaseModel, Field

from core.integrations.types import DEFAULT_TIMEOUT_SECONDS, IntegrationError, redact

TOKEN_URI = "https://oauth2.googleapis.com/token"
AUTH_URI = "https://accounts.google.com/o/oauth2/v2/auth"
DEFAULT_REDIRECT_URI = "http://127.0.0.1:8765/"

SCOPE_PREFIX = "https://www.googleapis.com/auth/"
GMAIL_READONLY = SCOPE_PREFIX + "gmail.readonly"
GMAIL_MODIFY = SCOPE_PREFIX + "gmail.modify"
GMAIL_COMPOSE = SCOPE_PREFIX + "gmail.compose"
GMAIL_SEND = SCOPE_PREFIX + "gmail.send"
GMAIL_LABELS = SCOPE_PREFIX + "gmail.labels"
CALENDAR_READONLY = SCOPE_PREFIX + "calendar.readonly"

ENV_TOKEN_FILE = "GOOGLE_TOKEN_FILE"
ENV_CLIENT_SECRETS_FILE = "GOOGLE_CLIENT_SECRETS_FILE"
ENV_CLIENT_ID = "GOOGLE_CLIENT_ID"
ENV_CLIENT_SECRET = "GOOGLE_CLIENT_SECRET"
ENV_REFRESH_TOKEN = "GOOGLE_REFRESH_TOKEN"

REQUIRED_ENV_VARS = [ENV_TOKEN_FILE, ENV_CLIENT_SECRETS_FILE]

# Refresh a little early so a token never expires mid-request.
EXPIRY_SKEW_SECONDS = 60


class GoogleAuthError(IntegrationError):
    """Credentials are missing, invalid, or the token refresh failed."""


class GoogleCredentials(BaseModel):
    client_id: str
    client_secret: str
    refresh_token: str
    access_token: str = ""
    expiry: float = 0.0  # unix seconds; 0 = unknown/expired
    token_uri: str = TOKEN_URI
    scopes: list[str] = Field(default_factory=list)

    def is_expired(self, now: float | None = None) -> bool:
        current = time.time() if now is None else now
        return not self.access_token or self.expiry <= current + EXPIRY_SKEW_SECONDS

    def to_token_json(self) -> dict[str, Any]:
        """Serialise in google-auth's authorized_user format."""
        data: dict[str, Any] = {
            "type": "authorized_user",
            "client_id": self.client_id,
            "client_secret": self.client_secret,
            "refresh_token": self.refresh_token,
            "token_uri": self.token_uri,
            "scopes": list(self.scopes),
        }
        if self.access_token:
            data["token"] = self.access_token
        if self.expiry:
            data["expiry"] = datetime.fromtimestamp(self.expiry, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        return data


def _parse_expiry(value: Any) -> float:
    if value in (None, ""):
        return 0.0
    if isinstance(value, int | float):
        return float(value)
    text = str(value).strip().replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return 0.0
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.timestamp()


def _read_json(path: Path, what: str) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise GoogleAuthError(f"{what} not found at {path}.") from exc
    except json.JSONDecodeError as exc:
        raise GoogleAuthError(f"{what} at {path} is not valid JSON.") from exc
    if not isinstance(data, dict):
        raise GoogleAuthError(f"{what} at {path} should contain a JSON object.")
    return data


def read_client_secrets(path: str | Path) -> tuple[str, str]:
    """Return (client_id, client_secret) from a Cloud Console client JSON."""
    data = _read_json(Path(path), "Google OAuth client file")
    section = data.get("installed") or data.get("web") or data
    client_id = str(section.get("client_id") or "")
    client_secret = str(section.get("client_secret") or "")
    if not client_id or not client_secret:
        raise GoogleAuthError("Google OAuth client file has no client_id/client_secret.")
    return client_id, client_secret


def load_credentials(
    token_file: str | Path | None = None,
    client_secrets_file: str | Path | None = None,
    env: Mapping[str, str] | None = None,
) -> GoogleCredentials | None:
    """Load saved user credentials. Returns ``None`` when nothing is configured.

    Raises :class:`GoogleAuthError` when something *is* configured but broken
    (missing file, bad JSON, no refresh token) so the problem is visible.
    """
    environ = os.environ if env is None else env
    token_path = token_file or environ.get(ENV_TOKEN_FILE) or ""
    secrets_path = client_secrets_file or environ.get(ENV_CLIENT_SECRETS_FILE) or ""

    if token_path:
        data = _read_json(Path(token_path), "Google token file")
        client_id = str(data.get("client_id") or "")
        client_secret = str(data.get("client_secret") or "")
        if (not client_id or not client_secret) and secrets_path:
            client_id, client_secret = read_client_secrets(secrets_path)
        refresh_token = str(data.get("refresh_token") or "")
        if not refresh_token:
            raise GoogleAuthError("Google token file has no refresh_token. Run the one-time consent flow again.")
        if not client_id or not client_secret:
            raise GoogleAuthError(
                "Google token file has no client_id/client_secret; set GOOGLE_CLIENT_SECRETS_FILE as well."
            )
        scopes = data.get("scopes") or data.get("scope") or []
        if isinstance(scopes, str):
            scopes = scopes.split()
        return GoogleCredentials(
            client_id=client_id,
            client_secret=client_secret,
            refresh_token=refresh_token,
            access_token=str(data.get("token") or data.get("access_token") or ""),
            expiry=_parse_expiry(data.get("expiry")),
            token_uri=str(data.get("token_uri") or TOKEN_URI),
            scopes=[str(s) for s in scopes],
        )

    client_id = environ.get(ENV_CLIENT_ID, "")
    client_secret = environ.get(ENV_CLIENT_SECRET, "")
    refresh_token = environ.get(ENV_REFRESH_TOKEN, "")
    if refresh_token and (not client_id or not client_secret) and secrets_path:
        client_id, client_secret = read_client_secrets(secrets_path)
    if client_id and client_secret and refresh_token:
        return GoogleCredentials(client_id=client_id, client_secret=client_secret, refresh_token=refresh_token)
    return None


def save_credentials(creds: GoogleCredentials, path: str | Path) -> None:
    """Write credentials to ``path`` (owner-only permissions where supported)."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(creds.to_token_json(), indent=2), encoding="utf-8")
    try:
        os.chmod(target, 0o600)
    except OSError:  # pragma: no cover - Windows ignores POSIX modes
        pass


def _post_token_endpoint(http: httpx.Client, token_uri: str, form: dict[str, str]) -> dict[str, Any]:
    try:
        resp = http.post(token_uri, data=form, timeout=DEFAULT_TIMEOUT_SECONDS)
    except httpx.HTTPError as exc:
        raise GoogleAuthError(f"Could not reach Google's token service: {redact(str(exc))}") from exc
    try:
        payload = resp.json()
    except ValueError:
        payload = {}
    if resp.status_code != 200:
        reason = str(payload.get("error_description") or payload.get("error") or f"HTTP {resp.status_code}")
        hint = " The saved Google sign-in was revoked or expired; run the consent flow again." if payload.get(
            "error"
        ) == "invalid_grant" else ""
        raise GoogleAuthError(f"Google token refresh failed: {redact(reason)}.{hint}", status_code=resp.status_code)
    if not isinstance(payload, dict) or not payload.get("access_token"):
        raise GoogleAuthError("Google token service returned no access token.")
    return payload


class GoogleTokenProvider:
    """Hands out a valid access token, refreshing it when needed."""

    def __init__(
        self,
        credentials: GoogleCredentials,
        *,
        http: httpx.Client | None = None,
        token_file: str | Path | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.credentials = credentials
        self._http = http
        self._token_file = Path(token_file) if token_file else None
        self._clock = clock

    @classmethod
    def from_env(cls, *, http: httpx.Client | None = None, env: Mapping[str, str] | None = None) -> GoogleTokenProvider | None:
        environ = os.environ if env is None else env
        creds = load_credentials(env=environ)
        if creds is None:
            return None
        return cls(creds, http=http, token_file=environ.get(ENV_TOKEN_FILE) or None)

    def _client(self) -> httpx.Client:
        if self._http is None:
            self._http = httpx.Client(timeout=DEFAULT_TIMEOUT_SECONDS)
        return self._http

    def refresh(self) -> str:
        payload = _post_token_endpoint(
            self._client(),
            self.credentials.token_uri,
            {
                "grant_type": "refresh_token",
                "client_id": self.credentials.client_id,
                "client_secret": self.credentials.client_secret,
                "refresh_token": self.credentials.refresh_token,
            },
        )
        self.credentials.access_token = str(payload["access_token"])
        self.credentials.expiry = self._clock() + float(payload.get("expires_in") or 3600)
        if payload.get("refresh_token"):
            self.credentials.refresh_token = str(payload["refresh_token"])
        if payload.get("scope"):
            self.credentials.scopes = str(payload["scope"]).split()
        if self._token_file is not None:
            save_credentials(self.credentials, self._token_file)
        return self.credentials.access_token

    def get_access_token(self) -> str:
        if self.credentials.is_expired(self._clock()):
            return self.refresh()
        return self.credentials.access_token

    def auth_headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.get_access_token()}"}

    def has_scope(self, scope: str) -> bool:
        """True if the saved grant includes ``scope`` (unknown scopes -> True)."""
        if not self.credentials.scopes:
            return True
        full = scope if scope.startswith("https://") else SCOPE_PREFIX + scope
        if full in self.credentials.scopes:
            return True
        # gmail.modify implies readonly; mail.google.com implies everything.
        if "https://mail.google.com/" in self.credentials.scopes and "gmail" in full:
            return True
        return full == GMAIL_READONLY and GMAIL_MODIFY in self.credentials.scopes


# ---------------------------------------------------------------------------
# One-time consent helpers
# ---------------------------------------------------------------------------


def _full_scopes(scopes: list[str]) -> list[str]:
    return [s if s.startswith("https://") else SCOPE_PREFIX + s for s in scopes]


def build_consent_url(
    client_id: str,
    scopes: list[str],
    *,
    redirect_uri: str = DEFAULT_REDIRECT_URI,
    state: str = "",
    login_hint: str = "",
) -> str:
    params = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": " ".join(_full_scopes(scopes)),
        "access_type": "offline",
        "prompt": "consent",
        "include_granted_scopes": "true",
    }
    if state:
        params["state"] = state
    if login_hint:
        params["login_hint"] = login_hint
    return f"{AUTH_URI}?{urlencode(params)}"


def code_from_redirect(pasted: str) -> str:
    """Accept either the bare code or the full redirect URL and return the code."""
    text = pasted.strip()
    if "code=" not in text:
        return text
    query = urlparse(text).query or text.split("?", 1)[-1]
    values = parse_qs(query).get("code") or []
    if not values:
        raise GoogleAuthError("No code= value found in the pasted address.")
    return values[0]


def exchange_code(
    client_id: str,
    client_secret: str,
    code: str,
    *,
    redirect_uri: str = DEFAULT_REDIRECT_URI,
    http: httpx.Client | None = None,
    clock: Callable[[], float] = time.time,
) -> GoogleCredentials:
    client = http or httpx.Client(timeout=DEFAULT_TIMEOUT_SECONDS)
    payload = _post_token_endpoint(
        client,
        TOKEN_URI,
        {
            "grant_type": "authorization_code",
            "client_id": client_id,
            "client_secret": client_secret,
            "code": code,
            "redirect_uri": redirect_uri,
        },
    )
    refresh_token = str(payload.get("refresh_token") or "")
    if not refresh_token:
        raise GoogleAuthError(
            "Google did not return a refresh token. Remove the app's access at myaccount.google.com/permissions and retry."
        )
    return GoogleCredentials(
        client_id=client_id,
        client_secret=client_secret,
        refresh_token=refresh_token,
        access_token=str(payload["access_token"]),
        expiry=clock() + float(payload.get("expires_in") or 3600),
        scopes=str(payload.get("scope") or "").split(),
    )


def _main(argv: list[str] | None = None) -> int:  # pragma: no cover - interactive
    import argparse
    import secrets

    parser = argparse.ArgumentParser(description="One-time Google consent for the GTM suite.")
    sub = parser.add_subparsers(dest="cmd", required=True)
    consent = sub.add_parser("consent", help="Get a refresh token for one mailbox.")
    consent.add_argument("--client-secrets", required=True)
    consent.add_argument("--token-out", required=True)
    consent.add_argument("--scopes", default="gmail.readonly,calendar.readonly")
    consent.add_argument("--redirect-uri", default=DEFAULT_REDIRECT_URI)
    consent.add_argument("--login-hint", default="")
    args = parser.parse_args(argv)

    client_id, client_secret = read_client_secrets(args.client_secrets)
    state = secrets.token_urlsafe(16)
    scopes = [s.strip() for s in args.scopes.split(",") if s.strip()]
    print("1) Open this address and approve access:\n")
    print(build_consent_url(client_id, scopes, redirect_uri=args.redirect_uri, state=state, login_hint=args.login_hint))
    pasted = input("\n2) Paste the full address you were sent to (or just the code): ")
    if "state=" in pasted and f"state={state}" not in pasted:
        print("The state value does not match. Start again.")
        return 1
    creds = exchange_code(client_id, client_secret, code_from_redirect(pasted), redirect_uri=args.redirect_uri)
    save_credentials(creds, args.token_out)
    print(f"Saved. Set GOOGLE_TOKEN_FILE={args.token_out}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(_main())
