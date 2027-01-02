"""Reply drafting, community validators, copy-ready payloads and the manual "mark posted" flow.

Posting is ALWAYS manual (L1). This module never calls a platform API. A human copies the reply,
posts it from their own account, then pastes the live comment URL; that URL is recorded through the
workflow engine as a Send with ``send_mode="manual"``.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from datetime import timedelta
from typing import Any

from sqlalchemy.orm import Session

from core.ai.runner import HelperRunner
from core.db.models import (
    DraftRecord,
    FindRecord,
    InboxItemRecord,
    OpportunityRecord,
    OutcomeRecord,
    SendRecord,
)
from core.models.scope import require_client_id, scoped_select, verify_client_record
from core.workflow.engine import WorkflowEngine, validate_transition
from pillars.communities.communities.common import (
    PILLAR,
    TASK_KEY,
    WORKFLOW,
    clean_copy,
    iso,
    utcnow,
)
from pillars.communities.communities.urls import canonicalize, platform_label

# Community tone + word limits per platform. Every max stays within the core community_reply limit (180).
PLATFORM_STYLE: dict[str, dict[str, Any]] = {
    "reddit": {"tone": "peer_casual", "hint": "Write like a helpful peer on Reddit: plain, casual, direct. Short paragraphs, no headings, no sign-off, no brand.", "min_words": 40, "max_words": 160},
    "linkedin": {"tone": "structured_professional", "hint": "LinkedIn comment: slightly polished and structured. One-line diagnosis, then 2-3 short numbered points. No hashtags, no pitch.", "min_words": 40, "max_words": 150},
    "quora": {"tone": "structured_answer", "hint": "Quora answer: thorough and structured. Lead with the direct answer, then numbered steps with the reason for each.", "min_words": 70, "max_words": 180},
    "indiehackers": {"tone": "founder_to_founder", "hint": "Indie Hackers: founder to founder. Share what you would do in their shoes, honest trade-offs, practical and brief.", "min_words": 40, "max_words": 150},
    "hackernews": {"tone": "plain_technical", "hint": "Hacker News: plain, technical and modest. No marketing words at all.", "min_words": 25, "max_words": 120},
    "stackoverflow": {"tone": "technical_answer", "hint": "Stack Exchange answer: direct technical answer, concrete steps.", "min_words": 40, "max_words": 180},
    "discord": {"tone": "chat_short", "hint": "Discord chat: short and friendly, 2-4 sentences.", "min_words": 15, "max_words": 80},
    "facebook": {"tone": "friendly_group", "hint": "Facebook group: friendly and plain, like a neighbour who knows the topic.", "min_words": 30, "max_words": 120},
    "substack": {"tone": "thoughtful_comment", "hint": "Substack comment: thoughtful, adds one useful idea to the discussion.", "min_words": 30, "max_words": 120},
    "x": {"tone": "chat_short", "hint": "Short reply, one clear tip.", "min_words": 10, "max_words": 50},
}
DEFAULT_STYLE: dict[str, Any] = {"tone": "helpful_diagnostic", "hint": "Helpful peer answer: diagnosis first, then 2-4 concrete steps.", "min_words": 40, "max_words": 150}

# Community-specific banned phrases on top of the client's Business Profile list.
COMMUNITY_BANNED: tuple[str, ...] = (
    "great question", "as an agency owner", "dm me", "dm us", "pm me", "check out our", "our agency", "hire us",
    "book a call", "book a free", "schedule a call", "feel free to reach out", "reach out to us", "visit our website",
    "link in bio", "we can help you", "we offer", "our team can", "i hope this helps!", "happy to jump on a call",
)

POSTING_STEPS: dict[str, list[str]] = {
    "reddit": ["Open the thread.", "Check the subreddit rules for self-promotion.", "Paste the reply as a top-level comment.", "Click the comment's 'Share' then 'Copy link' and paste it here."],
    "linkedin": ["Open the post.", "Paste the reply as a comment from your own profile.", "Click the three dots on your comment, 'Copy link to comment', and paste it here."],
    "quora": ["Open the question.", "Click 'Answer' and paste the reply.", "After posting, open your answer and copy its link here."],
    "indiehackers": ["Open the post.", "Paste the reply as a comment.", "Copy your comment's link and paste it here."],
    "hackernews": ["Open the item.", "Paste the reply.", "Click your comment's timestamp and paste that URL here."],
    "facebook": ["Open the group post (you must be a member).", "Paste the reply as a comment.", "Copy the comment link (timestamp) and paste it here."],
    "discord": ["Open the channel.", "Paste the reply in the thread.", "Right click your message, 'Copy Message Link', and paste it here."],
}
DEFAULT_STEPS = ["Open the thread.", "Paste the reply from your own account.", "Copy the link to your comment and paste it here."]

LINK_ASK_RE = re.compile(r"\b(link|links|url|website|tool|tools|resource|resources|recommend (a|an|any)|which (app|tool|service|plugin)|share (a|your))\b", re.IGNORECASE)


def style_for(platform: str) -> dict[str, Any]:
    return PLATFORM_STYLE.get(platform, DEFAULT_STYLE)


def thread_asks_for_link(title: str, body: str) -> bool:
    return bool(LINK_ASK_RE.search(f"{title}\n{body}"))


@dataclass
class ReplyCheck:
    passed: bool
    violations: list[dict[str, str]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    word_count: int = 0

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def validate_reply(
    *,
    client_id: str,
    text: str,
    platform: str,
    title: str = "",
    body: str = "",
    db: Session | None = None,
    run_fact_check: bool = True,
) -> ReplyCheck:
    """Hard validators (plain code): core content checks + community rules + per-platform word limits."""
    from core.workflow.validators import extract_links, validate_text, word_count

    source = f"{title}\n{body}"
    v: list[dict[str, str]] = []
    banned_extra: list[str] = []
    if db is not None:
        from core.db.models import EntityRecord

        ent = db.get(EntityRecord, client_id)
        banned_extra = list((ent.reply_rules_json or {}).get("banned_phrases", [])) if ent else []
    core_res = validate_text(client_id=client_id, text=text, kind="reply", pillar=PILLAR, source_text=source, extra_banned=banned_extra)
    v.extend(core_res.violations)
    codes = {x["code"] for x in v}
    low = (text or "").lower()

    links = extract_links(text)
    asked = thread_asks_for_link(title, body)
    if links and not asked and "link_policy" not in codes:
        v.append({"code": "link_policy", "message": "No links unless the thread asks for one. Remove the link."})

    for phrase in COMMUNITY_BANNED:
        if phrase in low:
            v.append({"code": "community_pitch", "message": f"Sounds like a pitch in a community ('{phrase}'). Communities ban self-promotion."})

    wc = word_count(text)
    style = style_for(platform)
    if wc > int(style["max_words"]):
        v.append({"code": "platform_word_limit", "message": f"{wc} words; keep {platform_label(platform)} replies under {style['max_words']}."})
    warnings: list[str] = []
    if wc < int(style["min_words"]):
        warnings.append(f"Only {wc} words; {platform_label(platform)} answers usually need at least {style['min_words']} to be useful.")
    if "?" not in text and platform in ("reddit", "indiehackers", "facebook"):
        warnings.append("No follow-up question; one short question often starts the conversation.")

    if run_fact_check and db is not None and text.strip():
        try:
            from core.workflow.accuracy import run_fact_check as _fc

            fc = _fc(db, client_id, text, source)
            if not fc.get("passed", True):
                for claim in fc.get("unverified_claims", [])[:4]:
                    v.append({"code": "fact_check", "message": f"Not backed by the Business Profile or the thread: {claim}"})
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"Fact check skipped: {str(exc)[:80]}")
    return ReplyCheck(passed=not v, violations=v, warnings=warnings, word_count=wc)


# ---------------------------------------------------------------- drafting


def _load(db: Session, client_id: str, opp_id: int) -> tuple[OpportunityRecord, FindRecord]:
    opp = verify_client_record(db, OpportunityRecord, opp_id, client_id)
    if opp is None:
        raise KeyError(f"Thread {opp_id} not found for this client")
    find = db.get(FindRecord, opp.find_id)
    if find is None:
        raise KeyError(f"Thread {opp_id} has no source record")
    return opp, find


def inbox_for(db: Session, client_id: str, opp_id: int) -> InboxItemRecord | None:
    return db.scalars(scoped_select(InboxItemRecord, client_id, InboxItemRecord.opportunity_id == opp_id)).first()


def latest_draft(db: Session, client_id: str, opp_id: int) -> DraftRecord | None:
    return db.scalars(
        scoped_select(DraftRecord, client_id, DraftRecord.opportunity_id == opp_id).order_by(DraftRecord.id.desc())
    ).first()


def _strip_openers(text: str) -> str:
    out = re.sub(r"^(great question[.!,]?\s*|good question[.!,]?\s*|hi( there)?[,!]?\s*|hey( there)?[,!]?\s*)", "", text.strip(), flags=re.IGNORECASE)
    return out[:1].upper() + out[1:] if out else out


def write_reply(
    db: Session,
    client_id: str,
    find: FindRecord,
    opp: OpportunityRecord,
    *,
    note: str = "",
    previous: str = "",
    prefer_real: bool = True,
    runner: HelperRunner | None = None,
) -> tuple[str, str, dict[str, Any]]:
    """Run reply_writer with the platform tone hint. Returns (text, ai_mode, checks)."""
    platform = find.platform
    style = style_for(platform)
    raw = find.raw_json or {}
    asked = thread_asks_for_link(find.title, find.body)
    payload = {
        "platform": platform,
        "platform_label": platform_label(platform),
        "community": raw.get("community", ""),
        "channel_label": raw.get("community") or platform_label(platform),
        "title": find.title,
        "body": (find.body or "")[:2500],
        "matched_service": opp.matched_service,
        "intent_score": opp.score,
        "score": opp.score,
        "rationale": "; ".join(opp.reasons_json or [])[:400],
        "tone_hint": style["hint"],
        "tone": style["tone"],
        "word_range": f"{style['min_words']}-{style['max_words']} words",
        "cta_mode": "link_ok_if_asked" if asked else "no_link",
        "rules": "Diagnosis first. No pitch, no prices, no links unless asked, no em dashes, never mention our company.",
    }
    if note.strip():
        payload["fix_note"] = note.strip()[:500]
        payload["previous_draft"] = previous[:1500]
    run = runner or HelperRunner(db, client_id)
    out, ai_mode, warnings = run.run_with_meta("reply_writer", payload, prefer_real=prefer_real)
    text = clean_copy(_strip_openers(str(out.get("reply_text") or "")))
    check = validate_reply(client_id=client_id, text=text, platform=platform, title=find.title, body=find.body, db=db)
    checks = {
        "confidence": float(out.get("confidence", 0.5) or 0.5),
        "confidence_reasons": list(out.get("confidence_reasons") or []),
        "violations": check.violations,
        "validator_warnings": check.warnings,
        "warnings": list(warnings),  # AI fallback warnings (engine routes these to a person)
        "passed": check.passed,
        "word_count": check.word_count,
        "tone": style["tone"],
        "platform": platform,
        "fix_note": note.strip()[:500] if note else "",
    }
    return text, ai_mode, checks


def draft_for_opportunity(
    db: Session,
    client_id: str,
    opp_id: int,
    *,
    note: str = "",
    force: bool = False,
    assignee: str = "content_communities",
    prefer_real: bool = True,
    runner: HelperRunner | None = None,
) -> InboxItemRecord:
    """Draft (or redraft with a human note) and place the reply in the Inbox. Never auto-sends."""
    cid = require_client_id(client_id)
    opp, find = _load(db, cid, opp_id)
    engine = WorkflowEngine(db, cid)
    existing = inbox_for(db, cid, opp.id)

    if opp.status in ("sent", "replied", "won", "lost"):
        raise ValueError("This reply is already posted; drafting again would not change what is live.")
    if opp.status == "skipped":
        if not force:
            raise ValueError("This thread scored below the bar. Use 'Draft anyway' if a person decided it is worth answering.")
        validate_transition("skipped", "qualified")
        opp.status = "qualified"
        opp.reasons_json = [*list(opp.reasons_json or []), "A person chose to answer this thread anyway."]
    if opp.status == "found":
        raise ValueError("Score this thread before drafting.")

    previous = ""
    if existing is not None and note.strip() and existing.ai_mode == "real":
        previous = (existing.edited_text or "").strip() or existing.draft_text
    text, ai_mode, checks = write_reply(db, cid, find, opp, note=note, previous=previous, prefer_real=prefer_real, runner=runner)
    flags = sorted({v["code"] for v in checks["violations"]})

    if existing is None:
        draft = engine.save_draft(opp, kind="reply", text=text, ai_mode=ai_mode, checks_passed=checks)
        item = engine.push_to_inbox(
            opp,
            draft,
            assignee=assignee,
            priority=3 if opp.score >= 9 else 5,
            channel_label=(find.raw_json or {}).get("community") or platform_label(find.platform),
            safety_flags=flags,
            workflow_name=WORKFLOW,
            auto_dispatch_if_earned=False,  # L1: a human always posts community replies
            task_key=TASK_KEY,
        )
        item.automation_level = "L1"
        db.flush()
        return item

    # Redraft: new version on the same Draft + Inbox item; the old text stays in versions_json.
    draft = db.get(DraftRecord, existing.draft_id) if existing.draft_id else None
    if draft is None:
        draft = engine.save_draft(opp, kind="reply", text=text, ai_mode=ai_mode, checks_passed=checks)
        existing.draft_id = draft.id
    else:
        draft.text = text
        draft.versions_json = [*list(draft.versions_json or []), text][-10:]
        draft.ai_mode = ai_mode
        draft.checks_passed_json = checks
        if opp.status in ("rejected", "qualified"):
            validate_transition(opp.status, "drafted")
            opp.status = "drafted"
    if opp.status in ("drafted", "rejected"):
        validate_transition(opp.status, "in_inbox")
        opp.status = "in_inbox"
    existing.draft_text = text
    existing.edited_text = ""
    existing.ai_mode = ai_mode
    # New text has not been reviewed, so any earlier approval no longer applies to it.
    existing.decision = existing.decision if existing.decision == "sent" else "pending"
    existing.violations_json = checks["violations"]
    existing.safety_flags_json = flags
    existing.confidence = round(float(checks["confidence"]), 3)
    existing.automation_level = "L1"
    db.flush()
    return existing


# ---------------------------------------------------------------- copy + mark posted


def _final_text(item: InboxItemRecord) -> str:
    return (item.edited_text or "").strip() or (item.draft_text or "")


def _item_and_parts(db: Session, client_id: str, inbox_id: int) -> tuple[InboxItemRecord, OpportunityRecord, FindRecord]:
    item = verify_client_record(db, InboxItemRecord, inbox_id, client_id)
    if item is None or (item.pillar or "") != PILLAR:
        raise KeyError(f"Reply {inbox_id} not found for this client")
    if item.opportunity_id is None:
        raise KeyError(f"Reply {inbox_id} is not linked to a thread")
    opp, find = _load(db, client_id, item.opportunity_id)
    return item, opp, find


def save_edit(db: Session, client_id: str, inbox_id: int, text: str, editor: str = "operator") -> InboxItemRecord:
    """Save a human edit (kept as a before/after pair for learning) and re-run validators."""
    item, _opp, find = _item_and_parts(db, client_id, inbox_id)
    clean = clean_copy(text)
    if not clean:
        raise ValueError("The reply cannot be empty.")
    try:
        from core.workflow.accuracy import record_edit_pair

        record_edit_pair(db, item, before=item.draft_text, after=clean, editor=editor)
    except Exception:  # noqa: BLE001
        pass
    item.edited_text = clean
    check = validate_reply(client_id=client_id, text=clean, platform=find.platform, title=find.title, body=find.body, db=db)
    item.violations_json = check.violations
    item.safety_flags_json = sorted({v["code"] for v in check.violations})
    db.flush()
    return item


def copy_payload(db: Session, client_id: str, inbox_id: int, *, copied_by: str = "", record: bool = True) -> dict[str, Any]:
    item, opp, find = _item_and_parts(db, client_id, inbox_id)
    text = _final_text(item)
    check = validate_reply(client_id=client_id, text=text, platform=find.platform, title=find.title, body=find.body, db=db, run_fact_check=False)
    stopped_reason = ""
    try:
        from core.workflow.accuracy import is_sending_stopped, is_workflow_paused

        if is_sending_stopped(db):
            stopped_reason = "Stop all sending is on. Do not post until it is turned off."
        elif is_workflow_paused(db, client_id, WORKFLOW):
            stopped_reason = "Communities is paused. Do not post until it is resumed."
    except Exception:  # noqa: BLE001
        pass
    if record:
        res = dict(item.publish_result_json or {})
        res["copied_at"] = iso(utcnow())
        res["copied_by"] = copied_by
        item.publish_result_json = res
        db.flush()
    plat = find.platform
    return {
        "inbox_id": item.id,
        "opportunity_id": opp.id,
        "reply_text": text,
        "thread_url": find.url,
        "open_label": f"Open thread on {platform_label(plat)}" if find.url else "No link (pasted text)",
        "platform": plat,
        "platform_label": platform_label(plat),
        "community": (find.raw_json or {}).get("community", ""),
        "title": find.title,
        "posting_steps": POSTING_STEPS.get(plat, DEFAULT_STEPS),
        "word_count": check.word_count,
        "char_count": len(text),
        "violations": check.violations,
        "warnings": check.warnings,
        "ready": check.passed and not stopped_reason,
        "sending_stopped": bool(stopped_reason),
        "stopped_reason": stopped_reason,
        "send_mode": "manual",
        "origin": find.origin,
        "ai_mode": item.ai_mode,
    }


def validate_live_url(live_url: str, thread_platform: str, thread_url: str) -> tuple[str, list[str]]:
    """Return (clean_url, warnings). Raises ValueError when the link clearly is not the posted comment."""
    url = (live_url or "").strip()
    if not re.match(r"^https?://", url, re.IGNORECASE):
        raise ValueError("Paste the full link to your live comment (it starts with https://).")
    canon = canonicalize(url)
    warnings: list[str] = []
    if thread_platform not in ("web", "manual", "news") and canon.platform != thread_platform:
        raise ValueError(f"That link is on {canon.platform_label}, but the thread is on {platform_label(thread_platform)}. Paste the link to your comment there.")
    if thread_url and url.rstrip("/") == thread_url.rstrip("/"):
        if thread_platform in ("reddit", "hackernews", "stackoverflow"):
            raise ValueError("That is the thread link. Paste the link to your own comment (use the comment's share or timestamp link).")
        warnings.append("This looks like the thread link, not your comment link. Replies can still be tracked, but less precisely.")
    return url, warnings


def mark_posted(
    db: Session,
    client_id: str,
    inbox_id: int,
    live_url: str,
    *,
    posted_by: str = "operator",
    final_text: str = "",
    now: Any = None,
) -> dict[str, Any]:
    """Human posted the reply: record a manual Send with the live comment URL and start the reply tracker."""
    cid = require_client_id(client_id)
    item, opp, find = _item_and_parts(db, cid, inbox_id)
    url, warnings = validate_live_url(live_url, find.platform, find.url)

    prior = db.scalars(
        scoped_select(SendRecord, cid, SendRecord.inbox_item_id == item.id, SendRecord.live_url != "").order_by(SendRecord.id.desc())
    ).first()
    if prior is not None:
        if prior.live_url == url:
            return {"send_id": prior.id, "status": opp.status, "duplicate": True, "warnings": ["Already marked as posted with this link."]}
        raise ValueError("This reply is already marked as posted with a different link.")

    if final_text.strip() and final_text.strip() != _final_text(item):
        save_edit(db, cid, item.id, final_text, editor=posted_by)

    engine = WorkflowEngine(db, cid)
    send = engine.record_send(opp, channel=find.platform, send_mode="manual", inbox_item=item, live_url=url)
    send.idempotency_key = f"communities:{item.id}:manual"
    item.reviewed_by = posted_by or item.reviewed_by
    item.decided_at = item.decided_at or utcnow()
    res = dict(item.publish_result_json or {})
    res.update({"posted_by": posted_by, "live_url": url, "thread_url": find.url, "posted_at": iso(utcnow())})
    item.publish_result_json = res

    posted_at = now or utcnow()
    tracker = OutcomeRecord(
        client_id=cid,
        send_id=send.id,
        opportunity_id=opp.id,
        replied=False,
        metadata_json={
            "kind": "community_tracker",
            "inbox_id": item.id,
            "thread_url": find.url,
            "comment_url": url,
            "platform": find.platform,
            "posted_by": posted_by,
            "posted_at": iso(posted_at),
            "due": {"24h": iso(posted_at + timedelta(hours=24)), "72h": iso(posted_at + timedelta(hours=72))},
            "checks": [],
            "baseline": None,
            "new_replies": [],
            "deal_id": None,
        },
    )
    db.add(tracker)
    db.flush()
    return {"send_id": send.id, "status": opp.status, "send_mode": "manual", "live_url": url, "tracker_id": tracker.id, "duplicate": False, "warnings": warnings}


def skip_reply(db: Session, client_id: str, inbox_id: int, reason: str = "Skipped", by: str = "operator") -> InboxItemRecord:
    item, opp, _find = _item_and_parts(db, client_id, inbox_id)
    if opp.status in ("sent", "replied", "won", "lost"):
        raise ValueError("Already posted; it cannot be skipped.")
    validate_transition(opp.status, "rejected")
    opp.status = "rejected"
    item.decision = "rejected"
    item.reason = reason[:500]
    item.reviewed_by = by
    item.decided_at = utcnow()
    db.flush()
    return item


def approve_reply(db: Session, client_id: str, inbox_id: int, by: str = "operator") -> InboxItemRecord:
    """Human approved the text (dashboard or Telegram). Status moves to approved; posting is still manual."""
    item, opp, _find = _item_and_parts(db, client_id, inbox_id)
    if opp.status in ("approved", "handed_off", "sent", "replied", "won", "lost"):
        return item
    validate_transition(opp.status, "approved")
    opp.status = "approved"
    item.decision = "approved"
    item.reviewed_by = by
    item.decided_at = utcnow()
    db.flush()
    return item
