"""Composer + scheduling: compose once for many accounts, per-platform variants, one-tap approval, Postiz.

Lifecycle of a ``content_schedule`` row (``status``):

* ``draft``              saved from the composer (Save draft), or sent back with a Fix note
* ``awaiting_approval``  Schedule pressed: checks passed, Inbox item + Telegram approval created (L2)
* ``rejected``           a person rejected it; the reason is saved and nothing is posted (pause rule)
* ``held``               approval tried while a kill switch was on; nothing was sent
* ``scheduled``          Postiz accepted every account but has not returned the live links yet
* ``handed_off``         practice or manual: copy is ready, nothing was published by us
* ``sent``               Postiz confirmed every account WITH a live URL (the only way to reach sent)
* ``partly_failed`` / ``failed``  some or all accounts failed; failed accounts can be retried once fixed

Sends go through the same guards as the Inbox: kill switch (``assert_send_allowed``), one idempotency
key per schedule + account (unique index on ``sends``), and the fact check gate.
"""

from __future__ import annotations

import os
from typing import Any

from sqlalchemy.orm import Session

from core.connectors.factory import resolve_connector
from core.db.models import (
    ClientHandle,
    ContentScheduleItem,
    DraftRecord,
    InboxItemRecord,
    SendRecord,
)
from core.models.scope import require_client_id, scoped_select, verify_client_record
from core.workflow.accuracy import (
    SendingStopped,
    assert_send_allowed,
    is_sending_stopped,
    raise_alert,
)
from pillar2_content.studio.common import (
    CHANNELS,
    PILLAR,
    PLATFORM_LIMITS,
    POST_WORKFLOW,
    REJECTION_PAUSE_THRESHOLD,
    TASK_KEY,
    clean_copy,
    count_chars,
    iso,
    parse_iso,
    pause_content_posting,
    platform_label,
    utcnow,
)
from pillar2_content.studio.scripts import fact_check

REPEATS = ("none", "daily", "weekly", "monthly")
VIDEO_REQUIRED = ("youtube", "tiktok")
THREAD_PLATFORMS = ("x", "linkedin", "facebook")  # extra blocks go out as replies / first comments
EDITABLE = ("draft", "rejected", "held", "awaiting_approval")


# ---------------------------------------------------------------- accounts


def account_dict(h: ClientHandle) -> dict[str, Any]:
    return {"id": h.id, "platform": h.platform, "platform_label": platform_label(h.platform), "label": h.account_label, "handle": h.handle_or_url, "owner": h.owner, "publish_mode": h.publish_mode, "active": h.active}


def list_accounts(db: Session, client_id: str) -> list[dict[str, Any]]:
    cid = require_client_id(client_id)
    rows = db.scalars(scoped_select(ClientHandle, cid, ClientHandle.active.is_(True)).order_by(ClientHandle.platform, ClientHandle.id)).all()
    return [account_dict(h) for h in rows if h.platform in CHANNELS]


def add_account(db: Session, client_id: str, payload: dict[str, Any]) -> ClientHandle:
    cid = require_client_id(client_id)
    platform = str(payload.get("platform") or "").lower()
    if platform not in CHANNELS:
        raise ValueError(f"Pick a platform: {', '.join(CHANNELS)}.")
    handle = str(payload.get("handle") or "").strip()
    if not handle:
        raise ValueError("Add the account handle or link.")
    row = ClientHandle(entity_id=cid, platform=platform, account_label=str(payload.get("label") or platform_label(platform))[:128], handle_or_url=handle[:256], owner=str(payload.get("owner") or "founder")[:64], publish_mode="postiz", active=True)
    db.add(row)
    db.flush()
    return row


# ---------------------------------------------------------------- compose + checks


def normalize(payload: dict[str, Any]) -> dict[str, Any]:
    repeat = str(payload.get("repeat") or "none").lower()
    media = payload.get("media") or {}
    return {
        "title": clean_copy(str(payload.get("title") or ""))[:256],
        "account_ids": [int(a) for a in payload.get("account_ids") or []],
        "text": clean_copy(str(payload.get("text") or "")),
        "variants": {str(k).lower(): clean_copy(str(v)) for k, v in (payload.get("variants") or {}).items() if str(v).strip()},
        "thread": [clean_copy(str(b)) for b in payload.get("thread") or [] if str(b).strip()],
        "tags": [str(t).strip().lstrip("#")[:40] for t in payload.get("tags") or [] if str(t).strip()][:20],
        "repeat": repeat if repeat in REPEATS else "none",
        "scheduled_for": str(payload.get("scheduled_for") or "").strip(),
        "media": {"render_job_id": media.get("render_job_id"), "paths": [str(p) for p in media.get("paths") or []][:10]},
        "source_draft_id": payload.get("source_draft_id"),
    }


def _text_for(c: dict[str, Any], platform: str) -> str:
    return c["variants"].get(platform) or c["text"]


def _tag_line(tags: list[str]) -> str:
    return " ".join(f"#{t}" for t in tags)


def blocks_for(c: dict[str, Any], platform: str) -> list[str]:
    main = _text_for(c, platform)
    if c["tags"]:
        main = f"{main}\n\n{_tag_line(c['tags'])}".strip()
    return [main] + (c["thread"] if platform in THREAD_PLATFORMS else [])


def validate(db: Session, client_id: str, c: dict[str, Any], *, now=None, require_date: bool = True) -> dict[str, Any]:
    """All checks a composed post must pass before it can go to approval. Does not write."""
    from pillar2_content.studio.video import get_render, render_dict

    cid = require_client_id(client_id)
    issues: list[str] = []
    per: list[dict[str, Any]] = []
    if not c["account_ids"]:
        issues.append("Pick at least one account.")
    if not c["text"] and not c["variants"]:
        issues.append("Write the post text.")
    video: dict[str, Any] | None = None
    if c["media"].get("render_job_id"):
        try:
            video = render_dict(get_render(db, cid, int(c["media"]["render_job_id"])))
        except KeyError:
            issues.append("The attached video build was not found.")
    for aid in c["account_ids"]:
        h = verify_client_record(db, ClientHandle, aid, cid)
        if h is None or not h.active:
            issues.append(f"Account {aid} is not one of this client's active accounts.")
            continue
        blocks = blocks_for(c, h.platform)
        limit = PLATFORM_LIMITS.get(h.platform, 0)
        counts = [count_chars(b) for b in blocks]
        over = [i for i, n in enumerate(counts) if limit and n > limit]
        for i in over:
            issues.append(f"{platform_label(h.platform)} ({h.account_label}) {'post' if i == 0 else f'thread block {i + 1}'} is {counts[i]}/{limit} characters.")
        if h.platform in VIDEO_REQUIRED:
            if video is None:
                issues.append(f"{platform_label(h.platform)} needs a video. Attach a video build.")
            elif not video["publishable"]:
                issues.append(f"The video is not ready to publish: {'; '.join(video['publish_blockers']) or video['status']}")
        per.append({"account_id": h.id, "platform": h.platform, "platform_label": platform_label(h.platform), "label": h.account_label, "handle": h.handle_or_url, "blocks": blocks, "counts": counts, "limit": limit, "over": over})
    if require_date:
        when = parse_iso(c["scheduled_for"])
        if when is None:
            issues.append("Pick the date and time to post.")
        elif when < (now or utcnow()):
            issues.append("Pick a time in the future.")
    if c.get("source_draft_id"):
        d = verify_client_record(db, DraftRecord, int(c["source_draft_id"]), cid)
        if d is not None and not ((d.checks_passed_json or {}).get("fact_check") or {}).get("passed", False):
            issues.append("The linked script or post has an unverified claim. Edit it until the fact check passes.")
    fc: dict[str, Any] = {"passed": True, "unverified_claims": [], "ai_mode": "none"}
    all_text = "\n".join(sorted({b for p in per for b in p["blocks"]}))
    if all_text.strip():
        fc = fact_check(db, cid, all_text, "", prefer_real=False)
        if not fc["passed"]:
            issues.append("Unverified claim: " + "; ".join(fc["unverified_claims"]) + " Edit the text before scheduling.")
    return {"ok": not issues, "issues": issues, "accounts": per, "fact_check": fc, "video": video}


def schedule_dict(row: ContentScheduleItem, db: Session | None = None) -> dict[str, Any]:
    p = row.postiz_payload_json or {}
    c = p.get("compose") or {}
    item = db.get(InboxItemRecord, row.approval_id) if (db is not None and row.approval_id) else None
    return {
        "id": row.id,
        "title": row.title,
        "channel": row.channel,
        "format_type": row.format_type,
        "scheduled_for": row.scheduled_for,
        "status": row.status,
        "compose": c,
        "issues": p.get("issues", []),
        "accounts_result": p.get("accounts_result", {}),
        "reason": p.get("reason", ""),
        "rejection_count": int(p.get("rejection_count") or 0),
        "pause_triggered": p.get("pause_triggered", ""),
        "fix_note": p.get("fix_note", ""),
        "telegram": {k: v for k, v in (p.get("telegram") or {}).items() if k != "payload"},
        "approval_id": row.approval_id,
        "inbox_decision": item.decision if item else None,
        "send_mode": item.send_mode if item else "not_sent",
        "sent_at": p.get("sent_at"),
        "results": p.get("results", {}),
        "alerts": p.get("alerts", []),
        "views_48h": row.views_48h,
        "clicks_48h": row.clicks_48h,
        "leads_7d": row.leads_7d,
        "created_at": iso(row.created_at),
    }


def _get(db: Session, cid: str, schedule_id: int) -> ContentScheduleItem:
    row = verify_client_record(db, ContentScheduleItem, schedule_id, cid)
    if row is None:
        raise KeyError("Scheduled post not found.")
    return row


def _platforms(db: Session, cid: str, ids: list[int]) -> list[str]:
    out = []
    for aid in ids:
        h = verify_client_record(db, ClientHandle, aid, cid)
        if h is not None and h.platform not in out:
            out.append(h.platform)
    return out


def save_draft(db: Session, client_id: str, payload: dict[str, Any], *, schedule_id: int | None = None) -> ContentScheduleItem:
    cid = require_client_id(client_id)
    c = normalize(payload)
    plats = _platforms(db, cid, c["account_ids"])
    fmt = "short_video" if c["media"].get("render_job_id") else ("thread" if c["thread"] else "text_post")
    if schedule_id:
        row = _get(db, cid, schedule_id)
        if row.status not in EDITABLE:
            raise ValueError(f"This post is {row.status.replace('_', ' ')} and can no longer be edited.")
    else:
        row = ContentScheduleItem(entity_id=cid)
        db.add(row)
    row.title = (c["title"] or c["text"][:80] or "Untitled post")[:256]
    row.channel = (plats[0] if len(plats) == 1 else "multi") if plats else "multi"
    row.format_type = fmt
    row.scheduled_for = c["scheduled_for"][:64]
    p = dict(row.postiz_payload_json or {})
    p["compose"] = c
    p["issues"] = validate(db, cid, c, require_date=False)["issues"]
    if row.status in (None, "", "rejected", "held", "scheduled") or schedule_id is None:
        row.status = "draft"
    p.setdefault("history", []).append({"at": iso(utcnow()), "event": "saved"})
    row.postiz_payload_json = p
    db.flush()
    return row


# ---------------------------------------------------------------- approval request


def preview_link(schedule_id: int) -> str:
    base = os.environ.get("APP_BASE_URL", "http://localhost:3000").rstrip("/")
    return f"{base}/content?tab=composer&schedule={schedule_id}"


def schedule_post(db: Session, client_id: str, schedule_id: int, *, now=None, deliver_telegram: bool = True) -> dict[str, Any]:
    """Schedule pressed: run every check, then create ONE approval (Inbox + Telegram). Never posts."""
    from pillar2_content.studio import telegram as tg

    cid = require_client_id(client_id)
    row = _get(db, cid, schedule_id)
    if row.status not in ("draft", "held"):
        raise ValueError(f"This post is {row.status.replace('_', ' ')}; only drafts can be scheduled.")
    p = dict(row.postiz_payload_json or {})
    if int(p.get("rejection_count") or 0) >= REJECTION_PAUSE_THRESHOLD:
        msg = "This post was rejected twice and is paused until an operator reviews and clones or edits a fresh draft."
        p["issues"] = [msg]
        row.postiz_payload_json = p
        db.flush()
        return {"ok": False, "issues": [msg], "schedule": schedule_dict(row, db)}
    c = p.get("compose") or {}
    check = validate(db, cid, c, now=now)
    p["issues"] = check["issues"]
    if not check["ok"]:
        if not (check.get("fact_check") or {}).get("passed", True) and not p.get("claim_alerted"):
            p["claim_alerted"] = True
            raise_alert(
                db,
                client_id=cid,
                kind="content_unverified_claim",
                severity="warning",
                message=f"Blocked scheduling '{row.title[:80]}': unverified claim flagged by fact checker.",
            )
        row.postiz_payload_json = p
        db.flush()
        return {"ok": False, "issues": check["issues"], "schedule": schedule_dict(row, db)}
    preview = "\n\n".join(f"[{a['platform_label']} {a['label']}] {a['blocks'][0][:400]}" for a in check["accounts"])
    item = db.get(InboxItemRecord, row.approval_id) if row.approval_id else None
    if item is None or item.decision not in ("pending",):
        item = InboxItemRecord(client_id=cid, pillar=PILLAR, workflow=POST_WORKFLOW, task_key=TASK_KEY, automation_level="L2", origin="manual", ai_mode="none", send_mode="not_sent", decision="pending")
        db.add(item)
    item.platform = row.channel[:32]
    item.channel_label = ", ".join(f"{a['platform_label']} {a['label']}" for a in check["accounts"])[:160]
    item.title = f"Post: {row.title}"[:512]
    item.draft_text = c.get("text", "")
    item.context_preview = preview[:4000]
    item.source_ref = f"content_schedule:{row.id}"
    item.source_url = preview_link(row.id)
    item.confidence = 0.8
    db.flush()
    row.approval_id = item.id
    row.status = "awaiting_approval"
    p.setdefault("history", []).append({"at": iso(utcnow()), "event": "approval_requested", "inbox_id": item.id})
    msg = tg.approval_message(db, cid, row, item, check)
    delivery = tg.deliver(msg["payload"]) if deliver_telegram else {"delivered_via": "not_requested"}
    p["telegram"] = {**delivery, "practice_secret": msg["practice_secret"], "item_id": msg["item_id"], "payload": msg["payload"]}
    row.postiz_payload_json = p
    db.flush()
    return {"ok": True, "issues": [], "schedule": schedule_dict(row, db), "telegram_payload": msg["payload"], "telegram": delivery}


# ---------------------------------------------------------------- decisions


def send_key(cid: str, schedule_id: int, account_id: int) -> str:
    return f"{cid}:sched{schedule_id}:{POST_WORKFLOW}:acct{account_id}"


def _existing_send(db: Session, key: str) -> SendRecord | None:
    return db.scalars(scoped_select(SendRecord, key.split(":", 1)[0], SendRecord.idempotency_key == key)).first()


def approve_and_publish(db: Session, client_id: str, schedule_id: int, *, by: str = "operator", now=None) -> dict[str, Any]:
    """One-tap approval: kill switch -> checks -> Postiz per account. ``sent`` only with live URLs."""
    from pillar2_content.studio.video import get_render, render_dict

    cid = require_client_id(client_id)
    cur = now or utcnow()
    row = _get(db, cid, schedule_id)
    if row.status not in ("awaiting_approval", "held", "partly_failed", "failed"):
        raise ValueError(f"This post is {row.status.replace('_', ' ')}; nothing to approve.")
    item = db.get(InboxItemRecord, row.approval_id) if row.approval_id else None
    if item is None:
        raise ValueError("Press Schedule first so the post gets an approval.")
    p = dict(row.postiz_payload_json or {})
    c = p.get("compose") or {}

    if int(p.get("rejection_count") or 0) >= REJECTION_PAUSE_THRESHOLD:
        raise ValueError("Not posted: this post was rejected twice and is paused for operator review.")

    try:
        assert_send_allowed(db, cid, POST_WORKFLOW)
    except SendingStopped as exc:
        row.status = "held"
        p["reason"] = str(exc)
        p.setdefault("history", []).append({"at": iso(cur), "event": "held", "reason": str(exc)})
        row.postiz_payload_json = p
        db.flush()
        raise ValueError(f"Not posted: {exc}") from exc

    check = validate(db, cid, c, now=cur, require_date=False)
    if not check["ok"]:
        p["issues"] = check["issues"]
        if not (check.get("fact_check") or {}).get("passed", True) and not p.get("claim_alerted"):
            p["claim_alerted"] = True
            raise_alert(
                db,
                client_id=cid,
                kind="content_unverified_claim",
                severity="warning",
                message=f"Blocked publishing '{row.title[:80]}': unverified claim flagged by fact checker.",
            )
        row.postiz_payload_json = p
        db.flush()
        raise ValueError("Blocked by checks: " + " ".join(check["issues"]))

    video = check.get("video") or (render_dict(get_render(db, cid, int(c["media"]["render_job_id"]))) if (c.get("media") or {}).get("render_job_id") else None)
    conn = resolve_connector(db, cid, "postiz")
    results: dict[str, Any] = dict(p.get("accounts_result") or {})
    for acct in check["accounts"]:
        aid = acct["account_id"]
        key = send_key(cid, row.id, aid)
        prior = _existing_send(db, key)
        if prior is not None:
            results.setdefault(str(aid), {})["duplicate_blocked"] = True
            continue
        payload = {
            "approval_id": item.id,
            "type": "schedule",
            "date": row.scheduled_for,
            "platform": acct["platform"],
            "integration": acct["handle"],
            "account_label": acct["label"],
            "text": acct["blocks"][0],
            "thread": acct["blocks"][1:],
            "tags": c.get("tags", []),
            "repeat": c.get("repeat", "none"),
            "media": ([video["video_path"]] if video and video.get("publishable") and video.get("video_path") else []) + list((c.get("media") or {}).get("paths") or []),
            "idempotency_key": key,
        }
        res = conn.send(client_id=cid, payload=payload)
        base = {"platform": acct["platform"], "label": acct["label"], "external_id": res.external_id, "detail": res.detail, "at": iso(cur)}
        if res.error:
            results[str(aid)] = {**base, "status": "failed", "send_mode": "not_sent", "error": res.error, "live_url": ""}
            db.add(SendRecord(client_id=cid, inbox_item_id=item.id, pillar=PILLAR, channel=acct["platform"], send_mode="not_sent", error=res.error[:2000]))
        elif res.confirmed and res.send_mode == "api" and res.live_url:
            results[str(aid)] = {**base, "status": "sent", "send_mode": "api", "live_url": res.live_url}
            db.add(SendRecord(client_id=cid, inbox_item_id=item.id, pillar=PILLAR, channel=acct["platform"], send_mode="api", live_url=res.live_url, external_message_id=res.external_id, idempotency_key=key))
        elif res.confirmed and res.send_mode == "api":
            results[str(aid)] = {**base, "status": "scheduled", "send_mode": "api", "live_url": ""}
            db.add(SendRecord(client_id=cid, inbox_item_id=item.id, pillar=PILLAR, channel=acct["platform"], send_mode="api", external_message_id=res.external_id, idempotency_key=key))
        else:
            mode = res.send_mode if res.send_mode in ("practice", "manual") else "manual"
            results[str(aid)] = {**base, "status": "handed_off", "send_mode": mode, "live_url": ""}
            db.add(SendRecord(client_id=cid, inbox_item_id=item.id, pillar=PILLAR, channel=acct["platform"], send_mode=mode, external_message_id=res.external_id, idempotency_key=key))
        db.flush()

    _roll_up(row, item, results, cur, by)
    p = dict(row.postiz_payload_json or {})
    p["accounts_result"] = results
    p.setdefault("history", []).append({"at": iso(cur), "event": "approved", "by": by, "status": row.status})
    row.postiz_payload_json = p
    db.flush()
    return {"schedule": schedule_dict(row, db), "connector_mode": "real" if conn.health().mode == "real" else "practice"}


def _roll_up(row: ContentScheduleItem, item: InboxItemRecord, results: dict[str, Any], cur, by: str) -> None:
    statuses = [r.get("status") for r in results.values() if r.get("status")]
    p = dict(row.postiz_payload_json or {})
    if statuses and all(s == "sent" for s in statuses):
        row.status, item.decision, item.send_mode = "sent", "sent", "api"
        item.published_at = cur
        p.setdefault("sent_at", iso(cur))
    elif statuses and all(s == "failed" for s in statuses):
        row.status, item.decision, item.send_mode = "failed", "failed", "not_sent"
    elif "failed" in statuses:
        row.status, item.decision = "partly_failed", "approved"
    elif "scheduled" in statuses:
        row.status, item.decision, item.send_mode = "scheduled", "approved", "api"
    else:
        practice = any(r.get("send_mode") == "practice" for r in results.values())
        row.status, item.decision, item.send_mode = "handed_off", "handed_off", "practice" if practice else "manual"
        p.setdefault("handed_off_at", iso(cur))
    item.reviewed_by = by
    item.decided_at = cur
    item.publish_result_json = {"mode": row.status, "accounts": results}
    row.postiz_payload_json = p


def confirm_live_url(db: Session, client_id: str, schedule_id: int, account_id: int, live_url: str, *, source: str = "postiz", now=None) -> dict[str, Any]:
    """Postiz webhook / refresh (or a person after posting by hand) supplies the live link for one account."""
    cid = require_client_id(client_id)
    if not live_url.strip().lower().startswith(("http://", "https://")):
        raise ValueError("Paste the full live link (https://...).")
    row = _get(db, cid, schedule_id)
    item = db.get(InboxItemRecord, row.approval_id) if row.approval_id else None
    p = dict(row.postiz_payload_json or {})
    results = dict(p.get("accounts_result") or {})
    r = dict(results.get(str(account_id)) or {})
    if not r:
        raise KeyError("That account was not part of this post.")
    if r.get("status") not in ("scheduled", "handed_off", "sent"):
        raise ValueError("Only scheduled or handed off accounts can get a live link.")
    r.update({"status": "sent", "live_url": live_url.strip(), "send_mode": "api" if source == "postiz" else "manual"})
    results[str(account_id)] = r
    send = _existing_send(db, send_key(cid, row.id, account_id))
    if send is not None:
        send.live_url = live_url.strip()[:1024]
        send.send_mode = r["send_mode"]
    p["accounts_result"] = results
    row.postiz_payload_json = p
    if item is not None:
        _roll_up(row, item, results, now or utcnow(), item.reviewed_by or "operator")
    db.flush()
    return schedule_dict(row, db)


def reject(db: Session, client_id: str, schedule_id: int, reason: str, *, by: str = "operator") -> dict[str, Any]:
    """Pause rule: a rejected piece stops, the reason is saved, and the topic learns from it."""
    from core.db.models import ContentTrend
    from pillar2_content.studio.topics import note_on_topic

    cid = require_client_id(client_id)
    row = _get(db, cid, schedule_id)
    if row.status in ("sent", "scheduled", "handed_off"):
        raise ValueError("This post already went to Postiz; delete it there if needed.")
    why = (reason or "").strip() or "Rejected without a reason"
    p = dict(row.postiz_payload_json or {})
    p["reason"] = why
    p["rejection_count"] = int(p.get("rejection_count") or 0) + 1
    p.setdefault("history", []).append({"at": iso(utcnow()), "event": "rejected", "by": by, "reason": why})
    row.status = "rejected"
    item = db.get(InboxItemRecord, row.approval_id) if row.approval_id else None
    if item is not None:
        item.decision, item.reason, item.reviewed_by, item.decided_at = "rejected", why, by, utcnow()
    src = (p.get("compose") or {}).get("source_draft_id")
    d = db.get(DraftRecord, int(src)) if src else None
    tid = (d.checks_passed_json or {}).get("topic_id") if d is not None and d.client_id == cid else None
    topic = db.get(ContentTrend, tid) if tid else None
    topic_rejections = 0
    if topic is not None and topic.entity_id == cid:
        note_on_topic(topic, "rejections", {"reason": why, "schedule_id": row.id})
        topic_rejections = len((topic.metadata_json or {}).get("rejections") or [])
    if p["rejection_count"] >= REJECTION_PAUSE_THRESHOLD or topic_rejections >= REJECTION_PAUSE_THRESHOLD:
        p["pause_triggered"] = "rejected_twice"
        pause_reason = f"Content paused after repeated rejection on '{row.title[:80]}': {why}"
        newly_paused = pause_content_posting(db, cid, pause_reason, set_by=by or "pause_rule")
        if newly_paused or p["rejection_count"] == REJECTION_PAUSE_THRESHOLD:
            raise_alert(db, client_id=cid, kind="content_rejected_twice", severity="warning", message=pause_reason)
    row.postiz_payload_json = p
    db.flush()
    return schedule_dict(row, db)


def send_back_with_note(db: Session, client_id: str, schedule_id: int, note: str, *, by: str = "operator") -> dict[str, Any]:
    """Fix: back to draft with the note; the pending approval is closed (a new one comes on Schedule)."""
    cid = require_client_id(client_id)
    row = _get(db, cid, schedule_id)
    if row.status != "awaiting_approval":
        raise ValueError("Only posts waiting for approval can be sent back.")
    p = dict(row.postiz_payload_json or {})
    p["fix_note"] = (note or "").strip()[:1000]
    p.setdefault("history", []).append({"at": iso(utcnow()), "event": "fix_requested", "by": by, "note": p["fix_note"]})
    row.status = "draft"
    row.postiz_payload_json = p
    item = db.get(InboxItemRecord, row.approval_id) if row.approval_id else None
    if item is not None:
        item.decision, item.reason, item.reviewed_by, item.decided_at = "rejected", f"Sent back to fix: {p['fix_note']}", by, utcnow()
    db.flush()
    return schedule_dict(row, db)


def list_schedule(db: Session, client_id: str, *, start: str | None = None, end: str | None = None, status: str | None = None) -> list[dict[str, Any]]:
    cid = require_client_id(client_id)
    rows = db.scalars(scoped_select(ContentScheduleItem, cid).order_by(ContentScheduleItem.scheduled_for, ContentScheduleItem.id)).all()
    out = []
    for r in rows:
        if status and r.status != status:
            continue
        if start and r.scheduled_for and r.scheduled_for < start:
            continue
        if end and r.scheduled_for and r.scheduled_for > end:
            continue
        out.append(schedule_dict(r, db))
    return out


def get_schedule(db: Session, client_id: str, schedule_id: int) -> dict[str, Any]:
    return schedule_dict(_get(db, require_client_id(client_id), schedule_id), db)


def sending_stopped(db: Session) -> bool:
    return is_sending_stopped(db)
