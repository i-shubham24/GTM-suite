from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import parse_qs

import httpx
import pytest

from core.integrations import google_auth as ga


def _token_file(tmp_path: Path, **overrides: object) -> Path:
    data = {
        "client_id": "cid.apps.googleusercontent.com",
        "client_secret": "csecret",
        "refresh_token": "rtoken",
        "token": "old-access",
        "expiry": "2020-01-01T00:00:00Z",
        "scopes": [ga.GMAIL_READONLY],
    }
    data.update(overrides)
    path = tmp_path / "token.json"
    path.write_text(json.dumps({k: v for k, v in data.items() if v is not None}), encoding="utf-8")
    return path


def test_load_credentials_from_token_file(tmp_path: Path) -> None:
    creds = ga.load_credentials(token_file=_token_file(tmp_path), env={})
    assert creds is not None
    assert creds.client_id.startswith("cid")
    assert creds.refresh_token == "rtoken"
    assert creds.access_token == "old-access"
    assert creds.is_expired()


def test_load_credentials_uses_client_secrets_file(tmp_path: Path) -> None:
    token = _token_file(tmp_path, client_id=None, client_secret=None)
    secrets = tmp_path / "client.json"
    secrets.write_text(json.dumps({"installed": {"client_id": "from-file", "client_secret": "s2"}}), encoding="utf-8")
    creds = ga.load_credentials(env={ga.ENV_TOKEN_FILE: str(token), ga.ENV_CLIENT_SECRETS_FILE: str(secrets)})
    assert creds is not None and creds.client_id == "from-file" and creds.client_secret == "s2"


def test_load_credentials_env_vars_and_none() -> None:
    assert ga.load_credentials(env={}) is None
    creds = ga.load_credentials(
        env={ga.ENV_CLIENT_ID: "a", ga.ENV_CLIENT_SECRET: "b", ga.ENV_REFRESH_TOKEN: "c"}
    )
    assert creds is not None and creds.refresh_token == "c" and creds.is_expired()


def test_broken_config_raises_plain_errors(tmp_path: Path) -> None:
    with pytest.raises(ga.GoogleAuthError, match="not found"):
        ga.load_credentials(token_file=tmp_path / "missing.json", env={})
    bad = tmp_path / "bad.json"
    bad.write_text("{nope", encoding="utf-8")
    with pytest.raises(ga.GoogleAuthError, match="not valid JSON"):
        ga.load_credentials(token_file=bad, env={})
    with pytest.raises(ga.GoogleAuthError, match="refresh_token"):
        ga.load_credentials(token_file=_token_file(tmp_path, refresh_token=None), env={})


def test_refresh_posts_form_and_persists(tmp_path: Path, recorder_factory) -> None:
    def route(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "oauth2.googleapis.com"
        return httpx.Response(200, json={"access_token": "new-access", "expires_in": 3599, "scope": ga.GMAIL_READONLY})

    rec = recorder_factory(route)
    path = _token_file(tmp_path)
    creds = ga.load_credentials(token_file=path, env={})
    assert creds is not None
    provider = ga.GoogleTokenProvider(creds, http=rec.client(), token_file=path, clock=lambda: 2_000_000_000.0)
    assert provider.get_access_token() == "new-access"
    form = parse_qs(rec.requests[0].content.decode())
    assert form["grant_type"] == ["refresh_token"] and form["refresh_token"] == ["rtoken"]
    # Cached until expiry: no second request.
    assert provider.auth_headers() == {"Authorization": "Bearer new-access"}
    assert len(rec.requests) == 1
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["token"] == "new-access" and saved["refresh_token"] == "rtoken"


def test_refresh_failure_message_has_no_secrets(tmp_path: Path, recorder_factory) -> None:
    rec = recorder_factory(
        lambda r: httpx.Response(400, json={"error": "invalid_grant", "error_description": "Token has been expired or revoked."})
    )
    creds = ga.load_credentials(token_file=_token_file(tmp_path), env={})
    provider = ga.GoogleTokenProvider(creds, http=rec.client())  # type: ignore[arg-type]
    with pytest.raises(ga.GoogleAuthError) as info:
        provider.get_access_token()
    message = str(info.value)
    assert "consent flow again" in message
    assert "rtoken" not in message and "csecret" not in message


def test_consent_helpers(recorder_factory) -> None:
    url = ga.build_consent_url("cid", ["gmail.readonly", ga.CALENDAR_READONLY], state="xyz")
    query = parse_qs(url.split("?", 1)[1])
    assert query["access_type"] == ["offline"] and query["prompt"] == ["consent"]
    assert query["scope"] == [f"{ga.GMAIL_READONLY} {ga.CALENDAR_READONLY}"]
    assert ga.code_from_redirect("http://127.0.0.1:8765/?state=xyz&code=4/abc&scope=x") == "4/abc"
    assert ga.code_from_redirect("  4/raw-code ") == "4/raw-code"

    rec = recorder_factory(lambda r: httpx.Response(200, json={"access_token": "a", "refresh_token": "r", "expires_in": 3600}))
    creds = ga.exchange_code("cid", "sec", "4/abc", http=rec.client(), clock=lambda: 0.0)
    assert creds.refresh_token == "r" and creds.expiry == 3600.0
    rec2 = recorder_factory(lambda r: httpx.Response(200, json={"access_token": "a"}))
    with pytest.raises(ga.GoogleAuthError, match="refresh token"):
        ga.exchange_code("cid", "sec", "4/abc", http=rec2.client())


def test_has_scope() -> None:
    creds = ga.GoogleCredentials(client_id="a", client_secret="b", refresh_token="c", scopes=[ga.GMAIL_MODIFY])
    provider = ga.GoogleTokenProvider(creds)
    assert provider.has_scope("gmail.readonly")
    assert provider.has_scope(ga.GMAIL_MODIFY)
    assert not provider.has_scope("gmail.send")
