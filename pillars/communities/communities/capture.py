"""One-click capture of a pasted URL or pasted thread text (FB groups, LinkedIn, Quora, Discord ...).

Capture -> Find (origin "manual") -> score -> draft -> Inbox. A person chose the thread, so it is drafted
even when it scores below the bar (the low score and its reason stay visible on the card).

The bookmarklet posts the current page URL, title and selected text to
``POST /api/communities/capture/bookmarklet`` as a normal form submit in a new tab (no CORS needed),
authenticated by a per-user capture token (HMAC, revocable by rotating the client's token version).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
from typing import Any

from sqlalchemy.orm import Session

from core.models.scope import require_client_id
from core.workflow.engine import WorkflowEngine
from pillars.communities.communities.common import PILLAR, iso, utcnow
from pillars.communities.communities.replies import draft_for_opportunity, inbox_for
from pillars.communities.communities.scoring import apply_score, min_score_for, score_thread
from pillars.communities.communities.urls import canonicalize, platform_label, text_dedupe_key
from pillars.communities.communities.watchlists import get_settings, get_target

MAX_TEXT = 6000
TOKEN_PREFIX = "cq1"


def _secret() -> bytes:
    env = os.environ.get("COMMUNITIES_CAPTURE_SECRET", "").strip()
    if env:
        return env.encode()
    from core.config import get_settings as app_settings

    return ("communities-capture|" + app_settings().session_secret).encode()


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def make_capture_token(db: Session, client_id: str, user: str) -> str:
    cid = require_client_id(client_id)
    version = int(get_settings(db, cid).get("capture_token_version", 1))
    body = _b64(json.dumps({"c": cid, "u": (user or "operator")[:64], "v": version}, separators=(",", ":")).encode())
    sig = _b64(hmac.new(_secret(), f"{TOKEN_PREFIX}.{body}".encode(), hashlib.sha256).digest())[:32]
    return f"{TOKEN_PREFIX}.{body}.{sig}"


def verify_capture_token(db: Session, token: str) -> tuple[str, str]:
    """Return (client_id, user) or raise PermissionError."""
    parts = (token or "").strip().split(".")
    if len(parts) != 3 or parts[0] != TOKEN_PREFIX:
        raise PermissionError("Capture link is not valid. Reinstall the bookmarklet from the Manual Round tab.")
    expected = _b64(hmac.new(_secret(), f"{TOKEN_PREFIX}.{parts[1]}".encode(), hashlib.sha256).digest())[:32]
    if not hmac.compare_digest(expected, parts[2]):
        raise PermissionError("Capture link signature does not match. Reinstall the bookmarklet.")
    try:
        data = json.loads(_unb64(parts[1]))
    except (ValueError, json.JSONDecodeError) as exc:
        raise PermissionError("Capture link is damaged. Reinstall the bookmarklet.") from exc
    cid = str(data.get("c", ""))
    if int(get_settings(db, cid).get("capture_token_version", 1)) != int(data.get("v", 0)):
        raise PermissionError("This capture link was turned off. Reinstall the bookmarklet from the Manual Round tab.")
    return cid, str(data.get("u", "operator"))


def bookmarklet_js(base_url: str, token: str) -> str:
    """A ``javascript:`` URL. Opens a new tab with the capture result; sends URL, title and selected text."""
    action = base_url.rstrip("/") + "/api/communities/capture/bookmarklet"
    safe_action = json.dumps(action)
    safe_token = json.dumps(token)
    js = (
        "(function(){var f=document.createElement('form');f.method='POST';f.action=" + safe_action + ";f.target='_blank';"
        "var sel='';try{sel=String(window.getSelection()||'');}catch(e){}"
        "var d={token:" + safe_token + ",url:location.href,title:document.title,text:sel.slice(0,6000)};"
        "for(var k in d){var i=document.createElement('input');i.type='hidden';i.name=k;i.value=d[k];f.appendChild(i);}"
        "document.body.appendChild(f);f.submit();setTimeout(function(){f.remove();},500);})();"
    )
    return "javascript:" + js


def capture_thread(
    db: Session,
    client_id: str,
    *,
    url: str = "",
    text: str = "",
    title: str = "",
    platform: str = "",
    community: str = "",
    target_id: int | None = None,
    captured_by: str = "operator",
    via: str = "dashboard",
    prefer_real: bool = True,
    draft: bool = True,
) -> dict[str, Any]:
    cid = require_client_id(client_id)
    url = (url or "").strip()
    text = re.sub(r"\r\n?", "\n", (text or "")).strip()[:MAX_TEXT]
    title = re.sub(r"\s+", " ", (title or "")).strip()
    if not url and not text:
        raise ValueError("Paste a thread link or the thread text.")
    target_name = ""
    if target_id is not None:
        tgt = get_target(db, cid, int(target_id))
        target_name = str((tgt.config_json or {}).get("name", ""))
        community = community or target_name

    if url:
        canon = canonicalize(url)
        plat, key, canon_url = canon.platform, canon.dedupe_key, canon.url
        community = community or canon.community
    else:
        plat = (platform or "manual").strip().lower() or "manual"
        key, canon_url = text_dedupe_key(text), ""

    # Title from the first line of pasted text when the page title is missing or generic.
    if not title or title.lower() in ("reddit", "linkedin", "facebook", "quora", "(1) facebook"):
        first = text.split("\n", 1)[0].strip() if text else ""
        title = (first[:160] if first else title) or f"Thread on {platform_label(plat)}"
    if not text:
        text = title

    engine = WorkflowEngine(db, cid)
    find, created = engine.ingest_find(
        pillar=PILLAR,
        platform=plat,
        external_id=key,
        url=canon_url,
        title=title,
        body=text,
        origin="manual",
        source_id=target_id,
        raw_json={
            "platform_label": platform_label(plat),
            "community": community,
            "original_url": url,
            "captured_by": captured_by,
            "captured_via": via,
            "captured_at": iso(utcnow()),
            "target_id": target_id,
            "target_name": target_name,
            "age_known": False,
        },
    )
    from core.db.models import OpportunityRecord
    from core.models.scope import scoped_select

    opp = db.scalars(scoped_select(OpportunityRecord, cid, OpportunityRecord.find_id == find.id)).first()
    if not created and opp is not None:
        item = inbox_for(db, cid, opp.id)
        return {"find_id": find.id, "opportunity_id": opp.id, "inbox_id": item.id if item else None, "score": opp.score, "status": opp.status, "duplicate": True, "platform": plat, "platform_label": platform_label(plat), "reasons": list(opp.reasons_json or []), "message": "Already captured; opened the existing thread."}

    result = score_thread(db, cid, title=find.title, body=find.body, platform=plat, community=community, url=canon_url, find_id=find.id, prefer_real=prefer_real)
    opp = apply_score(db, engine, find, result, min_score=min_score_for(db, cid), owner=captured_by or "content_communities")
    item = None
    warnings = list(result.warnings)
    if draft:
        try:
            item = draft_for_opportunity(db, cid, opp.id, force=True, assignee=captured_by or "content_communities", prefer_real=prefer_real)
        except ValueError as exc:
            warnings.append(str(exc))
    msg = f"Captured from {platform_label(plat)}. Score {result.score}/10."
    if result.trap:
        msg += f" Looks like a trap: {result.reasons[0].removeprefix('Rule check: ')}"
    elif result.score < min_score_for(db, cid):
        msg += " Below the usual bar, drafted because you picked it."
    return {
        "find_id": find.id,
        "opportunity_id": opp.id,
        "inbox_id": item.id if item else None,
        "score": result.score,
        "status": opp.status,
        "duplicate": False,
        "platform": plat,
        "platform_label": platform_label(plat),
        "reasons": result.reasons,
        "trap": result.trap,
        "warnings": warnings,
        "message": msg,
    }
