"""Shared 7-step workflow state machine and client-scoped persistence across all GTM pillars."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from core.db.models import (
    AutoApproveRule,
    DraftRecord,
    FindRecord,
    InboxItemRecord,
    OpportunityRecord,
    OutcomeRecord,
    SendRecord,
)
from core.models.scope import require_client_id, scoped_select, verify_client_record
from core.workflow.pillars import normalize_pillar

STANDARD_STATUSES: tuple[str, ...] = (
    "found",
    "skipped",
    "qualified",
    "drafted",
    "in_inbox",
    "approved",
    "rejected",
    "handed_off",
    "sent",
    "replied",
    "won",
    "lost",
    "failed",
)

VALID_ORIGINS: tuple[str, ...] = ("live", "sample", "manual", "import")
VALID_AI_MODES: tuple[str, ...] = ("real", "practice", "none")
VALID_SEND_MODES: tuple[str, ...] = ("api", "manual", "practice", "not_sent")

ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "found": {"skipped", "qualified", "failed"},
    "skipped": {"qualified"},
    "qualified": {"drafted", "skipped", "rejected", "failed"},
    "drafted": {"in_inbox", "approved", "rejected", "failed"},
    "in_inbox": {"approved", "handed_off", "sent", "rejected", "failed"},
    "approved": {"handed_off", "sent", "failed", "rejected"},
    "rejected": {"in_inbox", "drafted"},
    "handed_off": {"sent", "in_inbox", "failed", "lost"},
    "sent": {"replied", "won", "lost", "failed"},
    "replied": {"won", "lost"},
    "won": set(),
    "lost": set(),
    "failed": {"found", "qualified", "drafted", "in_inbox", "approved", "handed_off"},
}


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def validate_transition(current_status: str, target_status: str) -> None:
    """Validate movement between standard workflow statuses."""
    if target_status not in STANDARD_STATUSES:
        raise ValueError(f"Unsupported workflow status: {target_status}")
    if current_status == target_status:
        return
    allowed = ALLOWED_TRANSITIONS.get(current_status, set())
    if target_status not in allowed:
        raise ValueError(f"Invalid workflow transition: {current_status} -> {target_status}")


class WorkflowEngine:
    """Client-isolated workflow orchestrator backed exclusively by shared core tables."""

    def __init__(self, db: Session, client_id: str) -> None:
        self.db = db
        self.client_id = require_client_id(client_id)

    def ingest_find(
        self,
        *,
        pillar: str,
        platform: str,
        external_id: str,
        url: str = "",
        title: str = "",
        body: str = "",
        origin: str = "sample",
        source_id: int | None = None,
        raw_json: dict[str, Any] | None = None,
    ) -> tuple[FindRecord, bool]:
        """Deduplicate and save a raw Find scoped strictly to self.client_id."""
        if origin not in VALID_ORIGINS:
            raise ValueError(f"Invalid origin '{origin}'; expected one of {VALID_ORIGINS}")
        canon = normalize_pillar(pillar)
        plat = platform.lower()

        existing = self.db.scalars(
            scoped_select(
                FindRecord,
                self.client_id,
                FindRecord.platform == plat,
                FindRecord.external_id == external_id,
            )
        ).first()
        if existing is not None:
            return existing, False

        row = FindRecord(
            client_id=self.client_id,
            source_id=source_id,
            pillar=canon,
            platform=plat,
            external_id=external_id,
            url=url,
            title=title[:510],
            body=body,
            origin=origin,
            raw_json=raw_json or {},
        )
        self.db.add(row)
        self.db.flush()
        return row, True

    def score_find(
        self,
        find: FindRecord,
        *,
        score: int,
        reasons: list[str],
        matched_service: str = "",
        region: str = "global",
        min_score: int = 7,
        tier: int = 2,
        tier_signals: list[str] | None = None,
        assigned_owner: str = "operator",
    ) -> OpportunityRecord:
        """Step 2 (CHECK): classify Find into qualified or skipped Opportunity with Tier metadata."""
        if verify_client_record(self.db, FindRecord, find.id, self.client_id) is None:
            raise PermissionError(f"Find {find.id} does not belong to client {self.client_id}")

        clamped = max(1, min(10, int(score)))
        status = "qualified" if clamped >= min_score else "skipped"

        existing = self.db.scalars(
            scoped_select(OpportunityRecord, self.client_id, OpportunityRecord.find_id == find.id)
        ).first()
        if existing is not None:
            existing.score = clamped
            existing.reasons_json = reasons
            existing.matched_service = matched_service
            existing.region = region
            existing.tier = tier
            existing.tier_signals_json = tier_signals or []
            existing.assigned_owner = assigned_owner
            validate_transition(existing.status, status)
            existing.status = status
            self.db.flush()
            return existing

        opp = OpportunityRecord(
            client_id=self.client_id,
            find_id=find.id,
            pillar=find.pillar,
            score=clamped,
            reasons_json=reasons,
            matched_service=matched_service,
            region=region,
            tier=tier,
            tier_signals_json=tier_signals or [],
            assigned_owner=assigned_owner,
            status=status,
        )
        self.db.add(opp)
        self.db.flush()
        return opp

    def save_draft(
        self,
        opp: OpportunityRecord,
        *,
        kind: str,
        text: str,
        ai_mode: str = "practice",
        checks_passed: dict[str, Any] | None = None,
    ) -> DraftRecord:
        """Step 3 (WRITE): attach a structured Draft and move Opportunity to `drafted`."""
        if verify_client_record(self.db, OpportunityRecord, opp.id, self.client_id) is None:
            raise PermissionError(f"Opportunity {opp.id} does not belong to client {self.client_id}")
        if ai_mode not in VALID_AI_MODES:
            raise ValueError(f"Invalid ai_mode '{ai_mode}'; expected one of {VALID_AI_MODES}")

        validate_transition(opp.status, "drafted")
        opp.status = "drafted"

        draft = DraftRecord(
            client_id=self.client_id,
            opportunity_id=opp.id,
            pillar=opp.pillar,
            kind=kind,
            text=text,
            versions_json=[text],
            ai_mode=ai_mode,
            checks_passed_json=checks_passed or {},
        )
        self.db.add(draft)
        self.db.flush()
        return draft

    def push_to_inbox(
        self,
        opp: OpportunityRecord,
        draft: DraftRecord,
        *,
        assignee: str = "operator",
        priority: int = 5,
        channel_label: str = "",
        source_ref: str = "",
        safety_flags: list[str] | None = None,
        matched_case_study_id: str = "",
        workflow_name: str = "",
        auto_dispatch_if_earned: bool = True,
    ) -> InboxItemRecord:
        """Step 4: place item in unified Inbox, checking AutoApproveRule if enabled & earned."""
        if verify_client_record(self.db, OpportunityRecord, opp.id, self.client_id) is None:
            raise PermissionError(f"Opportunity {opp.id} does not belong to client {self.client_id}")

        find = self.db.get(FindRecord, opp.find_id)
        if find is None:
            raise ValueError(f"Find {opp.find_id} missing")

        # Prevent duplicate Inbox items for the same Opportunity
        existing = self.db.scalars(
            scoped_select(InboxItemRecord, self.client_id, InboxItemRecord.opportunity_id == opp.id)
        ).first()
        if existing is not None:
            return existing

        validate_transition(opp.status, "in_inbox")
        opp.status = "in_inbox"

        warnings = list((draft.checks_passed_json or {}).get("warnings", []))
        flags = list(safety_flags or [])
        if warnings:
            flags.append("ai_warning_practice_fallback")

        inbox = InboxItemRecord(
            client_id=self.client_id,
            draft_id=draft.id,
            opportunity_id=opp.id,
            pillar=normalize_pillar(opp.pillar),
            source_ref=source_ref or f"{find.platform}:{find.external_id}",
            platform=find.platform,
            channel_label=channel_label or find.platform.title(),
            source_url=find.url,
            title=find.title[:510],
            context_preview=(find.body or "")[:500],
            draft_text=draft.text,
            matched_case_study_id=matched_case_study_id,
            intent_score=opp.score,
            safety_flags_json=flags,
            origin=find.origin,
            ai_mode=draft.ai_mode,
            send_mode="not_sent",
            assignee=assignee or opp.assigned_owner or "operator",
            priority=priority,
            decision="pending",
            publish_result_json={"warnings": warnings} if warnings else {},
        )
        self.db.add(inbox)
        self.db.flush()

        # Apply Phase 4 Auto-Approve rule ONLY when explicitly enabled AND earned (>= 90% over >= 20 items) & no warnings
        if auto_dispatch_if_earned and workflow_name and not warnings:
            rule = self.db.scalars(
                scoped_select(AutoApproveRule, self.client_id, AutoApproveRule.workflow == workflow_name)
            ).first()
            if (
                rule is not None
                and rule.enabled
                and rule.sample_size >= rule.min_sample_size
                and rule.measured_approval_rate >= rule.min_approval_rate
            ):
                from core.workflow.inbox_service import approve_inbox_item

                inbox = approve_inbox_item(
                    self.db,
                    inbox.id,
                    publish_now=True,
                    reviewed_by=f"auto_approve:{workflow_name}",
                )

        return inbox

    def decide_inbox_item(
        self,
        inbox: InboxItemRecord,
        *,
        decision: str,
        reason: str = "",
        edited_text: str = "",
    ) -> InboxItemRecord:
        if verify_client_record(self.db, InboxItemRecord, inbox.id, self.client_id) is None:
            raise PermissionError(f"Inbox item {inbox.id} does not belong to client {self.client_id}")
        if decision == "approved":
            from core.workflow.inbox_service import approve_inbox_item

            return approve_inbox_item(
                self.db,
                inbox.id,
                edited_text=edited_text or None,
                reviewer_notes=reason or None,
                publish_now=False,
            )
        if decision == "rejected":
            from core.workflow.inbox_service import reject_inbox_item

            return reject_inbox_item(self.db, inbox.id, reason=reason)
        raise ValueError("Decision must be 'approved' or 'rejected'")

    def record_send(
        self,
        opp: OpportunityRecord,
        *,
        channel: str,
        send_mode: str,
        inbox_item: InboxItemRecord | None = None,
        live_url: str = "",
        external_message_id: str = "",
        error: str = "",
    ) -> SendRecord:
        if verify_client_record(self.db, OpportunityRecord, opp.id, self.client_id) is None:
            raise PermissionError(f"Opportunity {opp.id} does not belong to client {self.client_id}")
        if send_mode not in VALID_SEND_MODES:
            raise ValueError(f"Invalid send_mode '{send_mode}'; expected one of {VALID_SEND_MODES}")

        if error:
            target = "failed"
        elif send_mode == "api" and (external_message_id or live_url):
            target = "sent"
        elif send_mode == "manual" and live_url.strip():
            target = "sent"
        else:
            target = "handed_off"

        validate_transition(opp.status, target)
        opp.status = target

        send = SendRecord(
            client_id=self.client_id,
            inbox_item_id=inbox_item.id if inbox_item else None,
            opportunity_id=opp.id,
            pillar=opp.pillar,
            channel=channel,
            send_mode=send_mode,
            live_url=live_url,
            external_message_id=external_message_id,
            error=error,
        )
        self.db.add(send)

        if inbox_item is not None:
            inbox_item.send_mode = send_mode
            inbox_item.decision = "sent" if target == "sent" else ("failed" if target == "failed" else "handed_off")
            if target == "sent":
                inbox_item.published_at = utcnow()
                if live_url.strip():
                    inbox_item.source_url = live_url.strip()

        self.db.flush()
        return send

    def record_outcome(
        self,
        opp: OpportunityRecord,
        *,
        send: SendRecord | None = None,
        replied: bool = False,
        views: int = 0,
        clicks: int = 0,
        call_booked: bool = False,
        won_value: float = 0.0,
        metadata: dict[str, Any] | None = None,
    ) -> OutcomeRecord:
        if verify_client_record(self.db, OpportunityRecord, opp.id, self.client_id) is None:
            raise PermissionError(f"Opportunity {opp.id} does not belong to client {self.client_id}")

        if won_value > 0 and opp.status in ("sent", "replied"):
            validate_transition(opp.status, "won")
            opp.status = "won"
        elif replied and opp.status == "sent":
            validate_transition(opp.status, "replied")
            opp.status = "replied"

        out = OutcomeRecord(
            client_id=self.client_id,
            send_id=send.id if send else None,
            opportunity_id=opp.id,
            replied=replied,
            views=views,
            clicks=clicks,
            call_booked=call_booked,
            won_value=won_value,
            metadata_json=metadata or {},
        )
        self.db.add(out)
        self.db.flush()
        return out
