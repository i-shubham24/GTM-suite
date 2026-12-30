"""Hard validators (Section D.3): plain-code checks every draft passes before it can be sent.

Never AI. Each check returns a list of violations ``{"code", "message"}``; a draft passes only when
the list is empty. Violations are stored on the Inbox item and shown to the reviewer.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from core.db.models import EntityRecord, InboxItemRecord, QASetting, SendRecord, SuppressionEntry
from core.knowledge_base import KnowledgeBase, is_placeholder_text
from core.models.scope import require_client_id

# Word limits per draft kind (Section 1.6 / helper prompts). None = no limit.
WORD_LIMITS: dict[str, int | None] = {
    "bid": 180,
    "email": 110,
    "community_reply": 180,
    "inbound_reply": 120,
    "script": None,
    "profile": None,
    "checklist": None,
}

# Daily send caps per channel (per client); other channels use the client's QASetting.daily_post_cap.
DAILY_SEND_CAPS: dict[str, int] = {"email": 50, "gmail": 50, "linkedin": 20, "telegram": 200, "whatsapp": 40}

PLACEHOLDER_PATTERNS: tuple[str, ...] = ("[customize", "[replace", "[insert", "example.com", "{{", "lorem ipsum", "[your ", "[company")
UNVERIFIED_CLAIMS: tuple[str, ...] = ("guarantee", "guaranteed", "no risk", "risk-free", "#1", "number one", "best in the world")
DISCOUNT_WORDS: tuple[str, ...] = ("discount", "% off", "percent off", "coupon", "promo code", "special offer", "free trial")
LINK_REQUEST_CUES: tuple[str, ...] = ("link", "website", "portfolio", "url", "share your", "send me", "where can i see")

_CURRENCY_RE = re.compile(
    r"([$€£₹]\s?\d[\d,]*(?:\.\d+)?\s?[km]?)|(\b\d[\d,]*(?:\.\d+)?\s?(?:usd|eur|gbp|inr|aud|cad|dollars|rupees|euros|pounds)\b)|(\b(?:usd|inr|eur|gbp|rs\.?)\s?\d[\d,]*)",
    re.I,
)
_PRICE_WORD_RE = re.compile(r"\b(?:per hour|per month|/hr|/hour|/month|hourly rate|flat fee|costs? (?:just|only)?\s?\d)", re.I)
_MONTHS = "jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec|january|february|march|april|june|july|august|september|october|november|december"
_DATE_RE = re.compile(
    rf"(\b\d{{4}}-\d{{2}}-\d{{2}}\b)|(\b\d{{1,2}}/\d{{1,2}}(?:/\d{{2,4}})?\b)|(\b(?:{_MONTHS})\.?\s+\d{{1,2}}(?:st|nd|rd|th)?\b)|(\b\d{{1,2}}(?:st|nd|rd|th)?\s+(?:{_MONTHS})\b)"
    r"|(\b(?:by|on|this|next|until|before)\s+(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday|tomorrow|tonight|end of (?:day|week|month))\b)",
    re.I,
)
_URL_RE = re.compile(r"(https?://[^\s)>\]]+)|(\bwww\.[^\s)>\]]+)|(\b[a-z0-9-]+\.(?:com|io|co|ai|net|org|dev|app|in|uk|me)(?:/[^\s)]*)?\b)", re.I)
_NUMBER_RE = re.compile(r"(?<![\w.])(\d+(?:[.,]\d+)?)(\s?(?:%|x|s|ms|k|m|h|hrs|hours|days|weeks|months|min|mins|minutes|sec|seconds)\b|%)?", re.I)
_STOPWORDS = frozenset(
    "about above after again their there these those which while would could should where when what with from into your have this that them they were been being than then also just only very more most some such each other over under hello thanks team company".split()
)


@dataclass
class ValidationResult:
    passed: bool
    violations: list[dict[str, str]] = field(default_factory=list)
    checked: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {"passed": self.passed, "violations": self.violations, "checked": self.checked}


def limit_key(kind: str, pillar: str = "") -> str:
    k = (kind or "").lower()
    if k == "reply":
        return "inbound_reply" if (pillar or "").lower() == "inbound" else "community_reply"
    return k


def word_count(text: str) -> int:
    return len(re.findall(r"\S+", text or ""))


def extract_links(text: str) -> list[str]:
    out: list[str] = []
    for m in _URL_RE.finditer(text or ""):
        val = next(g for g in m.groups() if g)
        out.append(val.rstrip(".,;:!?"))
    return out


def extract_numbers(text: str) -> list[str]:
    """Numbers that make a factual claim (single digits without a unit are ignored, e.g. list markers)."""
    found: list[str] = []
    for m in _NUMBER_RE.finditer(text or ""):
        core, unit = m.group(1), (m.group(2) or "").strip()
        norm = core.replace(",", "")
        if len(norm) == 1 and not unit:
            continue
        found.append(norm)
    return found


def ungrounded_numbers(text: str, grounding: str) -> list[str]:
    """Numbers in the draft that appear nowhere in the profile facts or the source item."""
    allowed = {n.replace(",", "") for n in extract_numbers(grounding)}
    allowed |= {m.group(1).replace(",", "") for m in _NUMBER_RE.finditer(grounding or "")}
    return sorted({n for n in extract_numbers(text) if n not in allowed})


def _profile_context(client_id: str) -> dict[str, Any]:
    kb = KnowledgeBase()
    try:
        p = kb.get_entity(client_id)
    except KeyError:
        return {"facts": "", "banned": [], "links": set(), "link_policy": "no_unsolicited_links", "others": []}
    others: list[str] = []
    for e in kb.list_entities():
        if e.id == client_id:
            continue
        for name in (e.name, e.product_name, e.parent_entity):
            clean = re.sub(r"\(.*?\)", "", name or "").strip()
            if len(clean) >= 4 and clean.lower() not in (p.name.lower(), p.product_name.lower(), p.parent_entity.lower()):
                others.append(clean)
    links = {u.lower().rstrip("/") for u in (kb.safe_url(p.website_url), kb.safe_url(p.portfolio_url), kb.safe_url(p.calendar_url)) if u}
    return {
        "facts": kb.grounding_text(client_id),
        "banned": list(p.brand_voice.banned_phrases),
        "links": links,
        "link_policy": p.brand_voice.link_policy,
        "others": sorted(set(others)),
    }


def _link_allowed(link: str, allowed: set[str]) -> bool:
    low = link.lower().rstrip("/")
    bare = re.sub(r"^https?://", "", low).removeprefix("www.")
    for a in allowed:
        a_bare = re.sub(r"^https?://", "", a).removeprefix("www.")
        if bare == a_bare or bare.startswith(a_bare + "/") or a_bare.startswith(bare):
            return True
    return False


def validate_text(
    *,
    client_id: str,
    text: str,
    kind: str,
    pillar: str = "",
    source_text: str = "",
    extra_banned: list[str] | None = None,
) -> ValidationResult:
    """Content-only checks (no database): limits, phrases, money, dates, links, placeholders, facts, client."""
    cid = require_client_id(client_id)
    ctx = _profile_context(cid)
    body = text or ""
    scan = body.replace("24/7", " ")  # common phrase, not a date or a numeric claim
    low = body.lower()
    src_low = (source_text or "").lower()
    facts = ctx["facts"]
    lk = limit_key(kind, pillar)
    v: list[dict[str, str]] = []
    checked: list[str] = []

    def add(code: str, message: str) -> None:
        v.append({"code": code, "message": message})

    checked.append("human_handoff")
    if body.strip().startswith("[HUMAN HANDOFF REQUIRED]"):
        add("human_handoff", "This item needs a person to write the reply; nothing can be sent automatically.")

    checked.append("word_limit")
    limit = WORD_LIMITS.get(lk)
    wc = word_count(body)
    if limit is not None and wc > limit:
        add("word_limit", f"{wc} words; the limit for this draft type is {limit}.")

    checked.append("banned_phrase")
    for phrase in [*ctx["banned"], *(extra_banned or [])]:
        if phrase and phrase.lower() in low:
            add("banned_phrase", f"Uses a banned phrase: '{phrase}'.")

    checked.append("em_dash")
    if "\u2014" in body or "\u2013" in body:
        add("em_dash", "Contains an em or en dash; use a comma or a period.")

    checked.append("price")
    for m in _CURRENCY_RE.finditer(body):
        tok = m.group(0).strip().lower()
        if tok not in facts:
            add("price", f"Mentions a price or amount not in the Business Profile ('{m.group(0).strip()}').")
    for m in _PRICE_WORD_RE.finditer(body):
        if m.group(0).lower() not in facts:
            add("price", f"Mentions pricing terms not in the Business Profile ('{m.group(0)}').")

    checked.append("discount")
    for word in DISCOUNT_WORDS:
        if word in low and word not in facts:
            add("discount", f"Offers a discount or promotion not in the Business Profile ('{word}').")

    checked.append("date")
    for m in _DATE_RE.finditer(scan):
        tok = m.group(0).lower()
        if tok not in facts and tok not in src_low:
            add("date", f"Mentions a date or deadline not in the Business Profile or the source ('{m.group(0)}').")

    checked.append("placeholder")
    for pat in PLACEHOLDER_PATTERNS:
        if pat in low:
            add("placeholder", f"Contains placeholder text ('{pat}').")
            break

    checked.append("link_policy")
    links = extract_links(body)
    if links:
        if lk == "email":
            add("link_policy", "First outreach emails must not contain links.")
        elif lk == "community_reply" and (ctx["link_policy"] == "no_unsolicited_links") and not any(c in src_low for c in LINK_REQUEST_CUES):
            add("link_policy", "Community replies may not include links unless the thread asks for one.")
        for link in links:
            if is_placeholder_text(link):
                continue  # already reported as placeholder
            if not _link_allowed(link, ctx["links"]):
                add("link_policy", f"Link is not from the Business Profile: {link}")

    checked.append("unverified_claim")
    for claim in UNVERIFIED_CLAIMS:
        if claim in low and claim not in facts:
            add("unverified_claim", f"Makes a claim not in the Business Profile ('{claim}').")

    checked.append("ungrounded_fact")
    missing = ungrounded_numbers(scan, f"{facts}\n{source_text or ''}")
    if missing:
        add("ungrounded_fact", f"Numbers not found in the Business Profile or source: {', '.join(missing[:6])}.")

    checked.append("personal_fact")
    if lk == "email":
        src_words = {w for w in re.findall(r"[a-z][a-z0-9-]{4,}", src_low) if w not in _STOPWORDS}
        draft_words = set(re.findall(r"[a-z][a-z0-9-]{4,}", low))
        if not (src_words & draft_words):
            add("personal_fact", "Outreach email has no personal fact taken from the prospect's details.")

    checked.append("correct_client")
    for other in ctx["others"]:
        if re.search(rf"\b{re.escape(other.lower())}\b", low):
            add("correct_client", f"Mentions another client's name ('{other}').")

    return ValidationResult(passed=not v, violations=v, checked=checked)


def _channel_cap(db: Session, client_id: str, channel: str) -> int:
    if channel in DAILY_SEND_CAPS:
        return DAILY_SEND_CAPS[channel]
    cfg = db.get(QASetting, client_id)
    return int(cfg.daily_post_cap) if cfg is not None else 5


def validate_delivery(
    db: Session,
    *,
    client_id: str,
    text: str,
    channel: str,
    recipient_email: str = "",
    inbox_item_id: int | None = None,
) -> ValidationResult:
    """Database checks before a send: duplicate text, suppression list, daily cap per channel."""
    cid = require_client_id(client_id)
    v: list[dict[str, str]] = []
    checked = ["duplicate", "suppression", "daily_cap"]
    clean_text = (text or "").strip()

    if clean_text:
        sent_items = db.scalars(
            select(InboxItemRecord).where(
                InboxItemRecord.client_id == cid,
                InboxItemRecord.decision.in_(("sent", "handed_off")),
                InboxItemRecord.id != (inbox_item_id or -1),
            )
        ).all()
        for other in sent_items:
            other_text = ((other.edited_text or "").strip() or (other.draft_text or "").strip())
            if other_text == clean_text:
                v.append({"code": "duplicate", "message": f"The same text already went out (Inbox item {other.id})."})
                break

    email = (recipient_email or "").strip().lower()
    if email and "@" in email:
        sup = db.scalars(
            select(SuppressionEntry).where(SuppressionEntry.client_id == cid, SuppressionEntry.email == email)
        ).first()
        if sup is not None:
            v.append({"code": "suppression", "message": f"{email} is on the do-not-contact list ({sup.reason})."})

    chan = (channel or "").lower()
    if chan:
        day_start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
        sent_today = int(
            db.scalar(
                select(func.count(SendRecord.id)).where(
                    SendRecord.client_id == cid,
                    SendRecord.channel == chan,
                    SendRecord.send_mode.in_(("api", "practice")),
                    SendRecord.error == "",
                    SendRecord.sent_at >= day_start,
                )
            )
            or 0
        )
        cap = _channel_cap(db, cid, chan)
        if sent_today >= cap:
            v.append({"code": "daily_cap", "message": f"Daily cap reached for {chan} ({sent_today}/{cap})."})

    return ValidationResult(passed=not v, violations=v, checked=checked)


def validate_draft(
    db: Session,
    *,
    client_id: str,
    text: str,
    kind: str,
    pillar: str = "",
    channel: str = "",
    source_text: str = "",
    recipient_email: str = "",
    inbox_item_id: int | None = None,
    check_delivery: bool = True,
) -> ValidationResult:
    """All hard validators for one draft. Pass ``check_delivery=False`` for content-only checks."""
    cid = require_client_id(client_id)
    ent = db.get(EntityRecord, cid)
    extra = list((ent.reply_rules_json or {}).get("banned_phrases", [])) if ent else []
    res = validate_text(client_id=cid, text=text, kind=kind, pillar=pillar, source_text=source_text, extra_banned=extra)
    if check_delivery:
        d = validate_delivery(
            db, client_id=cid, text=text, channel=channel, recipient_email=recipient_email, inbox_item_id=inbox_item_id
        )
        res = ValidationResult(passed=res.passed and d.passed, violations=res.violations + d.violations, checked=res.checked + d.checked)
    return res
