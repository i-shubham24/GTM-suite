"""Backwards-compatible facade over the unified single Inbox service."""

from core.workflow.inbox_service import (
    approve_inbox_item as approve_item,
    create_manual_inbox_item,
    get_inbox_counts,
    get_platform_safety_snapshot,
    list_inbox_items as list_approvals,
    reject_inbox_item as reject_item,
    reopen_inbox_item as reopen_item,
    to_ui_item_dict,
    update_inbox_draft as update_draft,
)

__all__ = [
    "approve_item",
    "create_manual_inbox_item",
    "get_inbox_counts",
    "get_platform_safety_snapshot",
    "list_approvals",
    "reject_item",
    "reopen_item",
    "to_ui_item_dict",
    "update_draft",
]
