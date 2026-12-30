"""ICP editor per client (stored in ``sources`` config) and the Apollo search parameters built from it."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from core.db.models import SourceRecord
from core.models.scope import require_client_id, scoped_select, verify_client_record
from pillar4_outbound.outbound_flow.common import PILLAR, SRC_ICP, iso

SIZE_BANDS = ("1,10", "11,50", "51,200", "201,500", "501,1000", "1001,5000", "5001,10000")
LIST_FIELDS = ("industries", "regions", "titles", "tech", "signals", "exclude_keywords")


def _clean_list(value: Any) -> list[str]:
    items = value.split(",") if isinstance(value, str) else list(value or [])
    return [str(x).strip() for x in items if str(x).strip()][:25]


def icp_dict(row: SourceRecord) -> dict[str, Any]:
    cfg = row.config_json or {}
    out = {
        "id": row.id,
        "name": cfg.get("name", row.query),
        "active": bool(row.active),
        "size_bands": cfg.get("size_bands", []),
        "created_at": iso(row.created_at),
    }
    for f in LIST_FIELDS:
        out[f] = cfg.get(f, [])
    out["apollo_params"] = to_apollo_params(out)
    return out


def save_icp(db: Session, client_id: str, data: dict[str, Any], icp_id: int | None = None) -> dict[str, Any]:
    cid = require_client_id(client_id)
    normalized = dict(data)
    # Friendly aliases for API/UI callers (geo -> regions, headcount -> size_bands, pain_triggers -> signals)
    if "geo" in normalized and "regions" not in normalized:
        normalized["regions"] = normalized["geo"]
    if "headcount" in normalized and "size_bands" not in normalized:
        normalized["size_bands"] = normalized["headcount"]
    if "pain_triggers" in normalized and "signals" not in normalized:
        normalized["signals"] = normalized["pain_triggers"]

    if icp_id is not None:
        row = verify_client_record(db, SourceRecord, icp_id, cid)
        if row is None or row.source_type != SRC_ICP:
            raise KeyError(f"ICP {icp_id} not found for this client")
    else:
        row = SourceRecord(client_id=cid, pillar=PILLAR, source_type=SRC_ICP, schedule="daily 09:00", config_json={})
        db.add(row)
    cfg = dict(row.config_json or {})
    if "name" in normalized or icp_id is None:
        name = str(normalized.get("name") or cfg.get("name") or "").strip()
        if not name:
            raise ValueError("Give the ICP a name, for example 'UK multi-site clinics'.")
        cfg["name"] = name[:120]
    for f in LIST_FIELDS:
        if f in normalized and normalized[f] is not None:
            cfg[f] = _clean_list(normalized[f])
    if "size_bands" in normalized and normalized["size_bands"] is not None:
        bands = _clean_list(normalized["size_bands"])
        bad = [b for b in bands if b not in SIZE_BANDS]
        if bad:
            raise ValueError(f"Unknown company size {bad[0]}. Use one of: {', '.join(SIZE_BANDS)}.")
        cfg["size_bands"] = bands
    if not cfg.get("titles"):
        raise ValueError("Add at least one job title to search for (for example 'Head of Operations').")
    if "active" in normalized:
        row.active = bool(normalized["active"])
    row.query = cfg["name"]
    row.config_json = cfg
    db.flush()
    return icp_dict(row)


def list_icps(db: Session, client_id: str) -> list[dict[str, Any]]:
    rows = db.scalars(
        scoped_select(SourceRecord, require_client_id(client_id), SourceRecord.pillar == PILLAR, SourceRecord.source_type == SRC_ICP).order_by(
            SourceRecord.id
        )
    ).all()
    return [icp_dict(r) for r in rows]


def get_icp(db: Session, client_id: str, icp_id: int) -> dict[str, Any]:
    row = verify_client_record(db, SourceRecord, icp_id, require_client_id(client_id))
    if row is None or row.source_type != SRC_ICP:
        raise KeyError(f"ICP {icp_id} not found for this client")
    return icp_dict(row)


def delete_icp(db: Session, client_id: str, icp_id: int) -> dict[str, Any]:
    row = verify_client_record(db, SourceRecord, icp_id, require_client_id(client_id))
    if row is None or row.source_type != SRC_ICP:
        raise KeyError(f"ICP {icp_id} not found for this client")
    db.delete(row)
    db.flush()
    return {"deleted": True, "id": icp_id}


def to_apollo_params(icp: dict[str, Any], *, page: int = 1, per_page: int = 25) -> dict[str, Any]:
    """Apollo People Search body (POST /api/v1/mixed_people/search)."""
    body: dict[str, Any] = {"page": page, "per_page": min(100, per_page), "person_titles": list(icp.get("titles") or [])}
    if icp.get("regions"):
        body["person_locations"] = list(icp["regions"])
    if icp.get("size_bands"):
        body["organization_num_employees_ranges"] = list(icp["size_bands"])
    if icp.get("industries"):
        body["q_organization_keyword_tags"] = list(icp["industries"])
    if icp.get("tech"):
        body["currently_using_any_of_technology_uids"] = [t.lower().replace(" ", "_").replace(".", "") for t in icp["tech"]]
    if icp.get("signals"):
        body["q_keywords"] = " ".join(icp["signals"][:5])
    body["contact_email_status"] = ["verified"]
    return body
