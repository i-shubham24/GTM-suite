"""Pillar 4 Outbound (Sprint 5): ICP -> Apollo -> Gate 1 dedup -> website facts -> email verification ->
lead_checker_companies -> email_writer sequence + call_prep brief -> campaign gates (template + first 20
samples approved one by one) -> send ONLY through core.workflow.inbox_service (kill switch, idempotency,
validators, suppression) to the warmed sending tool (Instantly v2) -> reply sorting -> calls.

This package never uses raw SMTP and never sends without the approval rules.
"""

from pillar4_outbound.outbound_flow.common import PILLAR, WORKFLOW_FIND, WORKFLOW_REPLY

__all__ = ["PILLAR", "WORKFLOW_FIND", "WORKFLOW_REPLY"]
