"""Client workspace & Knowledge Base CRUD, handles manager, and tool settings routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from core.config import get_settings
from core.db.connection import get_db
from core.db.models import (
    AICallRecord,
    AutoApproveRule,
    ClientDocumentVault,
    ClientHandle,
    ConnectionRecord,
    ContentCompetitor,
    ContentOutlier,
    ContentQuestion,
    ContentRenderJob,
    ContentScheduleItem,
    ContentStyleSample,
    ContentTrend,
    CRMDeal,
    DraftRecord,
    EntityRecord,
    FindRecord,
    InboxItemRecord,
    LearningSuggestion,
    OpportunityRecord,
    OutboundLead,
    OutcomeRecord,
    PartnerCommission,
    QACommunityDirectory,
    QASetting,
    QASource,
    QAWatchlist,
    RunRecord,
    SendRecord,
    ShopVisitLog,
    SourceRecord,
    SubstackDigest,
    SuppressionEntry,
)
from core.knowledge_base import KnowledgeBase
from core.workflow.offer_check import evaluate_offer_check
from dashboard.api.auth import require_auth
from dashboard.api.schemas import EntityYamlUpdateRequest, QASettingPatchRequest

router = APIRouter(prefix="/api/entities", tags=["entities"])


class ClientCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    tagline: str = ""
    website_url: str = ""
    target_regions: list[str] = Field(default_factory=lambda: ["America", "Canada", "Europe", "Australia", "UK"])
    primary_service: str = "Full-Stack Tech & Growth"
    brand_tone: str = "Helpful, peer-to-peer, practical, non-spammy"
    cta_style: str = "Invite conversation or offer a helpful checklist"
    active_pillars: list[str] = Field(default_factory=lambda: ["pillar1", "pillar2", "pillar3", "pillar4"])
    initial_handles: list[dict[str, str]] = Field(default_factory=list)


class ClientHandleCreateRequest(BaseModel):
    platform: str = Field(min_length=1, max_length=32)
    account_label: str = Field(default="Primary Handle", max_length=128)
    handle_or_url: str = Field(min_length=1, max_length=256)
    publish_mode: str = "copy_only"


@router.get("")
def list_entities(db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> list[dict]:
    kb = KnowledgeBase()
    handles = db.scalars(select(ClientHandle).order_by(ClientHandle.id)).all()
    handles_by_ent: dict[str, list[dict]] = {}
    for h in handles:
        handles_by_ent.setdefault(h.entity_id, []).append(
            {
                "id": h.id,
                "entity_id": h.entity_id,
                "platform": h.platform,
                "account_label": h.account_label,
                "handle_or_url": h.handle_or_url,
                "publish_mode": h.publish_mode,
                "active": h.active,
            }
        )
    from core.workflow.pillars import get_client_active_pillars

    out = []
    for ent in kb.list_entities():
        data = ent.model_dump()
        data["handles"] = handles_by_ent.get(ent.id, [])
        # Live on/off state (database overrides YAML), as plain keys: jobs, content, communities, outbound...
        data["pillars_on"] = get_client_active_pillars(db, ent.id)
        out.append(data)
    return out


@router.post("", status_code=201)
def create_client_entity(
    payload: ClientCreateRequest,
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict:
    kb = KnowledgeBase()
    profile = kb.create_entity(
        name=payload.name,
        tagline=payload.tagline,
        website_url=payload.website_url,
        target_regions=payload.target_regions,
        primary_service=payload.primary_service,
        brand_tone=payload.brand_tone,
        cta_style=payload.cta_style,
        active_pillars=payload.active_pillars,
    )
    cfg_hash = kb.compute_hash(profile.id)
    db.add(EntityRecord(id=profile.id, name=profile.name, config_hash=cfg_hash))
    db.flush()
    settings = get_settings()
    db.add(
        QASetting(
            entity_id=profile.id,
            min_intent_score=settings.pillar3_min_intent_score,
            daily_post_cap=settings.pillar3_daily_auto_post_limit,
            cooldown_minutes=settings.pillar3_cooldown_minutes,
            worker_enabled=True,
            require_target_region=False,
        )
    )
    for h in payload.initial_handles:
        handle_val = (h.get("handle_or_url") or "").strip()
        if handle_val:
            db.add(
                ClientHandle(
                    entity_id=profile.id,
                    platform=(h.get("platform") or "linkedin").strip().lower(),
                    account_label=(h.get("account_label") or "Primary Handle").strip(),
                    handle_or_url=handle_val,
                    publish_mode=(h.get("publish_mode") or "copy_only").strip(),
                )
            )
    db.commit()
    return {"created": True, "profile": profile.model_dump()}


@router.delete("/{entity_id}")
def delete_client_entity(
    entity_id: str,
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict:
    kb = KnowledgeBase()
    try:
        kb.delete_entity(entity_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    deal_ids = select(CRMDeal.id).where(CRMDeal.entity_id == entity_id)

    db.execute(delete(PartnerCommission).where(PartnerCommission.deal_id.in_(deal_ids)))

    from core.db.models import AlertRecord, AutomationLevel, ControlFlag, EditPair, EvalResult, SpotCheck, TimeLog

    for model in (
        SpotCheck,
        EditPair,
        EvalResult,
        TimeLog,
        AutomationLevel,
        OutcomeRecord,
        SendRecord,
        InboxItemRecord,
        DraftRecord,
        OpportunityRecord,
        FindRecord,
        SourceRecord,
        ConnectionRecord,
        RunRecord,
        AICallRecord,
        AutoApproveRule,
        LearningSuggestion,
        SuppressionEntry,
        ClientDocumentVault,
        ShopVisitLog,
    ):
        db.execute(delete(model).where(model.client_id == entity_id))

    for model in (
        ContentScheduleItem,
        ContentRenderJob,
        ContentStyleSample,
        ContentOutlier,
        ContentCompetitor,
        ContentQuestion,
        ContentTrend,
        OutboundLead,
        SubstackDigest,
        QASource,
        QAWatchlist,
        QACommunityDirectory,
        CRMDeal,
        ClientHandle,
        QASetting,
    ):
        db.execute(delete(model).where(model.entity_id == entity_id))

    db.execute(delete(ControlFlag).where(ControlFlag.client_id == entity_id))
    db.execute(delete(AlertRecord).where(AlertRecord.client_id == entity_id))
    rec = db.get(EntityRecord, entity_id)
    if rec is not None:
        db.delete(rec)
    db.commit()
    return {"deleted": True, "entity_id": entity_id}


@router.get("/{entity_id}/handles")
def list_client_handles(
    entity_id: str,
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> list[dict]:
    rows = db.scalars(
        select(ClientHandle).where(ClientHandle.entity_id == entity_id).order_by(ClientHandle.id)
    ).all()
    return [
        {
            "id": h.id,
            "entity_id": h.entity_id,
            "platform": h.platform,
            "account_label": h.account_label,
            "handle_or_url": h.handle_or_url,
            "publish_mode": h.publish_mode,
            "active": h.active,
        }
        for h in rows
    ]


@router.post("/{entity_id}/handles", status_code=201)
def add_client_handle(
    entity_id: str,
    payload: ClientHandleCreateRequest,
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict:
    if db.get(EntityRecord, entity_id) is None:
        raise HTTPException(status_code=404, detail="Client workspace not found.")
    row = ClientHandle(
        entity_id=entity_id,
        platform=payload.platform.strip().lower(),
        account_label=payload.account_label.strip() or "Primary Handle",
        handle_or_url=payload.handle_or_url.strip(),
        publish_mode=payload.publish_mode.strip() or "copy_only",
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return {
        "id": row.id,
        "entity_id": row.entity_id,
        "platform": row.platform,
        "account_label": row.account_label,
        "handle_or_url": row.handle_or_url,
        "publish_mode": row.publish_mode,
        "active": row.active,
    }


@router.delete("/{entity_id}/handles/{handle_id}")
def remove_client_handle(
    entity_id: str,
    handle_id: int,
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict:
    row = db.get(ClientHandle, handle_id)
    if row is None or row.entity_id != entity_id:
        raise HTTPException(status_code=404, detail="Handle not found.")
    db.delete(row)
    db.commit()
    return {"deleted": True, "id": handle_id}


def _tier1_and_budget(db: Session, entity_id: str) -> dict:
    from core.workflow.gates import tier1_settings

    rec = db.get(EntityRecord, entity_id)
    t1 = tier1_settings(db, entity_id)
    return {
        "tier1_budget_line_usd": t1["budget_line_usd"],
        "tier1_target_accounts": t1["target_accounts"],
        "tier1_partner_agencies": t1["partner_agencies"],
        "daily_ai_budget_usd": float(rec.daily_ai_budget_usd) if rec and rec.daily_ai_budget_usd is not None else 5.0,
    }


@router.get("/{entity_id}/settings")
def get_client_tool_settings(
    entity_id: str,
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict:
    cfg = db.get(QASetting, entity_id)
    settings = get_settings()
    if cfg is None:
        return {
            "entity_id": entity_id,
            "min_intent_score": settings.pillar3_min_intent_score,
            "daily_post_cap": settings.pillar3_daily_auto_post_limit,
            "cooldown_minutes": settings.pillar3_cooldown_minutes,
            "worker_enabled": True,
            "require_target_region": False,
            **_tier1_and_budget(db, entity_id),
        }
    return {
        "entity_id": cfg.entity_id,
        "min_intent_score": cfg.min_intent_score,
        "daily_post_cap": cfg.daily_post_cap,
        "cooldown_minutes": cfg.cooldown_minutes,
        "worker_enabled": cfg.worker_enabled,
        "require_target_region": cfg.require_target_region,
        **_tier1_and_budget(db, entity_id),
    }


@router.patch("/{entity_id}/settings")
def patch_client_tool_settings(
    entity_id: str,
    payload: QASettingPatchRequest,
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict:
    settings = get_settings()
    cfg = db.get(QASetting, entity_id)
    if cfg is None:
        cfg = QASetting(
            entity_id=entity_id,
            min_intent_score=settings.pillar3_min_intent_score,
            daily_post_cap=settings.pillar3_daily_auto_post_limit,
            cooldown_minutes=settings.pillar3_cooldown_minutes,
            worker_enabled=True,
            require_target_region=False,
        )
        db.add(cfg)
    if payload.min_intent_score is not None:
        cfg.min_intent_score = payload.min_intent_score
    if payload.daily_post_cap is not None:
        cfg.daily_post_cap = payload.daily_post_cap
    if payload.cooldown_minutes is not None:
        cfg.cooldown_minutes = payload.cooldown_minutes
    if payload.worker_enabled is not None:
        cfg.worker_enabled = payload.worker_enabled
    if payload.require_target_region is not None:
        cfg.require_target_region = payload.require_target_region
    rec = db.get(EntityRecord, entity_id)
    if rec is not None:
        rules = dict(rec.reply_rules_json or {})
        tier1 = dict(rules.get("tier1", {}) or {})
        if payload.tier1_budget_line_usd is not None:
            tier1["budget_line_usd"] = float(payload.tier1_budget_line_usd)
        if payload.tier1_target_accounts is not None:
            tier1["target_accounts"] = [a.strip() for a in payload.tier1_target_accounts if a.strip()]
        if payload.tier1_partner_agencies is not None:
            tier1["partner_agencies"] = [a.strip() for a in payload.tier1_partner_agencies if a.strip()]
        rules["tier1"] = tier1
        rec.reply_rules_json = rules
        if payload.daily_ai_budget_usd is not None:
            rec.daily_ai_budget_usd = float(payload.daily_ai_budget_usd)
    db.commit()
    db.refresh(cfg)
    return {
        "entity_id": cfg.entity_id,
        "min_intent_score": cfg.min_intent_score,
        "daily_post_cap": cfg.daily_post_cap,
        "cooldown_minutes": cfg.cooldown_minutes,
        "worker_enabled": cfg.worker_enabled,
        "require_target_region": cfg.require_target_region,
        **_tier1_and_budget(db, entity_id),
    }


class ProfileSectionIn(BaseModel):
    data: dict = Field(default_factory=dict)


@router.get("/{entity_id}/profile")
def get_business_profile(entity_id: str, db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict:
    """Business Profile wizard: all six steps, what is done, and what is still missing."""
    from core.profile_wizard import ProfileError, get_profile

    try:
        return get_profile(db, entity_id)
    except (ProfileError, KeyError, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.put("/{entity_id}/profile/{section}")
def save_business_profile_section(
    entity_id: str,
    section: str,
    payload: ProfileSectionIn,
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict:
    """Save one wizard step (validated before the client file is written)."""
    from pydantic import ValidationError

    from core.profile_wizard import ProfileError, save_section

    try:
        return save_section(db, entity_id, section, payload.data)
    except (ProfileError, ValidationError, ValueError) as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc).splitlines()[0][:300]) from exc


@router.get("/{entity_id}/yaml")
def get_entity_yaml(entity_id: str, _user: str = Depends(require_auth)) -> dict:
    kb = KnowledgeBase()
    try:
        return {"entity_id": entity_id, "yaml_text": kb.get_entity_yaml(entity_id)}
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.put("/{entity_id}/yaml")
def update_entity_yaml(
    entity_id: str,
    payload: EntityYamlUpdateRequest,
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict:
    kb = KnowledgeBase()
    try:
        profile = kb.save_entity_yaml(entity_id, payload.yaml_text)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=422, detail=f"Invalid entity YAML: {exc}") from exc

    rec = db.get(EntityRecord, entity_id)
    if rec is not None:
        rec.name = profile.name
        rec.config_hash = kb.compute_hash(entity_id)
        db.commit()

    return {"saved": True, "profile": profile.model_dump()}


@router.get("/{entity_id}/offer-check")
def get_entity_offer_check(
    entity_id: str,
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict:
    try:
        return evaluate_offer_check(db, entity_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
