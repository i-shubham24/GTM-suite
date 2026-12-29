"""Shared 7-step workflow state machine and client-scoped persistence across all GTM pillars."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from core.db.models import (
    ApprovalItem,
    DraftRecord,
    FindRecord,
    InboxItemRecord,
    OpportunityRecord,
    OutcomeRecord,
    SendRecord,
)
from core.models.scope import require_client_id, scoped_select, verify_client_record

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
    "in_inbox": {"approved", "rejected", "failed"},
    "approved": {"handed_off", "sent", "failed", "rejected"},
    "rejected": {"in_inbox", "drafted"},
    "handed_off": {"sent", "failed", "lost"},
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
    """Client-isolated workflow orchestrator backed by shared core tables."""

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

        existing = self.db.scalars(
            scoped_select(
                FindRecord,
                self.client_id,
                FindRecord.platform == platform,
                FindRecord.external_id == external_id,
            )
        ).first()
        if existing is not None:
            return existing, False

        row = FindRecord(
            client_id=self.client_id,
            source_id=source_id,
            pillar=pillar,
            platform=platform,
            external_id=external_id,
            url=url,
            title=title,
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
    ) -> OpportunityRecord:
        """Step 2 (CHECK): classify Find into qualified or skipped Opportunity."""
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
        bridge_legacy_approval: bool = True,
        channel_label: str = "",
    ) -> InboxItemRecord:
        """Step 4 helper: move drafted item to `in_inbox` and optionally bridge into legacy ApprovalItem."""
        if verify_client_record(self.db, OpportunityRecord, opp.id, self.client_id) is None:
            raise PermissionError(f"Opportunity {opp.id} does not belong to client {self.client_id}")

        validate_transition(opp.status, "in_inbox")
        opp.status = "in_inbox"

        find = self.db.get(FindRecord, opp.find_id)
        approval_id: int | None = None
        if bridge_legacy_approval and find is not None:
            approval = ApprovalItem(
                pillar=opp.pillar,
                entity_id=self.client_id,
                source_ref=f"find:{find.id}",
                platform=find.platform,
                channel_label=channel_label or find.platform,
                source_url=find.url,
                title=find.title,
                context_preview=find.body[:400],
                draft_text=draft.text,
                matched_case_study_id="",
                intent_score=opp.score,
                safety_flags_json=[],
                status="pending",
                origin=find.origin,
                ai_mode=draft.ai_mode,
                send_mode="not_sent",
            )
            self.db.add(approval)
            self.db.flush()
            approval_id = approval.id

        inbox = InboxItemRecord(
            client_id=self.client_id,
            draft_id=draft.id,
            opportunity_id=opp.id,
            approval_queue_id=approval_id,
            pillar=opp.pillar,
            assignee=assignee,
            priority=priority,
            decision="pending",
        )
        self.db.add(inbox)
        self.db.flush()
        return inbox

    def decide_inbox_item(
        self,
        inbox: InboxItemRecord,
        *,
        decision: str,
        reason: str = "",
        edited_text: str = "",
    ) -> InboxItemRecord:
        """Step 4 (APPROVE/REJECT): record human decision and optional edit."""
        if verify_client_record(self.db, InboxItemRecord, inbox.id, self.client_id) is None:
            raise PermissionError(f"Inbox item {inbox.id} does not belong to client {self.client_id}")
        if decision not in ("approved", "rejected"):
            raise ValueError("Decision must be 'approved' or 'rejected'")

        opp = self.db.get(OpportunityRecord, inbox.opportunity_id)
        draft = self.db.get(DraftRecord, inbox.draft_id)
        if opp is None or draft is None:
            raise ValueError("Corrupt inbox item missing opportunity or draft")

        validate_transition(opp.status, decision)
        opp.status = decision
        inbox.decision = decision
        inbox.reason = reason
        inbox.decided_at = utcnow()

        if edited_text.strip():
            versions = list(draft.versions_json or [])
            versions.append(edited_text)
            draft.versions_json = versions
            draft.text = edited_text

        if inbox.approval_queue_id:
            legacy = self.db.get(ApprovalItem, inbox.approval_queue_id)
            if legacy is not None:
                legacy.status = "approved" if decision == "approved" else "rejected"
                legacy.reviewer_notes = reason
                legacy.reviewed_at = utcnow()
                if edited_text.strip():
                    legacy.edited_text = edited_text

        self.db.flush()
        return inbox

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
        """Step 5 (SEND): enforce Rule 1 — `sent` ONLY when API confirms or human supplies live_url."""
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
            # Practice sends and manual copy-only dispatch never claim `sent`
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

        if inbox_item and inbox_item.approval_queue_id:
            legacy = self.db.get(ApprovalItem, inbox_item.approval_queue_id)
            if legacy is not None:
                legacy.send_mode = "api" if send_mode == "api" else ("manual" if send_mode == "manual" else "not_sent")
                if target == "sent":
                    legacy.status = "published"
                    legacy.published_at = utcnow()
                elif target == "handed_off":
                    legacy.status = "handed_off" if send_mode == "manual" else "approved"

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
        """Step 6/7 (TRACK & LEARN): store post-send telemetry and update Opportunity status."""
        if verify_client_record(self.db, OpportunityRecord, opp.id, self.client_id) is None:
            raise PermissionError(f"Opportunity {opp.id} does not belong to client {self.client_id}")

        if won_value > 0:
            if opp.status in ("sent", "replied"):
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
