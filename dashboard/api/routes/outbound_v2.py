"""Outbound v2 routes (Sprint 5). Prefix /api/outbound. Every route is client-scoped.

Pipeline:
- ICP editor -> Apollo pull -> Gate 1 dedup -> website facts -> Email Verifier -> L3 scoring
- Campaigns & sequences (first email per campaign L2 + 20-sample pilot gate; follow-ups L3; stop on reply)
- Every email send routes through core.workflow.inbox_service -> Instantly (Real v2 or Practice), zero raw SMTP
- Reply Sorter (L3) -> instant SuppressionEntry on unsubscribe/bounce; L2 response draft + Deal on interested
- Cold Call List with 60s call_prep brief + one-tap call outcome logging
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, TypeVar

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from core.connectors.factory import resolve_connector
from core.connectors.practice.client import PracticeConnector
from core.db.connection import get_db
from core.db.models import EntityRecord
from dashboard.api.auth import require_auth
from pillars.outbound.outbound_flow import calls as ob_calls
from pillars.outbound.outbound_flow import campaigns as ob_camp
from pillars.outbound.outbound_flow import icp as ob_icp
from pillars.outbound.outbound_flow import leads as ob_leads
from pillars.outbound.outbound_flow import metrics as ob_met
from pillars.outbound.outbound_flow import replies as ob_rep
from pillars.outbound.outbound_flow.common import (
    TASK_SEQUENCE,
    WORKFLOW_FIND,
    get_settings,
    save_settings,
)

router = APIRouter(prefix="/api/outbound", tags=["outbound"])

T = TypeVar("T")


def client_scope(
    client_id: str | None = Query(default=None),
    entity_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> str:
    cid = (client_id or entity_id or "").strip()
    if not cid:
        raise HTTPException(status_code=400, detail="Pick a client first (client_id is required).")
    if db.get(EntityRecord, cid) is None:
        raise HTTPException(status_code=404, detail=f"Client '{cid}' not found.")
    return cid


def _run(db: Session, fn: Callable[[], T], *, commit: bool = True) -> T:
    try:
        out = fn()
        if commit:
            db.commit()
        return out
    except KeyError as exc:
        db.rollback()
        raise HTTPException(status_code=404, detail=str(exc).strip("'\"")) from exc
    except PermissionError as exc:
        db.rollback()
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# ---------------------------------------------------------------- overview + settings


@router.get("/overview")
def overview(
    cid: str = Depends(client_scope),
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict[str, Any]:
    from core.workflow.accuracy import get_level, is_sending_stopped, is_workflow_paused

    apollo_conn = resolve_connector(db, cid, "apollo")
    verifier_conn = resolve_connector(db, cid, "email_verifier")
    instantly_conn = resolve_connector(db, cid, "instantly")
    level, threshold = get_level(db, cid, TASK_SEQUENCE)
    db.commit()

    return {
        "client_id": cid,
        "board": ob_met.board_counts(db, cid),
        "metrics": ob_met.outbound_metrics(db, cid),
        "settings": get_settings(db, cid),
        "icp_count": len(ob_icp.list_icps(db, cid)),
        "connectors": {
            "apollo": "practice" if isinstance(apollo_conn, PracticeConnector) else "real",
            "email_verifier": "practice" if isinstance(verifier_conn, PracticeConnector) else "real",
            "instantly": "practice" if isinstance(instantly_conn, PracticeConnector) else "real",
        },
        "controls": {
            "stop_all_sending": is_sending_stopped(db),
            "paused": is_workflow_paused(db, cid, WORKFLOW_FIND),
            "level": level,
            "threshold": threshold,
            "first_email_level": "L2",
            "followups_level": "L3",
            "raw_smtp": False,
        },
    }


class OutboundSettingsIn(BaseModel):
    min_score: int | None = None
    daily_send_cap: int | None = None
    max_leads_per_pull: int | None = None
    warmed_domains: list[str] | str | None = None
    default_sending_domain: str | None = None


@router.get("/settings")
def get_settings_route(
    cid: str = Depends(client_scope),
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict[str, Any]:
    return get_settings(db, cid)


@router.put("/settings")
def put_settings_route(
    payload: OutboundSettingsIn,
    cid: str = Depends(client_scope),
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict[str, Any]:
    return _run(db, lambda: save_settings(db, cid, payload.model_dump(exclude_none=True)))


# ---------------------------------------------------------------- ICP editor


class IcpIn(BaseModel):
    name: str = ""
    industries: list[str] | str = Field(default_factory=list)
    regions: list[str] | str = Field(default_factory=list)
    titles: list[str] | str = Field(default_factory=list)
    size_bands: list[str] | str = Field(default_factory=list)
    tech: list[str] | str = Field(default_factory=list)
    signals: list[str] | str = Field(default_factory=list)
    exclude_keywords: list[str] | str = Field(default_factory=list)
    active: bool = True


class IcpPatch(BaseModel):
    name: str | None = None
    industries: list[str] | str | None = None
    regions: list[str] | str | None = None
    titles: list[str] | str | None = None
    size_bands: list[str] | str | None = None
    tech: list[str] | str | None = None
    signals: list[str] | str | None = None
    exclude_keywords: list[str] | str | None = None
    active: bool | None = None


@router.get("/icps")
def get_icps(
    cid: str = Depends(client_scope),
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict[str, Any]:
    return {"icps": ob_icp.list_icps(db, cid), "size_bands": list(ob_icp.SIZE_BANDS)}


@router.post("/icps")
def create_icp(
    payload: IcpIn,
    cid: str = Depends(client_scope),
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict[str, Any]:
    return _run(db, lambda: ob_icp.save_icp(db, cid, payload.model_dump()))


@router.put("/icps/{icp_id}")
def update_icp(
    icp_id: int,
    payload: IcpPatch,
    cid: str = Depends(client_scope),
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict[str, Any]:
    return _run(db, lambda: ob_icp.save_icp(db, cid, payload.model_dump(exclude_none=True), icp_id=icp_id))


@router.delete("/icps/{icp_id}")
def remove_icp(
    icp_id: int,
    cid: str = Depends(client_scope),
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict[str, Any]:
    return _run(db, lambda: ob_icp.delete_icp(db, cid, icp_id))


# ---------------------------------------------------------------- Apollo pull + verify + leads


class DiscoverLeadsIn(BaseModel):
    icp_id: int | None = None
    limit: int = Field(default=25, ge=1, le=100)
    prospects: list[dict[str, Any]] | None = None


@router.post("/leads/discover")
def discover_leads(
    payload: DiscoverLeadsIn | None = None,
    cid: str = Depends(client_scope),
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict[str, Any]:
    p = payload or DiscoverLeadsIn()
    return _run(
        db,
        lambda: ob_leads.pull_and_verify_leads(
            db,
            cid,
            icp_id=p.icp_id,
            prospects=p.prospects,
            limit=p.limit,
        ),
    )


@router.post("/leads/discover-web")
def discover_web_leads(
    payload: DiscoverLeadsIn | None = None,
    cid: str = Depends(client_scope),
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict[str, Any]:
    from pillars.outbound.outbound_flow.sellbird_engine import discover_companies_web

    p = payload or DiscoverLeadsIn()
    return _run(
        db,
        lambda: discover_companies_web(
            db,
            cid,
            icp_id=p.icp_id,
            limit=min(p.limit, 12),
        ),
    )


@router.get("/leads")
def get_leads(
    status: str | None = Query(default=None),
    verified_only: bool = Query(default=False),
    min_score: int | None = Query(default=None),
    icp_id: int | None = Query(default=None),
    limit: int = Query(default=200, le=500),
    cid: str = Depends(client_scope),
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict[str, Any]:
    return ob_leads.list_leads(
        db,
        cid,
        status=status,
        verified_only=verified_only,
        min_score=min_score,
        icp_id=icp_id,
        limit=limit,
    )


# ---------------------------------------------------------------- Campaigns & Sequences


class CampaignIn(BaseModel):
    name: str
    icp_id: int | None = None
    sending_domain: str = ""
    domain_warmed: bool = True
    instantly_campaign_id: str = ""
    daily_limit: int = Field(default=50, ge=1, le=500)


class CampaignPatch(BaseModel):
    name: str | None = None
    sending_domain: str | None = None
    domain_warmed: bool | None = None
    instantly_campaign_id: str | None = None
    daily_limit: int | None = None
    active: bool | None = None


class EnrollIn(BaseModel):
    opportunity_ids: list[int] | None = None
    limit: int = Field(default=25, ge=1, le=100)


class EditDraftIn(BaseModel):
    text: str


class RedraftIn(BaseModel):
    note: str = ""


class ApproveEmailIn(BaseModel):
    edited_text: str | None = None
    confirm_override: bool = False


class RejectEmailIn(BaseModel):
    reason: str = ""


class FollowupRunIn(BaseModel):
    force_due: bool = False
    require_pilot_gate: bool = True


@router.get("/campaigns")
def list_campaigns_route(
    cid: str = Depends(client_scope),
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict[str, Any]:
    return {"campaigns": ob_camp.list_campaigns(db, cid)}


@router.post("/campaigns")
def create_campaign_route(
    payload: CampaignIn,
    cid: str = Depends(client_scope),
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict[str, Any]:
    return _run(
        db,
        lambda: ob_camp.create_campaign(
            db,
            cid,
            name=payload.name,
            icp_id=payload.icp_id,
            sending_domain=payload.sending_domain,
            domain_warmed=payload.domain_warmed,
            instantly_campaign_id=payload.instantly_campaign_id,
            daily_limit=payload.daily_limit,
        ),
    )


@router.patch("/campaigns/{campaign_id}")
def update_campaign_route(
    campaign_id: int,
    payload: CampaignPatch,
    cid: str = Depends(client_scope),
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict[str, Any]:
    return _run(db, lambda: ob_camp.update_campaign(db, cid, campaign_id, payload.model_dump(exclude_none=True)))


@router.post("/campaigns/{campaign_id}/enroll")
def enroll_campaign_route(
    campaign_id: int,
    payload: EnrollIn | None = None,
    cid: str = Depends(client_scope),
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict[str, Any]:
    p = payload or EnrollIn()
    return _run(
        db,
        lambda: ob_camp.enroll_leads_in_campaign(db, cid, campaign_id, opportunity_ids=p.opportunity_ids, limit=p.limit),
    )


@router.get("/campaigns/{campaign_id}/queue")
def campaign_queue_route(
    campaign_id: int,
    cid: str = Depends(client_scope),
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict[str, Any]:
    camp = _run(db, lambda: ob_camp.get_campaign(db, cid, campaign_id), commit=False)
    items = ob_camp.list_campaign_queue(db, cid, campaign_id)
    return {"campaign": camp, "items": items}


@router.put("/sequences/{inbox_id}")
def edit_sequence_route(
    inbox_id: int,
    payload: EditDraftIn,
    cid: str = Depends(client_scope),
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict[str, Any]:
    return _run(db, lambda: ob_camp.edit_sequence_draft(db, cid, inbox_id, payload.text))


@router.post("/sequences/{inbox_id}/redraft")
def redraft_sequence_route(
    inbox_id: int,
    payload: RedraftIn | None = None,
    cid: str = Depends(client_scope),
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict[str, Any]:
    note = (payload.note if payload else "") or ""
    return _run(db, lambda: ob_camp.redraft_sequence_draft(db, cid, inbox_id, note=note))


@router.post("/campaigns/{campaign_id}/approve/{inbox_id}")
def approve_campaign_email_route(
    campaign_id: int,
    inbox_id: int,
    payload: ApproveEmailIn | None = None,
    cid: str = Depends(client_scope),
    db: Session = Depends(get_db),
    user: str = Depends(require_auth),
) -> dict[str, Any]:
    p = payload or ApproveEmailIn()
    return _run(
        db,
        lambda: ob_camp.approve_campaign_email(
            db,
            cid,
            campaign_id,
            inbox_id,
            edited_text=p.edited_text,
            reviewed_by=user or "operator",
            confirm_override=p.confirm_override,
        ),
    )


@router.post("/campaigns/{campaign_id}/reject/{inbox_id}")
def reject_campaign_email_route(
    campaign_id: int,
    inbox_id: int,
    payload: RejectEmailIn | None = None,
    cid: str = Depends(client_scope),
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict[str, Any]:
    reason = (payload.reason if payload else "") or ""
    return _run(db, lambda: ob_camp.reject_campaign_email(db, cid, campaign_id, inbox_id, reason=reason))


@router.post("/campaigns/{campaign_id}/approve-batch")
def approve_campaign_batch_route(
    campaign_id: int,
    limit: int = Query(default=20, ge=1, le=50),
    cid: str = Depends(client_scope),
    db: Session = Depends(get_db),
    user: str = Depends(require_auth),
) -> dict[str, Any]:
    return _run(
        db,
        lambda: ob_camp.batch_approve_campaign(db, cid, campaign_id, limit=limit, reviewed_by=user or "operator"),
    )


@router.post("/campaigns/{campaign_id}/followups/run")
def run_followups_route(
    campaign_id: int,
    payload: FollowupRunIn | None = None,
    cid: str = Depends(client_scope),
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict[str, Any]:
    p = payload or FollowupRunIn()
    return _run(
        db,
        lambda: ob_camp.run_campaign_followups(
            db,
            cid,
            campaign_id,
            force_due=p.force_due,
            require_pilot_gate=p.require_pilot_gate,
        ),
    )


# ---------------------------------------------------------------- Reply Sorter & Suppression


class ClassifyReplyIn(BaseModel):
    sender_email: str
    reply_text: str = ""
    company_name: str = ""
    subject: str = ""
    source_detail: str = "Outbound Sequence"
    is_bounce: bool = False


class SuppressionIn(BaseModel):
    email: str
    reason: str = "manual"
    source_detail: str = "Manual add"


@router.get("/replies")
def get_replies_route(
    cid: str = Depends(client_scope),
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict[str, Any]:
    return ob_rep.list_replies_overview(db, cid)


@router.post("/replies/classify")
def classify_reply_route(
    payload: ClassifyReplyIn,
    cid: str = Depends(client_scope),
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict[str, Any]:
    return _run(
        db,
        lambda: ob_rep.handle_outbound_reply(
            db,
            cid,
            sender_email=payload.sender_email,
            reply_text=payload.reply_text,
            company_name=payload.company_name,
            subject=payload.subject,
            source_detail=payload.source_detail,
            is_bounce=payload.is_bounce,
        ),
    )


@router.post("/replies/poll-mailbox")
def poll_mailbox_route(
    cid: str = Depends(client_scope),
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict[str, Any]:
    """Check the shared mailbox (IMAP, read-only) for replies and bounces to this client's emails."""
    from pillars.outbound.outbound_flow.mailbox_replies import poll_mailbox_replies

    return _run(db, lambda: poll_mailbox_replies(db, only_client=cid, limit=80))


@router.post("/replies/{inbox_id}/approve")
def approve_reply_draft_route(
    inbox_id: int,
    payload: ApproveEmailIn | None = None,
    cid: str = Depends(client_scope),
    db: Session = Depends(get_db),
    user: str = Depends(require_auth),
) -> dict[str, Any]:
    p = payload or ApproveEmailIn()
    return _run(
        db,
        lambda: ob_rep.approve_reply_response(
            db,
            cid,
            inbox_id,
            edited_text=p.edited_text,
            reviewed_by=user or "operator",
        ),
    )


@router.get("/suppression")
def list_suppression_route(
    cid: str = Depends(client_scope),
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict[str, Any]:
    return {"entries": ob_rep.list_suppression(db, cid)}


@router.post("/suppression")
def add_suppression_route(
    payload: SuppressionIn,
    cid: str = Depends(client_scope),
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict[str, Any]:
    def _add() -> dict[str, Any]:
        row, created = ob_rep.add_suppression(
            db,
            cid,
            payload.email,
            reason=payload.reason,
            source_detail=payload.source_detail,
        )
        return {"id": row.id, "email": row.email, "reason": row.reason, "created": created}

    return _run(db, _add)


@router.delete("/suppression/{entry_id}")
def remove_suppression_route(
    entry_id: int,
    cid: str = Depends(client_scope),
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict[str, Any]:
    return _run(db, lambda: ob_rep.remove_suppression(db, cid, entry_id))


# ---------------------------------------------------------------- Cold Call List


class CallOutcomeIn(BaseModel):
    outcome: str
    notes: str = ""


@router.get("/calls")
def get_call_list_route(
    include_completed: bool = Query(default=False),
    limit: int = Query(default=50, ge=1, le=200),
    cid: str = Depends(client_scope),
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict[str, Any]:
    rows = _run(db, lambda: ob_calls.list_call_queue(db, cid, include_completed=include_completed, limit=limit))
    return {"calls": rows, "outcomes": list(ob_calls.CALL_OUTCOMES)}


@router.post("/calls/{opportunity_id}/brief")
def refresh_call_brief_route(
    opportunity_id: int,
    cid: str = Depends(client_scope),
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict[str, Any]:
    return _run(db, lambda: {"opportunity_id": opportunity_id, "brief": ob_calls.get_or_generate_call_brief(db, cid, opportunity_id, force=True)})


@router.post("/calls/{opportunity_id}/outcome")
def log_call_outcome_route(
    opportunity_id: int,
    payload: CallOutcomeIn,
    cid: str = Depends(client_scope),
    db: Session = Depends(get_db),
    user: str = Depends(require_auth),
) -> dict[str, Any]:
    return _run(
        db,
        lambda: ob_calls.log_call_outcome(
            db,
            cid,
            opportunity_id,
            outcome=payload.outcome,
            notes=payload.notes,
            actor=user or "sales",
        ),
    )
