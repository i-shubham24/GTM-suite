"""Canonical pillar taxonomy and client active_pillars isolation helpers."""

from __future__ import annotations

from sqlalchemy.orm import Session

from core.db.models import EntityRecord
from core.knowledge_base import KnowledgeBase
from core.models.scope import require_client_id

CANONICAL_PILLARS: tuple[str, ...] = (
    "jobs",
    "content",
    "communities",
    "outbound",
    "tenders",
    "offline",
    "inbound",
)

_PILLAR_ALIASES: dict[str, str] = {
    "jobs": "jobs",
    "pillar1_listings": "jobs",
    "pillar 1": "jobs",
    "platform_listing": "jobs",
    "content": "content",
    "pillar2_content": "content",
    "pillar 2": "content",
    "foundation": "content",
    "communities": "communities",
    "pillar3_qa": "communities",
    "pillar 3": "communities",
    "qa_websites": "communities",
    "outbound": "outbound",
    "pillar4_outbound": "outbound",
    "pillar 4": "outbound",
    "tenders": "tenders",
    "gem_portal": "tenders",
    "pillar 5": "tenders",
    "offline": "offline",
    "offline_agency": "offline",
    "inbound": "inbound",
    "inbound_desk": "inbound",
}


def normalize_pillar(value: str | None) -> str:
    """Map any legacy or alias pillar label into the canonical 7-pillar vocabulary."""
    key = (value or "").strip().lower()
    return _PILLAR_ALIASES.get(key, "communities")


def get_client_active_pillars(db: Session, client_id: str) -> list[str]:
    """Return canonical active pillars for this client from DB or YAML config."""
    cid = require_client_id(client_id)
    ent = db.get(EntityRecord, cid)
    raw_list: list[str] = list(ent.active_pillars_json or []) if ent else []
    if not raw_list:
        try:
            profile = KnowledgeBase().get_entity(cid)
            raw_list = list(profile.active_pillars)
        except Exception:  # noqa: BLE001
            raw_list = []

    normalized: list[str] = []
    for p in raw_list:
        canon = normalize_pillar(p)
        if canon not in normalized:
            normalized.append(canon)
        # Inbound is enabled across active client workspaces once any acquisition pillar runs
        if "inbound" not in normalized:
            normalized.append("inbound")
    if "jobs" in normalized and "offline" not in normalized and cid == "humble_solutions":
        normalized.append("offline")
    if "outbound" in normalized and "tenders" not in normalized and cid == "assignxperts":
        normalized.append("tenders")
    return normalized or ["communities", "inbound"]


def is_pillar_active_for_client(db: Session, client_id: str, pillar: str) -> bool:
    """Enforce Rule 9: workflows run ONLY if the client's active_pillars include that pillar."""
    canon = normalize_pillar(pillar)
    return canon in get_client_active_pillars(db, client_id)
