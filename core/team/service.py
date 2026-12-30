"""The 5 teammates (Section B) stored in the existing ``users`` table, plus owner routing.

A teammate row has ``team_role`` set. ``client_id`` empty means the person works in every workspace;
``mailbox_client_id`` says which workspace their Gmail mailbox feeds.
"""

from __future__ import annotations

import re
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from core.db.models import InboxItemRecord, UserAccount
from core.models.scope import require_client_id

TEAM_ROLES: tuple[str, ...] = ("founder", "sales", "freelance", "content_communities", "ops_inbound")
ROLE_LABELS: dict[str, str] = {
    "founder": "Founder / Lead",
    "sales": "Sales (Outbound + calls)",
    "freelance": "Freelance platforms",
    "content_communities": "Content & Communities",
    "ops_inbound": "Ops & Inbound",
}
# Which role owns a pillar's items by default (Section B).
PILLAR_ROLE: dict[str, str] = {
    "jobs": "freelance",
    "content": "content_communities",
    "communities": "content_communities",
    "outbound": "sales",
    "inbound": "ops_inbound",
    "tenders": "ops_inbound",
    "offline": "ops_inbound",
}
# Backup chain when the owner misses a reply window.
DEFAULT_BACKUP_ROLE: dict[str, str] = {
    "ops_inbound": "sales",
    "sales": "founder",
    "freelance": "founder",
    "content_communities": "ops_inbound",
    "founder": "ops_inbound",
}
ASSIGNEE_ALIASES: dict[str, str] = {
    "founder": "founder",
    "lead": "founder",
    "sales": "sales",
    "freelance": "freelance",
    "content": "content_communities",
    "content_communities": "content_communities",
    "communities": "content_communities",
    "ops": "ops_inbound",
    "ops_inbound": "ops_inbound",
    "inbound": "ops_inbound",
}

PRACTICE_TEAM: list[dict[str, str]] = [
    {"name": "Asha (Founder)", "email": "asha@humblesolutions.test", "team_role": "founder", "telegram_chat_id": "900001", "telegram_user_id": "900001"},
    {"name": "Ravi (Sales)", "email": "ravi@humblesolutions.test", "team_role": "sales", "telegram_chat_id": "900002", "telegram_user_id": "900002"},
    {"name": "Meera (Freelance)", "email": "meera@humblesolutions.test", "team_role": "freelance", "telegram_chat_id": "900003", "telegram_user_id": "900003"},
    {"name": "Kabir (Content)", "email": "kabir@humblesolutions.test", "team_role": "content_communities", "telegram_chat_id": "900004", "telegram_user_id": "900004"},
    {"name": "Nisha (Ops & Inbound)", "email": "nisha@humblesolutions.test", "team_role": "ops_inbound", "telegram_chat_id": "900005", "telegram_user_id": "900005"},
]

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def safe_zone(name: str | None) -> ZoneInfo:
    try:
        return ZoneInfo((name or "").strip() or "Asia/Kolkata")
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


def teammate_dict(u: UserAccount) -> dict[str, Any]:
    return {
        "id": u.id,
        "name": u.name,
        "email": u.email,
        "role": u.role,
        "team_role": u.team_role or "",
        "team_role_label": ROLE_LABELS.get(u.team_role or "", ""),
        "client_id": u.client_id,
        "active": bool(u.active),
        "telegram_chat_id": u.telegram_chat_id or "",
        "telegram_user_id": u.telegram_user_id or "",
        "gmail_address": u.gmail_address or "",
        "gmail_query": u.gmail_query or "",
        "gmail_label": u.gmail_label or "GTM/Processed",
        "gmail_token_file_set": bool((u.gmail_token_file or "").strip()),
        "mailbox_client_id": u.mailbox_client_id or "",
        "timezone": u.timezone or "Asia/Kolkata",
        "backup_user_id": u.backup_user_id,
    }


def list_teammates(db: Session, client_id: str, *, include_inactive: bool = False) -> list[UserAccount]:
    """Teammates who work in this workspace (client_id matches or is empty)."""
    cid = require_client_id(client_id)
    stmt = select(UserAccount).where(
        UserAccount.team_role != "",
        or_(UserAccount.client_id.is_(None), UserAccount.client_id == cid),
    )
    if not include_inactive:
        stmt = stmt.where(UserAccount.active.is_(True))
    return list(db.scalars(stmt.order_by(UserAccount.id)).all())


def get_teammate(db: Session, client_id: str, user_id: int) -> UserAccount | None:
    for u in list_teammates(db, client_id, include_inactive=True):
        if u.id == user_id:
            return u
    return None


def teammate_for_role(db: Session, client_id: str, role: str) -> UserAccount | None:
    for u in list_teammates(db, client_id):
        if u.team_role == role:
            return u
    return None


def _validate(fields: dict[str, Any]) -> None:
    role = fields.get("team_role")
    if role is not None and role not in TEAM_ROLES:
        raise ValueError(f"Role must be one of: {', '.join(TEAM_ROLES)}")
    email = fields.get("email")
    if email is not None and not _EMAIL_RE.match(str(email).strip()):
        raise ValueError("Enter a valid email address.")
    gmail = str(fields.get("gmail_address") or "").strip()
    if gmail and not _EMAIL_RE.match(gmail):
        raise ValueError("Enter a valid Gmail address.")
    tz = fields.get("timezone")
    if tz:
        try:
            ZoneInfo(str(tz))
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError(f"Unknown time zone '{tz}'. Use a name like Asia/Kolkata.") from exc
    for key in ("telegram_chat_id", "telegram_user_id"):
        val = str(fields.get(key) or "").strip()
        if val and not re.fullmatch(r"-?\d{1,20}", val):
            raise ValueError(f"{key.replace('_', ' ').capitalize()} must be a number.")


EDITABLE = (
    "name", "email", "team_role", "client_id", "active", "telegram_chat_id", "telegram_user_id", "gmail_address",
    "gmail_query", "gmail_label", "gmail_token_file", "mailbox_client_id", "timezone", "backup_user_id",
)


def upsert_teammate(db: Session, *, user_id: int | None = None, **fields: Any) -> UserAccount:
    clean = {k: v for k, v in fields.items() if k in EDITABLE and v is not None}
    _validate(clean)
    if "email" in clean:
        clean["email"] = str(clean["email"]).strip().lower()
    if "gmail_address" in clean:
        clean["gmail_address"] = str(clean["gmail_address"]).strip().lower()
    if user_id is not None:
        row = db.get(UserAccount, user_id)
        if row is None:
            raise KeyError(f"Teammate {user_id} not found")
    else:
        if not clean.get("email") or not clean.get("team_role"):
            raise ValueError("Name, email and role are required.")
        row = db.scalars(select(UserAccount).where(UserAccount.email == clean["email"])).first()
        if row is None:
            row = UserAccount(email=clean["email"], name=str(clean.get("name") or ""), role="operator")
            db.add(row)
    for k, v in clean.items():
        if k == "client_id":
            v = str(v).strip() or None
        setattr(row, k, v)
    if row.team_role == "founder":
        row.role = "founder"
    db.flush()
    return row


def seed_practice_team(db: Session) -> list[UserAccount]:
    """Create the 5 sample teammates (idempotent). Their mailboxes read the practice Gmail fixtures."""
    out = []
    for spec in PRACTICE_TEAM:
        row = upsert_teammate(
            db,
            name=spec["name"],
            email=spec["email"],
            team_role=spec["team_role"],
            telegram_chat_id=spec["telegram_chat_id"],
            telegram_user_id=spec["telegram_user_id"],
            gmail_address=spec["email"],
            mailbox_client_id="humble_solutions",
            timezone="Asia/Kolkata",
        )
        out.append(row)
    by_role = {u.team_role: u for u in out}
    for u in out:
        if u.backup_user_id is None:
            backup = by_role.get(DEFAULT_BACKUP_ROLE.get(u.team_role, ""))
            u.backup_user_id = backup.id if backup is not None else None
    db.flush()
    return out


# ---------------------------------------------------------------- owner routing


def role_for_item(item: InboxItemRecord) -> str:
    flags = set(item.safety_flags_json or [])
    assignee = (item.assignee or "").strip().lower()
    if "tier_1" in flags:
        return "founder"
    if assignee in ASSIGNEE_ALIASES:
        return ASSIGNEE_ALIASES[assignee]
    return PILLAR_ROLE.get((item.pillar or "").lower(), "ops_inbound")


def owner_for_item(db: Session, item: InboxItemRecord) -> UserAccount | None:
    """The teammate who should approve this item: named assignee first, else the role that owns the pillar."""
    assignee = (item.assignee or "").strip().lower()
    team = list_teammates(db, item.client_id)
    for u in team:
        if assignee and assignee in (u.email.lower(), (u.name or "").lower(), str(u.id)):
            return u
    role = role_for_item(item)
    for u in team:
        if u.team_role == role:
            return u
    return next((u for u in team if u.team_role == "founder"), None)


def backup_for(db: Session, client_id: str, user: UserAccount | None) -> UserAccount | None:
    if user is None:
        return teammate_for_role(db, client_id, "founder")
    if user.backup_user_id:
        backup = get_teammate(db, client_id, int(user.backup_user_id))
        if backup is not None and backup.active and backup.id != user.id:
            return backup
    role = DEFAULT_BACKUP_ROLE.get(user.team_role or "", "founder")
    backup = teammate_for_role(db, client_id, role)
    return backup if backup is not None and backup.id != user.id else None


def teammate_by_chat(db: Session, chat_id: Any) -> UserAccount | None:
    cid = str(chat_id or "").strip()
    if not cid:
        return None
    return db.scalars(
        select(UserAccount).where(UserAccount.telegram_chat_id == cid, UserAccount.active.is_(True), UserAccount.team_role != "")
    ).first()


def own_domains(db: Session, client_id: str) -> set[str]:
    """Our own email domains (teammates, website) so they never count as the prospect side."""
    from core.db.models import EntityRecord
    from core.workflow.gates import PERSONAL_MAIL_DOMAINS

    out: set[str] = set()
    for u in list_teammates(db, client_id, include_inactive=True):
        for addr in (u.email, u.gmail_address):
            if addr and "@" in addr:
                dom = addr.rsplit("@", 1)[1].lower()
                if dom not in PERSONAL_MAIL_DOMAINS:
                    out.add(dom)
    ent = db.get(EntityRecord, require_client_id(client_id))
    for dom in ((ent.reply_rules_json or {}).get("own_domains", []) if ent else []):
        if str(dom).strip():
            out.add(str(dom).strip().lower().lstrip("@"))
    return out


def own_addresses(db: Session, client_id: str) -> set[str]:
    out: set[str] = set()
    for u in list_teammates(db, client_id, include_inactive=True):
        for addr in (u.email, u.gmail_address):
            if addr:
                out.add(addr.lower())
    return out
