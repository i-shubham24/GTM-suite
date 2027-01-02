"""Per-client watchlists, community targets, settings and the search query builder.

Storage: the existing ``sources`` table (SourceRecord) with ``pillar = "communities"`` and a
``source_type`` owned by this package, so no new table is needed:

* ``cq_watchlist``: one service keyword set. ``query`` = name, ``config_json`` = {service, keywords,
  negative_keywords, phrase_variants, freshness_days, platforms}.
* ``cq_target``: one community (subreddit, Quora space, LinkedIn group, FB group, Discord channel ...).
  ``config_json`` = {platform, name, url, manual, cadence, services, notes, checks}. ``last_run_at`` is
  the last "mark checked" time for the manual round.
* ``cq_settings``: one row per client: daily search budget, freshness window, capture token version.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any

from sqlalchemy.orm import Session

from core.db.models import SourceRecord
from core.models.scope import require_client_id, scoped_select
from pillars.communities.communities.common import (
    DEFAULT_SETTINGS,
    PILLAR,
    SRC_SETTINGS,
    SRC_TARGET,
    SRC_WATCHLIST,
)

# Target platforms. "search" = reachable through the web search API with a site filter.
# "manual" = private or login-only; only the daily manual round + capture box can reach them.
TARGET_PLATFORMS: dict[str, dict[str, Any]] = {
    "reddit": {"label": "Reddit", "search": True},
    "x": {"label": "X (Twitter)", "search": True},
    "quora": {"label": "Quora", "search": True},
    "linkedin": {"label": "LinkedIn posts", "search": True},
    "linkedin_group": {"label": "LinkedIn group", "search": False},
    "facebook": {"label": "Facebook group", "search": False},
    "discord": {"label": "Discord channel", "search": False},
    "substack": {"label": "Substack", "search": True},
    "indiehackers": {"label": "Indie Hackers", "search": True},
    "hackernews": {"label": "Hacker News", "search": True},
    "stackoverflow": {"label": "Stack Overflow / Stack Exchange", "search": True},
    "forum": {"label": "Other forum (by domain)", "search": True},
}
CADENCES: tuple[str, ...] = ("4h", "daily", "weekly")
MAX_SITES_PER_QUERY = 4
INTENT_PREFIXES: tuple[str, ...] = ("looking for", "need", "recommend", "hire", "anyone know", "help")


def _clean_list(values: Any, *, lower: bool = True, limit: int = 40) -> list[str]:
    if isinstance(values, str):
        values = re.split(r"[,\n]", values)
    out: list[str] = []
    for v in values or []:
        s = re.sub(r"\s+", " ", str(v)).strip().strip('"').strip()
        if lower:
            s = s.lower()
        if s and s not in out:
            out.append(s[:120])
    return out[:limit]


# ---------------------------------------------------------------- settings


def get_settings_row(db: Session, client_id: str, *, create: bool = True) -> SourceRecord | None:
    cid = require_client_id(client_id)
    row = db.scalars(
        scoped_select(SourceRecord, cid, SourceRecord.pillar == PILLAR, SourceRecord.source_type == SRC_SETTINGS)
    ).first()
    if row is None and create:
        row = SourceRecord(client_id=cid, pillar=PILLAR, source_type=SRC_SETTINGS, query="settings", schedule="manual", active=True, config_json=dict(DEFAULT_SETTINGS))
        db.add(row)
        db.flush()
    return row


def get_settings(db: Session, client_id: str) -> dict[str, Any]:
    row = get_settings_row(db, client_id, create=False)
    cfg = dict(DEFAULT_SETTINGS)
    if row is not None:
        cfg.update(row.config_json or {})
    return cfg


def update_settings(db: Session, client_id: str, changes: dict[str, Any]) -> dict[str, Any]:
    row = get_settings_row(db, client_id)
    assert row is not None
    cfg = dict(DEFAULT_SETTINGS)
    cfg.update(row.config_json or {})
    for key in ("daily_query_budget", "freshness_days", "max_results_per_query", "max_drafts_per_run"):
        if key in changes and changes[key] is not None:
            val = int(changes[key])
            bounds = {"daily_query_budget": (0, 1000), "freshness_days": (1, 60), "max_results_per_query": (1, 20), "max_drafts_per_run": (0, 100)}[key]
            cfg[key] = max(bounds[0], min(bounds[1], val))
    row.config_json = cfg
    db.flush()
    return cfg


def rotate_capture_token(db: Session, client_id: str) -> int:
    row = get_settings_row(db, client_id)
    assert row is not None
    cfg = dict(DEFAULT_SETTINGS)
    cfg.update(row.config_json or {})
    cfg["capture_token_version"] = int(cfg.get("capture_token_version", 1)) + 1
    row.config_json = cfg
    db.flush()
    return int(cfg["capture_token_version"])


# ---------------------------------------------------------------- watchlists


def watchlist_to_dict(row: SourceRecord) -> dict[str, Any]:
    cfg = row.config_json or {}
    return {
        "id": row.id,
        "name": row.query,
        "service": cfg.get("service", ""),
        "keywords": list(cfg.get("keywords", [])),
        "negative_keywords": list(cfg.get("negative_keywords", [])),
        "phrase_variants": bool(cfg.get("phrase_variants", True)),
        "freshness_days": cfg.get("freshness_days"),
        "platforms": list(cfg.get("platforms", [])),
        "active": bool(row.active),
        "last_run_at": row.last_run_at.isoformat() if row.last_run_at else None,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


def list_watchlists(db: Session, client_id: str, *, active_only: bool = False) -> list[SourceRecord]:
    cid = require_client_id(client_id)
    filters = [SourceRecord.pillar == PILLAR, SourceRecord.source_type == SRC_WATCHLIST]
    if active_only:
        filters.append(SourceRecord.active.is_(True))
    return list(db.scalars(scoped_select(SourceRecord, cid, *filters).order_by(SourceRecord.id)).all())


def get_watchlist(db: Session, client_id: str, watchlist_id: int) -> SourceRecord:
    row = db.scalars(
        scoped_select(SourceRecord, client_id, SourceRecord.id == watchlist_id, SourceRecord.source_type == SRC_WATCHLIST)
    ).first()
    if row is None:
        raise KeyError(f"Watchlist {watchlist_id} not found for this client")
    return row


def _watchlist_config(data: dict[str, Any], base: dict[str, Any] | None = None) -> dict[str, Any]:
    cfg = dict(base or {})
    if "service" in data:
        cfg["service"] = str(data.get("service") or "").strip()[:64]
    if "keywords" in data:
        cfg["keywords"] = _clean_list(data.get("keywords"))
    if "negative_keywords" in data:
        cfg["negative_keywords"] = _clean_list(data.get("negative_keywords"))
    if "phrase_variants" in data:
        cfg["phrase_variants"] = bool(data.get("phrase_variants"))
    if "freshness_days" in data:
        fd = data.get("freshness_days")
        cfg["freshness_days"] = max(1, min(60, int(fd))) if fd not in (None, "") else None
    if "platforms" in data:
        cfg["platforms"] = [p for p in _clean_list(data.get("platforms")) if p in TARGET_PLATFORMS]
    cfg.setdefault("phrase_variants", True)
    cfg.setdefault("keywords", [])
    cfg.setdefault("negative_keywords", [])
    return cfg


def create_watchlist(db: Session, client_id: str, data: dict[str, Any]) -> SourceRecord:
    cid = require_client_id(client_id)
    name = str(data.get("name") or "").strip()
    cfg = _watchlist_config(data)
    if not name:
        name = cfg.get("service") or (cfg["keywords"][0] if cfg["keywords"] else "Watchlist")
    if not cfg["keywords"]:
        raise ValueError("Add at least one keyword or phrase to watch for.")
    row = SourceRecord(client_id=cid, pillar=PILLAR, source_type=SRC_WATCHLIST, query=name[:500], schedule="every_30m", active=bool(data.get("active", True)), config_json=cfg)
    db.add(row)
    db.flush()
    return row


def update_watchlist(db: Session, client_id: str, watchlist_id: int, data: dict[str, Any]) -> SourceRecord:
    row = get_watchlist(db, client_id, watchlist_id)
    if "name" in data and str(data["name"] or "").strip():
        row.query = str(data["name"]).strip()[:500]
    if "active" in data:
        row.active = bool(data["active"])
    cfg = _watchlist_config(data, row.config_json or {})
    if not cfg["keywords"]:
        raise ValueError("A watchlist needs at least one keyword.")
    row.config_json = cfg
    db.flush()
    return row


def delete_watchlist(db: Session, client_id: str, watchlist_id: int) -> None:
    row = get_watchlist(db, client_id, watchlist_id)
    db.delete(row)
    db.flush()


STARTER_NEGATIVES: list[str] = ["for hire", "hire me", "homework", "show hn", "[for hire]", "looking for work", "my portfolio"]


def _service_watch_keywords(svc: Any) -> list[str]:
    return list(svc.watch_keywords or svc.keywords)[:8]


def seed_starter_watchlists(db: Session, client_id: str) -> list[SourceRecord]:
    """One watchlist per watched Business Profile service line. Skips services already watched.

    Uses the service's `watch_keywords` (buyer phrases) when set, else its `keywords`; services
    with `community_watch: false` (job-seeker or tender-only lines) are never seeded.
    """
    from core.knowledge_base import KnowledgeBase

    cid = require_client_id(client_id)
    try:
        profile = KnowledgeBase().get_entity(cid)
    except Exception:  # noqa: BLE001
        return []
    existing = {str((w.config_json or {}).get("service", "")) for w in list_watchlists(db, cid, active_only=True)}
    created: list[SourceRecord] = []
    for svc in profile.service_lines:
        keywords = _service_watch_keywords(svc)
        if not svc.community_watch or svc.id in existing or not keywords:
            continue
        created.append(
            create_watchlist(
                db,
                cid,
                {
                    "name": svc.name,
                    "service": svc.id,
                    "keywords": keywords,
                    "negative_keywords": list(STARTER_NEGATIVES),
                    "phrase_variants": True,
                },
            )
        )
    return created


def reset_watchlists(db: Session, client_id: str) -> dict[str, Any]:
    """Turn off every current watchlist, then seed fresh ones from the Business Profile.

    Old watchlists are paused, not deleted, so their found threads and history stay linked and
    any of them can be switched back on.
    """
    cid = require_client_id(client_id)
    paused = 0
    for w in list_watchlists(db, cid, active_only=True):
        w.active = False
        paused += 1
    db.flush()
    created = seed_starter_watchlists(db, cid)
    return {"paused": paused, "created": [watchlist_to_dict(w) for w in created]}


# ---------------------------------------------------------------- targets


def target_to_dict(row: SourceRecord) -> dict[str, Any]:
    cfg = row.config_json or {}
    plat = str(cfg.get("platform", "web"))
    return {
        "id": row.id,
        "platform": plat,
        "platform_label": TARGET_PLATFORMS.get(plat, {}).get("label", plat.title()),
        "name": cfg.get("name", row.query),
        "url": cfg.get("url", ""),
        "manual": bool(cfg.get("manual", False)),
        "searchable": is_searchable(cfg),
        "cadence": cfg.get("cadence", "daily"),
        "services": list(cfg.get("services", [])),
        "notes": cfg.get("notes", ""),
        "active": bool(row.active),
        "last_checked_at": row.last_run_at.isoformat() if row.last_run_at else None,
    }


def is_searchable(cfg: dict[str, Any]) -> bool:
    plat = str(cfg.get("platform", ""))
    if bool(cfg.get("manual", False)):
        return False
    return bool(TARGET_PLATFORMS.get(plat, {}).get("search", False))


def list_targets(db: Session, client_id: str, *, manual: bool | None = None, active_only: bool = False) -> list[SourceRecord]:
    cid = require_client_id(client_id)
    filters = [SourceRecord.pillar == PILLAR, SourceRecord.source_type == SRC_TARGET]
    if active_only:
        filters.append(SourceRecord.active.is_(True))
    rows = list(db.scalars(scoped_select(SourceRecord, cid, *filters).order_by(SourceRecord.id)).all())
    if manual is None:
        return rows
    return [r for r in rows if bool((r.config_json or {}).get("manual", False)) == manual]


def get_target(db: Session, client_id: str, target_id: int) -> SourceRecord:
    row = db.scalars(
        scoped_select(SourceRecord, client_id, SourceRecord.id == target_id, SourceRecord.source_type == SRC_TARGET)
    ).first()
    if row is None:
        raise KeyError(f"Community {target_id} not found for this client")
    return row


def _normalise_target_name(platform: str, name: str) -> str:
    n = name.strip()
    if platform == "reddit":
        n = re.sub(r"^(https?://)?(www\.|old\.)?reddit\.com/", "", n, flags=re.IGNORECASE)
        n = re.sub(r"^/?r/", "", n, flags=re.IGNORECASE).strip("/").split("/")[0]
    if platform in ("forum", "substack"):
        n = re.sub(r"^https?://", "", n, flags=re.IGNORECASE).strip("/")
    return n[:160]


def _target_config(data: dict[str, Any], base: dict[str, Any] | None = None) -> dict[str, Any]:
    cfg = dict(base or {})
    if "platform" in data:
        plat = str(data.get("platform") or "").strip().lower()
        if plat not in TARGET_PLATFORMS:
            raise ValueError(f"Unknown community type '{plat}'. Pick one of: {', '.join(TARGET_PLATFORMS)}")
        cfg["platform"] = plat
    plat = cfg.get("platform", "forum")
    if "name" in data:
        cfg["name"] = _normalise_target_name(plat, str(data.get("name") or ""))
    if "url" in data:
        cfg["url"] = str(data.get("url") or "").strip()[:1000]
    if "manual" in data:
        cfg["manual"] = bool(data.get("manual"))
    if not TARGET_PLATFORMS[plat]["search"]:
        cfg["manual"] = True  # FB groups, LinkedIn groups, Discord: manual only, never searched or scraped
    cfg.setdefault("manual", False)
    if "cadence" in data:
        cad = str(data.get("cadence") or "daily")
        cfg["cadence"] = cad if cad in CADENCES else "daily"
    cfg.setdefault("cadence", "daily")
    if "services" in data:
        cfg["services"] = _clean_list(data.get("services"))
    if "notes" in data:
        cfg["notes"] = str(data.get("notes") or "")[:1000]
    cfg.setdefault("checks", [])
    return cfg


def create_target(db: Session, client_id: str, data: dict[str, Any]) -> SourceRecord:
    cid = require_client_id(client_id)
    if not data.get("platform"):
        raise ValueError("Pick the community type (Reddit, X, Quora, LinkedIn group, Facebook group ...).")
    cfg = _target_config(data)
    plat = cfg.get("platform", "forum")
    if not cfg.get("name"):
        if TARGET_PLATFORMS.get(plat, {}).get("search") and not cfg.get("manual"):
            cfg["name"] = f"All of {TARGET_PLATFORMS[plat]['label']}"
        else:
            raise ValueError("Give the community a name, for example the group or subreddit name.")
    row = SourceRecord(client_id=cid, pillar=PILLAR, source_type=SRC_TARGET, query=cfg["name"], schedule=cfg["cadence"], active=bool(data.get("active", True)), config_json=cfg)
    db.add(row)
    db.flush()
    return row


def update_target(db: Session, client_id: str, target_id: int, data: dict[str, Any]) -> SourceRecord:
    row = get_target(db, client_id, target_id)
    cfg = _target_config(data, row.config_json or {})
    row.config_json = cfg
    row.query = cfg.get("name", row.query)
    row.schedule = cfg.get("cadence", row.schedule)
    if "active" in data:
        row.active = bool(data["active"])
    db.flush()
    return row


def delete_target(db: Session, client_id: str, target_id: int) -> None:
    row = get_target(db, client_id, target_id)
    db.delete(row)
    db.flush()


# ---------------------------------------------------------------- query builder


@dataclass
class SearchQuery:
    q: str
    keyword: str
    sites: list[str]
    watchlist_id: int | None = None
    watchlist_name: str = ""
    service: str = ""
    freshness_days: int = 7
    negative_keywords: list[str] = field(default_factory=list)
    variant: str = "exact"

    @property
    def brave_freshness(self) -> str:
        if self.freshness_days <= 1:
            return "pd"
        if self.freshness_days <= 7:
            return "pw"
        if self.freshness_days <= 31:
            return "pm"
        return "py"

    @property
    def tavily_time_range(self) -> str:
        if self.freshness_days <= 1:
            return "day"
        if self.freshness_days <= 7:
            return "week"
        if self.freshness_days <= 31:
            return "month"
        return "year"

    def as_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["brave_freshness"] = self.brave_freshness
        d["tavily_time_range"] = self.tavily_time_range
        return d


def site_filter_for_target(cfg: dict[str, Any]) -> str:
    """Return the ``site:`` filter for one searchable target, or '' if it cannot be searched."""
    if not is_searchable(cfg):
        return ""
    plat = cfg.get("platform", "")
    name = str(cfg.get("name", "")).strip()
    url = str(cfg.get("url", "")).strip()
    if plat == "reddit":
        if not name or name.lower().startswith("all of ") or name.lower() in ("all", "global"):
            return "site:reddit.com"
        return f"site:reddit.com/r/{name}"
    if plat == "x":
        return "site:x.com"
    if plat == "quora":
        if url and re.match(r"^https?://([a-z0-9-]+)\.quora\.com", url, re.IGNORECASE):
            return "site:" + re.sub(r"^https?://", "", url, flags=re.IGNORECASE).split("/")[0].lower()
        return "site:quora.com"
    if plat == "linkedin":
        return "site:linkedin.com/posts"
    if plat == "substack":
        if not url and (not name or name.lower().startswith("all of ") or name.lower() in ("all", "global")):
            return "site:substack.com"
        host = re.sub(r"^https?://", "", url or name, flags=re.IGNORECASE).split("/")[0].lower()
        if host and "." not in host:
            host = f"{host}.substack.com"
        return f"site:{host}" if host else "site:substack.com"
    if plat == "indiehackers":
        return "site:indiehackers.com"
    if plat == "hackernews":
        return "site:news.ycombinator.com"
    if plat == "stackoverflow":
        host = re.sub(r"^https?://", "", url, flags=re.IGNORECASE).split("/")[0].lower() if url else "stackoverflow.com"
        return f"site:{host}"
    if plat == "forum":
        host = re.sub(r"^https?://", "", url or name, flags=re.IGNORECASE).split("/")[0].lower()
        return f"site:{host}" if host and "." in host else ""
    return ""


DEFAULT_SITES: tuple[str, ...] = ("site:reddit.com", "site:quora.com", "site:linkedin.com/posts", "site:indiehackers.com")


def phrase_variants(keyword: str, enabled: bool = True) -> list[tuple[str, str]]:
    """Exact phrase first, then up to two buyer-intent variants (cheap and precise)."""
    kw = keyword.strip().strip('"')
    out: list[tuple[str, str]] = [("exact", f'"{kw}"')]
    if not enabled:
        return out
    low = kw.lower()
    if not low.startswith(INTENT_PREFIXES):
        out.append(("looking_for", f'"looking for" "{kw}"'))
        out.append(("recommend", f'"{kw}" recommend OR hire'))
    return out


def _chunk(items: list[str], size: int) -> list[list[str]]:
    return [items[i : i + size] for i in range(0, len(items), size)] or [[]]


def build_queries(
    watchlists: list[dict[str, Any]],
    targets: list[dict[str, Any]],
    *,
    default_freshness_days: int = 7,
) -> list[SearchQuery]:
    """Turn watchlists + searchable community targets into site-filtered search API queries.

    Ordering is priority order: every keyword's exact phrase across all site groups comes before any
    variant, so a daily budget cap cuts the least precise queries first.
    """
    searchable = [t for t in targets if t.get("active", True) and is_searchable(t)]
    exact: list[SearchQuery] = []
    variants: list[SearchQuery] = []
    seen: set[str] = set()
    for wl in watchlists:
        if not wl.get("active", True):
            continue
        service = str(wl.get("service", ""))
        wl_platforms = set(wl.get("platforms") or [])
        own_targets = [
            t for t in searchable
            if (not t.get("services") or not service or service in t.get("services", []))
            and (not wl_platforms or t.get("platform") in wl_platforms)
        ]
        sites = sorted({s for s in (site_filter_for_target(t) for t in own_targets) if s})
        if not sites:
            sites = list(DEFAULT_SITES)
        negatives = [n for n in wl.get("negative_keywords", []) if n]
        neg_part = " ".join(f'-"{n}"' if " " in n else f"-{n}" for n in negatives[:8])
        fresh = int(wl.get("freshness_days") or default_freshness_days)
        for kw in wl.get("keywords", []):
            for variant, phrase in phrase_variants(kw, bool(wl.get("phrase_variants", True))):
                for group in _chunk(sites, MAX_SITES_PER_QUERY):
                    site_part = "(" + " OR ".join(group) + ")" if len(group) > 1 else (group[0] if group else "")
                    q = " ".join(p for p in (site_part, phrase, neg_part) if p).strip()
                    if q in seen:
                        continue
                    seen.add(q)
                    sq = SearchQuery(
                        q=q,
                        keyword=kw,
                        sites=list(group),
                        watchlist_id=wl.get("id"),
                        watchlist_name=str(wl.get("name", "")),
                        service=service,
                        freshness_days=fresh,
                        negative_keywords=negatives,
                        variant=variant,
                    )
                    (exact if variant == "exact" else variants).append(sq)
    return exact + variants


def build_client_queries(db: Session, client_id: str) -> list[SearchQuery]:
    settings = get_settings(db, client_id)
    wls = [watchlist_to_dict(w) for w in list_watchlists(db, client_id, active_only=True)]
    tgts = [{**(t.config_json or {}), "active": t.active} for t in list_targets(db, client_id, active_only=True)]
    return build_queries(wls, tgts, default_freshness_days=int(settings.get("freshness_days", 7)))
