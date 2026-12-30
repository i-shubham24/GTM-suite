"""Personal Today lists per teammate / role (Section B): max 15 items, ordered by priority then due time."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import desc
from sqlalchemy.orm import Session

from core.db.models import InboundLead, InboxItemRecord, UserAccount
from core.models.scope import require_client_id, scoped_select
from core.team.service import ROLE_LABELS, TEAM_ROLES, get_teammate, list_teammates, owner_for_item, role_for_item

MAX_ITEMS = 15


def _iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    return (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).isoformat()


def _sort_key(task: dict[str, Any]) -> tuple[int, str]:
    return (-int(task.get("priority", 5)), task.get("due_at") or "9999")


def personal_today(
    db: Session,
    client_id: str,
    *,
    user_id: int | None = None,
    role: str | None = None,
    max_items: int = MAX_ITEMS,
) -> dict[str, Any]:
    """Today list for one person (user_id) or one role. With neither, the whole team's list."""
    cid = require_client_id(client_id)
    user: UserAccount | None = get_teammate(db, cid, user_id) if user_id else None
    want_role = (user.team_role if user else (role or "")).strip()
    if want_role and want_role not in TEAM_ROLES:
        raise ValueError(f"Role must be one of: {', '.join(TEAM_ROLES)}")

    def mine(owner: UserAccount | None, item_role: str) -> bool:
        if user is not None:
            return owner is not None and owner.id == user.id
        if want_role:
            return item_role == want_role
        return True

    tasks: list[dict[str, Any]] = []
    pending = db.scalars(
        scoped_select(InboxItemRecord, cid, InboxItemRecord.decision == "pending")
        .order_by(desc(InboxItemRecord.priority), desc(InboxItemRecord.intent_score), desc(InboxItemRecord.id))
        .limit(200)
    ).all()
    for item in pending:
        owner = owner_for_item(db, item)
        if not mine(owner, role_for_item(item)):
            continue
        tier1 = "tier_1" in set(item.safety_flags_json or [])
        tasks.append({
            "id": f"inbox-{item.id}",
            "title": f"Approve ({item.platform}): {item.title[:90]}",
            "pillar": item.pillar,
            "origin": item.origin,
            "score": item.intent_score,
            "priority": 10 if tier1 else int(item.priority or 5),
            "due_at": _iso(item.due_at),
            "owner_id": owner.id if owner else None,
            "owner_name": owner.name if owner else "",
            "overdue": False,
            "action_label": "Open Inbox",
            "target_tab": "inbox",
        })

    leads = db.scalars(
        scoped_select(InboundLead, cid, InboundLead.status.in_(("new", "waiting")), InboundLead.human_reply_at.is_(None))
        .order_by(desc(InboundLead.id))
        .limit(100)
    ).all()
    for lead in leads:
        owner = get_teammate(db, cid, lead.owner_user_id) if lead.owner_user_id else None
        if not mine(owner, "ops_inbound" if lead.tier != 1 else "founder"):
            continue
        tasks.append({
            "id": f"lead-{lead.id}",
            "title": f"{'Reply window missed: ' if lead.breached else 'Reply to lead: '}{lead.contact_name or lead.contact_email} ({lead.company or 'no company'})",
            "pillar": "inbound",
            "origin": lead.origin,
            "score": 10 if lead.tier == 1 else 7,
            "priority": 10 if (lead.breached or lead.tier == 1) else 8,
            "due_at": _iso(lead.received_at),
            "owner_id": owner.id if owner else None,
            "owner_name": owner.name if owner else "",
            "overdue": bool(lead.breached),
            "action_label": "Open Inbound",
            "target_tab": "inbound",
        })

    tasks.sort(key=_sort_key)
    return {
        "entity_id": cid,
        "user_id": user.id if user else None,
        "user_name": user.name if user else "",
        "role": want_role,
        "role_label": ROLE_LABELS.get(want_role, "Whole team"),
        "count": min(len(tasks), max_items),
        "total_waiting": len(tasks),
        "tasks": tasks[:max_items],
        "people": [{"id": u.id, "name": u.name, "team_role": u.team_role} for u in list_teammates(db, cid)],
    }
