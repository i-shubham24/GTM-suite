"""Govt Tenders routes (Sprint 10). Prefix /api/tenders. Every route is client-scoped and needs auth.

Nothing here submits a bid. Submitting is done by a person on GeM with a DSC; the API only records the bid
reference they paste as a manual Send (L1).
"""

from __future__ import annotations

import base64
import binascii
import time
from collections.abc import Callable
from typing import Any, TypeVar

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from core.db.connection import get_db
from core.db.models import EntityRecord, RunRecord
from core.models.scope import scoped_select
from dashboard.api.auth import require_auth
from pillar4_outbound.tenders_flow import decisions as dec
from pillar4_outbound.tenders_flow import reader as rd
from pillar4_outbound.tenders_flow import reminders as rem
from pillar4_outbound.tenders_flow import sources as src
from pillar4_outbound.tenders_flow.common import (
    PULL_RUN,
    REMIND_RUN,
    get_settings,
    iso,
    save_settings,
    tenders_active,
    utcnow,
)

router = APIRouter(prefix="/api/tenders", tags=["tenders"])

T = TypeVar("T")
MAX_PDF_BYTES = 15 * 1024 * 1024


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


def _bid(db: Session, cid: str, find_id: int) -> dict[str, Any]:
    find, opp, item = dec.bid_parts(db, cid, find_id)
    return dec.bid_dict(db, find, opp, item)


def _runs(db: Session, cid: str, limit: int = 8) -> list[dict[str, Any]]:
    rows = db.scalars(scoped_select(RunRecord, cid, RunRecord.workflow.in_((PULL_RUN, REMIND_RUN))).order_by(RunRecord.id.desc()).limit(limit)).all()
    return [{"id": r.id, "workflow": r.workflow, "trigger": r.trigger, "status": r.status, "summary": r.summary, "counts": r.counts_json or {},
             "warnings": r.warnings_json or [], "started_at": iso(r.started_at)} for r in rows]


# ---------------------------------------------------------------- overview + settings


@router.get("/overview")
def overview(cid: str = Depends(client_scope), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    active = tenders_active(db, cid)
    mode, _conn, detail = src.resolve_gem_mode(db, cid)
    return {
        "client_id": cid, "active": active,
        "inactive_reason": "" if active else "Govt Tenders is not turned on for this client (Settings, active pillars).",
        "board": dec.board_counts(db, cid) if active else {},
        "sources": {
            "gem": {"mode": mode, "detail": detail},
            "cppp": {"mode": "practice", "detail": "CPPP has no live source yet; CPPP rows are practice samples."},
        },
        "controls": {"submitting": "manual", "decision": "L2", "reading": "L3",
                     "note": "Submit on GeM by hand with your DSC, then paste the bid reference here."},
        "skip_reasons": list(dec.SKIP_REASONS), "settings": get_settings(db, cid), "runs": _runs(db, cid),
    }


class SettingsIn(BaseModel):
    keywords: list[str] | str | None = None
    categories: list[str] | str | None = None
    states: list[str] | str | None = None
    min_value_inr: float | None = None
    max_value_inr: float | None = None
    min_score: int | None = None
    max_emd_inr: float | str | None = Field(default=None)
    sources: dict[str, bool] | None = None


@router.get("/settings")
def get_settings_route(cid: str = Depends(client_scope), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    return get_settings(db, cid)


@router.put("/settings")
def put_settings(payload: SettingsIn, cid: str = Depends(client_scope), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    patch = payload.model_dump(exclude_unset=True)
    return _run(db, lambda: save_settings(db, cid, patch))


# ---------------------------------------------------------------- find + read


@router.post("/pull")
def pull(cid: str = Depends(client_scope), db: Session = Depends(get_db), user: str = Depends(require_auth)) -> dict[str, Any]:
    return _run(db, lambda: src.run_tender_pull(db, cid, trigger="button"))


class ManualBidIn(BaseModel):
    bid_number: str
    title: str = ""
    category: str = ""
    state: str = ""
    deadline: str = ""
    url: str = ""
    text: str = ""


@router.post("/bids")
def add_bid(payload: ManualBidIn, cid: str = Depends(client_scope), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    out = _run(db, lambda: src.add_manual_bid(db, cid, payload.model_dump()))
    return {**out, "bid": _bid(db, cid, out["find_id"]) if out.get("find_id") else None}


@router.get("/bids")
def bids(
    view: str = Query(default="all"),
    cid: str = Depends(client_scope),
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict[str, Any]:
    if view not in ("all", "open", "decide", "preparing", "submitted", "skipped"):
        raise HTTPException(status_code=400, detail="Unknown view.")
    items = dec.list_bids(db, cid, view=view)
    return {"bids": items, "total": len(items)}


@router.get("/bids/{find_id}")
def bid_detail(find_id: int, cid: str = Depends(client_scope), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    return _run(db, lambda: _bid(db, cid, find_id), commit=False)


class AttachIn(BaseModel):
    text: str | None = None
    pdf_base64: str | None = None


@router.post("/bids/{find_id}/attach")
def attach(find_id: int, payload: AttachIn, cid: str = Depends(client_scope), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    """Attach the bid PDF (base64) or paste the bid text; the bid is read and checked again."""
    pdf: bytes | None = None
    if payload.pdf_base64:
        raw = payload.pdf_base64.split(",", 1)[-1]
        try:
            pdf = base64.b64decode(raw, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise HTTPException(status_code=400, detail="The PDF upload is not valid base64.") from exc
        if len(pdf) > MAX_PDF_BYTES:
            raise HTTPException(status_code=413, detail="The PDF is larger than 15 MB.")
        if pdf[:4] != b"%PDF":
            raise HTTPException(status_code=400, detail="That file is not a PDF.")
    elif payload.text is None:
        raise HTTPException(status_code=400, detail="Attach a PDF or paste the bid text.")
    out = _run(db, lambda: rd.reread(db, cid, find_id, pdf_bytes=pdf, text=None if pdf else payload.text, prefer_real_ai=True))
    return {**out, "bid": _bid(db, cid, find_id)}


# ---------------------------------------------------------------- decide + prepare + submit + track


class DecideIn(BaseModel):
    note: str = ""


class SkipIn(BaseModel):
    reason: str


class SubmittedIn(BaseModel):
    bid_reference: str
    our_price_inr: float | None = None


class ResultIn(BaseModel):
    result: str
    l1_price_inr: float | None = None
    winner: str = ""
    our_price_inr: float | None = None
    our_rank: int | None = None
    note: str = ""


@router.post("/bids/{find_id}/bid")
def decide_bid(find_id: int, payload: DecideIn | None = None, cid: str = Depends(client_scope), db: Session = Depends(get_db), user: str = Depends(require_auth)) -> dict[str, Any]:
    p = payload or DecideIn()
    out = _run(db, lambda: dec.decide_bid(db, cid, find_id, by=user, note=p.note))
    return {**out, "bid": _bid(db, cid, find_id)}


@router.post("/bids/{find_id}/skip")
def skip_bid(find_id: int, payload: SkipIn, cid: str = Depends(client_scope), db: Session = Depends(get_db), user: str = Depends(require_auth)) -> dict[str, Any]:
    out = _run(db, lambda: dec.skip_bid(db, cid, find_id, payload.reason, by=user))
    return {**out, "bid": _bid(db, cid, find_id)}


@router.post("/bids/{find_id}/bid-anyway")
def bid_anyway(find_id: int, cid: str = Depends(client_scope), db: Session = Depends(get_db), user: str = Depends(require_auth)) -> dict[str, Any]:
    out = _run(db, lambda: dec.bid_anyway(db, cid, find_id, by=user))
    return {**out, "bid": _bid(db, cid, find_id)}


@router.post("/bids/{find_id}/submitted")
def mark_submitted(find_id: int, payload: SubmittedIn, cid: str = Depends(client_scope), db: Session = Depends(get_db), user: str = Depends(require_auth)) -> dict[str, Any]:
    out = _run(db, lambda: dec.mark_submitted(db, cid, find_id, payload.bid_reference, by=user, our_price_inr=payload.our_price_inr))
    return {**out, "bid": _bid(db, cid, find_id)}


@router.post("/bids/{find_id}/result")
def record_result(find_id: int, payload: ResultIn, cid: str = Depends(client_scope), db: Session = Depends(get_db), user: str = Depends(require_auth)) -> dict[str, Any]:
    out = _run(db, lambda: dec.record_result(db, cid, find_id, by=user, **payload.model_dump()))
    return {**out, "bid": _bid(db, cid, find_id)}


@router.get("/bids/{find_id}/pack")
def bid_pack(find_id: int, cid: str = Depends(client_scope), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    def go() -> dict[str, Any]:
        find, opp, _item = dec.bid_parts(db, cid, find_id)
        draft = dec.bid_pack_draft(db, cid, opp.id) if opp else None
        if draft is None:
            raise ValueError("No bid pack yet. Choose Bid first.")
        return {"bid_number": find.external_id, "pack": draft.checks_passed_json, "text": draft.text}

    return _run(db, go, commit=False)


@router.get("/pricing")
def pricing(cid: str = Depends(client_scope), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    return dec.pricing_intel(db, cid)


# ---------------------------------------------------------------- vault


class VaultIn(BaseModel):
    doc_type: str
    label: str
    value_or_url: str = ""
    turnover_inr: float | None = None
    years_experience: int | None = None
    verified: bool = True


@router.get("/vault")
def vault(cid: str = Depends(client_scope), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    v, docs = rd.build_vault(db, cid)
    return {"documents": docs, "facts": v.model_dump()}


@router.post("/vault")
def add_vault(payload: VaultIn, cid: str = Depends(client_scope), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    def go() -> dict[str, Any]:
        row = rd.add_vault_document(db, cid, payload.model_dump())
        n = rd.recheck_all(db, cid) if tenders_active(db, cid) else 0
        return {"id": row.id, "rechecked_bids": n}

    return _run(db, go)


# ---------------------------------------------------------------- reminders + runs


@router.post("/reminders/run")
def run_reminders(cid: str = Depends(client_scope), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    def go() -> dict[str, Any]:
        if not tenders_active(db, cid):
            raise PermissionError("Govt Tenders is not turned on for this client (Settings, active pillars).")
        started = time.perf_counter()
        out = rem.run_reminders(db, cid)
        src.finish_run(db, cid, REMIND_RUN, "button", {"sent": out["sent"], "overdue": len(out["overdue"])}, [], "completed",
                       f"{out['sent']} deadline reminder(s) sent, {len(out['overdue'])} overdue.", started, utcnow())
        return out

    return _run(db, go)


@router.get("/runs")
def runs(cid: str = Depends(client_scope), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    return {"runs": _runs(db, cid)}
