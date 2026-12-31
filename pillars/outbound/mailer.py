"""Safe outbound email dispatcher (raw SMTP removed).

All outbound email sends route through ``core.workflow.inbox_service.approve_inbox_item``
and the configured ``instantly`` connector (Instantly v2 API or Practice stand-in).
Raw SMTP sending is permanently disabled.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from core.workflow.inbox_service import approve_inbox_item


def send_approved_outbound_email(
    db: Session,
    *,
    inbox_id: int,
    edited_text: str | None = None,
    reviewed_by: str = "operator",
    confirm_override: bool = False,
) -> dict[str, Any]:
    """Dispatch an approved outbound inbox item via inbox_service -> Instantly/Practice connector."""
    item = approve_inbox_item(
        db,
        inbox_id,
        edited_text=edited_text,
        publish_now=True,
        reviewed_by=reviewed_by,
        confirm_override=confirm_override,
    )
    res = dict(item.publish_result_json or {})
    return {
        "inbox_id": item.id,
        "decision": item.decision,
        "send_mode": item.send_mode,
        "detail": str(res.get("detail") or ""),
        "external_id": str(res.get("external_id") or ""),
        "duplicate_blocked": res.get("duplicate_blocked"),
    }


def send_raw_smtp(*_args: Any, **_kwargs: Any) -> None:
    """Deprecated raw SMTP entrypoint, disabled by Sprint 5 policy."""
    raise RuntimeError(
        "Raw SMTP sending is removed. Use outbound_flow.campaigns or inbox_service with the Instantly connector."
    )
