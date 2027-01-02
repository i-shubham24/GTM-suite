"""Profiles (Half A: get listed): per-platform drafts within character limits, approve -> copy-ready,
monthly listing-health checklist tasks.

Profile Writer drafts from the Business Profile only (services, ICPs, real case studies). Prices are never
invented: Fiverr package prices stay empty unless the Business Profile has them. Nothing here edits a
platform; a person pastes the approved text.

Character limits are the platforms' published limits as we know them in Dec 2026; each spec carries a
``limit_note`` so the team re-checks them on the platform.
"""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy.orm import Session

from core.ai.runner import HelperRunner
from core.db.models import SourceRecord
from core.models.scope import require_client_id, scoped_select
from pillars.jobs.jobs_flow.common import (
    OWNER,
    PILLAR,
    SRC_PROFILE,
    clean_copy,
    iso,
    utcnow,
)

# field kinds: text (one string) | tags (list of short strings) | packages (Fiverr tiers)
PLATFORM_SPECS: dict[str, dict[str, Any]] = {
    "upwork": {
        "label": "Upwork", "edit_url": "https://www.upwork.com/freelancers/settings/profile",
        "fields": [
            {"key": "title", "label": "Profile title", "kind": "text", "limit": 70},
            {"key": "overview", "label": "Overview", "kind": "text", "limit": 5000},
            {"key": "skills", "label": "Skills", "kind": "tags", "limit": 15, "item_limit": 40},
        ],
        "health": ["Profile 100% complete", "Portfolio has 3+ items with results", "Job success score checked", "Response time under 24 h", "Specialized profile per service"],
    },
    "fiverr": {
        "label": "Fiverr gig", "edit_url": "https://www.fiverr.com/users/me/manage_gigs",
        "fields": [
            {"key": "gig_title", "label": "Gig title", "kind": "text", "limit": 80},
            {"key": "description", "label": "Gig description", "kind": "text", "limit": 1200},
            {"key": "packages", "label": "Packages (one-time + monthly)", "kind": "packages", "limit": 3, "item_limit": 100},
            {"key": "tags", "label": "Search tags", "kind": "tags", "limit": 5, "item_limit": 20},
            {"key": "faq", "label": "FAQ", "kind": "text", "limit": 1200},
        ],
        "health": ["Gig has 3 packages", "Monthly maintenance package listed", "Gig images and video present", "Response rate above 90%", "Reviews replied to"],
    },
    "freelancer": {
        "label": "Freelancer.com", "edit_url": "https://www.freelancer.com/dashboard/profile",
        "fields": [
            {"key": "headline", "label": "Professional headline", "kind": "text", "limit": 50},
            {"key": "summary", "label": "Summary", "kind": "text", "limit": 3000},
            {"key": "skills", "label": "Skills", "kind": "tags", "limit": 20, "item_limit": 40},
        ],
        "health": ["Profile verified", "Portfolio items added", "Skills match our services", "Preferred freelancer status checked"],
    },
    "toptal": {
        "label": "Toptal application", "edit_url": "https://www.toptal.com/talent/apply",
        "fields": [
            {"key": "bio", "label": "Short bio", "kind": "text", "limit": 600},
            {"key": "checklist", "label": "Application checklist", "kind": "text", "limit": 1500},
        ],
        "health": ["Application stage noted", "Screening call booked", "Portfolio links ready"],
    },
    "clutch": {
        "label": "Clutch", "edit_url": "https://clutch.co/profile",
        "fields": [
            {"key": "tagline", "label": "Tagline", "kind": "text", "limit": 50},
            {"key": "summary", "label": "Company summary", "kind": "text", "limit": 2000},
            {"key": "service_focus", "label": "Service focus", "kind": "tags", "limit": 6, "item_limit": 60},
        ],
        "health": ["Service focus percentages set", "At least 1 new verified review this quarter", "Portfolio updated"],
    },
    "goodfirms": {
        "label": "GoodFirms", "edit_url": "https://www.goodfirms.co/",
        "fields": [
            {"key": "summary", "label": "Company summary", "kind": "text", "limit": 1000},
            {"key": "services", "label": "Services", "kind": "tags", "limit": 8, "item_limit": 60},
        ],
        "health": ["Services listed", "Reviews requested", "Portfolio added"],
    },
    "google_business": {
        "label": "Google Business Profile", "edit_url": "https://business.google.com/",
        "fields": [
            {"key": "description", "label": "Business description", "kind": "text", "limit": 750},
            {"key": "services", "label": "Services", "kind": "tags", "limit": 10, "item_limit": 120},
        ],
        "health": ["Hours and categories correct", "1 post this month", "New reviews answered", "Photos added this quarter"],
    },
    "peopleperhour": {
        "label": "PeoplePerHour", "edit_url": "https://www.peopleperhour.com/dashboard",
        "fields": [
            {"key": "headline", "label": "Profile headline", "kind": "text", "limit": 60},
            {"key": "about", "label": "About", "kind": "text", "limit": 2000},
            {"key": "skills", "label": "Skills", "kind": "tags", "limit": 10, "item_limit": 40},
            {"key": "offer_title", "label": "Fixed-price offer title", "kind": "text", "limit": 100},
            {"key": "offer_description", "label": "Fixed-price offer description", "kind": "text", "limit": 1500},
        ],
        "health": ["Profile approved by PeoplePerHour", "Portfolio has 3+ items", "A fixed-price offer is live", "Project alerts on and landing in Gmail"],
        "limit_note": "PeoplePerHour limits are our estimate (not yet checked on the site); re-check when the account is made.",
    },
    "contra": {
        "label": "Contra", "edit_url": "https://contra.com/",
        "fields": [
            {"key": "headline", "label": "Headline", "kind": "text", "limit": 80},
            {"key": "bio", "label": "Bio", "kind": "text", "limit": 600},
            {"key": "services", "label": "Services", "kind": "tags", "limit": 10, "item_limit": 40},
        ],
        "health": ["Profile has 3+ projects", "At least one service with a starting price", "Opportunity emails on and landing in Gmail"],
        "limit_note": "Contra limits are our estimate (not yet checked on the site); re-check when the account is made.",
    },
    "designrush": {
        "label": "DesignRush", "edit_url": "https://www.designrush.com/",
        "fields": [
            {"key": "tagline", "label": "Tagline", "kind": "text", "limit": 60},
            {"key": "description", "label": "Agency description", "kind": "text", "limit": 2000},
            {"key": "services", "label": "Services", "kind": "tags", "limit": 8, "item_limit": 60},
        ],
        "health": ["Services and budgets set", "Portfolio items added", "Reviews requested this quarter"],
        "limit_note": "DesignRush limits are our estimate (not yet checked on the site); re-check when the listing is made.",
    },
    "linkedin_page": {
        "label": "LinkedIn company page", "edit_url": "https://www.linkedin.com/company/admin/",
        "fields": [
            {"key": "tagline", "label": "Tagline", "kind": "text", "limit": 120},
            {"key": "about", "label": "About", "kind": "text", "limit": 2000},
            {"key": "specialties", "label": "Specialties", "kind": "tags", "limit": 20, "item_limit": 40},
        ],
        "health": ["About section current", "Featured case study post", "Team members linked", "Posted at least twice this month"],
    },
}
LIMIT_NOTE = "Limits as published in Dec 2026; re-check on the platform if it rejects the text."


def _profile_facts(client_id: str) -> dict[str, Any]:
    from core.knowledge_base import KnowledgeBase, is_placeholder_text

    kb = KnowledgeBase()
    p = kb.get_entity(client_id)
    services = [
        {"id": s.id, "name": re.sub(r"\(.*?\)", "", s.name).strip(), "billing": s.billing_model,
         "description": "" if is_placeholder_text(s.description) else s.description,
         "keywords": [k for k in s.keywords if not is_placeholder_text(k)]}
        for s in p.service_lines
    ]
    cases = [{"title": c.title, "service_line": c.service_line, "outcome": c.outcome_metric} for c in kb.usable_case_studies(client_id)]
    icps = [i.name for i in p.icps if not is_placeholder_text(i.name)]
    regions = [r for r in p.target_regions if not is_placeholder_text(r)]
    prices = dict(((p.model_extra or {}) if hasattr(p, "model_extra") else {}).get("prices", {}) or {})
    return {"name": p.name, "tagline": "" if is_placeholder_text(p.tagline) else p.tagline, "services": services, "cases": cases, "icps": icps, "regions": regions, "prices": prices}


def _trim(text: str, limit: int) -> tuple[str, bool]:
    t = clean_copy(text)
    if len(t) <= limit:
        return t, False
    cut = t[: limit - 1]
    cut = cut[: cut.rfind(" ")] if " " in cut else cut
    return cut.rstrip(" ,.;:") + ".", True


def _practice_fields(platform: str, f: dict[str, Any]) -> dict[str, Any]:
    """Deterministic drafts from Business Profile facts only (used in Practice mode or when AI leaves a field out)."""
    svcs = f["services"] or [{"name": "Web development", "keywords": [], "description": "", "billing": ""}]
    names = [s["name"] for s in svcs]
    main = names[0]
    kw = [k for s in svcs for k in s["keywords"]][:20]
    proof = [c["outcome"] for c in f["cases"]][:3]
    who = ", ".join(f["icps"][:2]) or "growing businesses"
    regions = ", ".join(f["regions"][:4])
    lines_services = "\n".join(f"- {s['name']}: {s['description'][:160]}" if s["description"] else f"- {s['name']}" for s in svcs[:4])
    lines_proof = "\n".join(f"- {o}" for o in proof)
    overview = (
        f"We help {who} keep their websites fast, stable and growing.\n\nWhat we do:\n{lines_services}\n\n"
        + (f"Recent results:\n{lines_proof}\n\n" if proof else "")
        + "Every build can continue on a monthly support plan (AMC) so updates, speed and security stay looked after."
        + (f"\n\nWe work with clients in {regions}." if regions else "")
    )
    short = f"{main} with monthly support for {who}"
    out: dict[str, Any] = {}
    if platform == "upwork":
        out = {"title": f"{main} | Monthly support (AMC)", "overview": overview, "skills": kw[:15] or names}
    elif platform == "fiverr":
        out = {
            "gig_title": f"I will handle your {main.lower()} with monthly support",
            "description": overview,
            "packages": [
                {"name": "Basic", "kind": "one-time", "description": f"Audit and fix for one {main.lower()} issue, with a short report.", "price": f["prices"].get("basic", "")},
                {"name": "Standard", "kind": "one-time", "description": "Full audit, fixes on a staging copy, launch and handover notes.", "price": f["prices"].get("standard", "")},
                {"name": "Monthly care", "kind": "monthly", "description": "Monthly updates, speed and uptime checks, and fixes as needed.", "price": f["prices"].get("monthly", "")},
            ],
            "tags": [k[:20] for k in kw[:5]] or [n[:20] for n in names[:5]],
            "faq": "Do you offer ongoing support?\nYes. The Monthly care package covers updates, checks and fixes every month.\n\nCan you work on my existing site?\nYes. We start with an audit on a staging copy so your live site is safe.",
        }
    elif platform == "freelancer":
        out = {"headline": short, "summary": overview, "skills": kw[:20] or names}
    elif platform == "toptal":
        out = {
            "bio": f"Team lead for {main.lower()} projects. " + (f"Recent result: {proof[0]}" if proof else "Focus on fast, stable sites with monthly support."),
            "checklist": "1. English and soft-skills screening call\n2. Timed technical test\n3. Live technical interview\n4. Test project\n5. Portfolio links and 2 references ready",
        }
    elif platform == "clutch":
        out = {"tagline": short, "summary": overview, "service_focus": names[:6]}
    elif platform == "goodfirms":
        out = {"summary": overview, "services": names[:8]}
    elif platform == "google_business":
        out = {"description": overview, "services": names[:10]}
    elif platform == "linkedin_page":
        out = {"tagline": short, "about": overview, "specialties": kw[:20] or names}
    elif platform == "peopleperhour":
        out = {
            "headline": short, "about": overview, "skills": kw[:10] or names[:10],
            "offer_title": f"I will fix and maintain your {main.lower()}",
            "offer_description": f"A fixed-price {main.lower()} fix with a short report, then optional monthly support (AMC) for updates, speed and security."
            + (f"\n\nRecent result: {proof[0]}" if proof else ""),
        }
    elif platform == "contra":
        out = {
            "headline": short,
            "bio": f"We help {who} with {', '.join(n.lower() for n in names[:3])}. Every project can continue on a monthly support plan."
            + (f" Recent result: {proof[0]}" if proof else ""),
            "services": names[:10],
        }
    elif platform == "designrush":
        out = {"tagline": short, "description": overview, "services": names[:8]}
    return out


def validate_fields(platform: str, fields: dict[str, Any]) -> tuple[list[dict[str, str]], list[str]]:
    """Plain-code checks: char limits per field, tag counts, placeholders, em dashes, invented prices."""
    from core.knowledge_base import is_placeholder_text

    spec = PLATFORM_SPECS[platform]
    v: list[dict[str, str]] = []
    warnings: list[str] = []
    for fs in spec["fields"]:
        val = fields.get(fs["key"])
        if fs["kind"] == "text":
            text = str(val or "")
            if not text.strip():
                v.append({"code": "missing", "message": f"{fs['label']} is empty."})
            if len(text) > fs["limit"]:
                v.append({"code": "char_limit", "message": f"{fs['label']}: {len(text)} characters; the limit is {fs['limit']}."})
            if "\u2014" in text or "\u2013" in text:
                v.append({"code": "em_dash", "message": f"{fs['label']} has an em or en dash."})
            if is_placeholder_text(text):
                v.append({"code": "placeholder", "message": f"{fs['label']} still has placeholder text."})
        elif fs["kind"] == "tags":
            items = list(val or [])
            if len(items) > fs["limit"]:
                v.append({"code": "tag_limit", "message": f"{fs['label']}: {len(items)} items; the limit is {fs['limit']}."})
            for t in items:
                if len(str(t)) > fs.get("item_limit", 60):
                    v.append({"code": "char_limit", "message": f"'{str(t)[:30]}' is longer than {fs.get('item_limit', 60)} characters."})
        elif fs["kind"] == "packages":
            pk = list(val or [])
            if len(pk) > fs["limit"]:
                v.append({"code": "tag_limit", "message": f"{len(pk)} packages; Fiverr allows {fs['limit']}."})
            if not any(str(p.get("kind")) == "monthly" for p in pk):
                v.append({"code": "monthly_package", "message": "Add a monthly package (one-time + monthly tiers)."})
            for p in pk:
                if len(str(p.get("description", ""))) > fs.get("item_limit", 100):
                    v.append({"code": "char_limit", "message": f"Package '{p.get('name')}' description is over {fs.get('item_limit', 100)} characters."})
                if not str(p.get("price", "")).strip():
                    warnings.append(f"Package '{p.get('name')}' has no price: set it on Fiverr (prices are never invented).")
    return v, warnings


def _row(db: Session, client_id: str, platform: str) -> SourceRecord | None:
    return db.scalars(scoped_select(SourceRecord, client_id, SourceRecord.pillar == PILLAR, SourceRecord.source_type == SRC_PROFILE, SourceRecord.query == platform)).first()


def profile_dict(row: SourceRecord) -> dict[str, Any]:
    cfg = row.config_json or {}
    platform = row.query
    spec = PLATFORM_SPECS.get(platform, {})
    fields = cfg.get("fields", {})
    counts = {fs["key"]: (len(str(fields.get(fs["key"], ""))) if fs["kind"] == "text" else len(list(fields.get(fs["key"]) or []))) for fs in spec.get("fields", [])}
    return {
        "id": row.id, "platform": platform, "label": spec.get("label", platform), "edit_url": spec.get("edit_url", ""),
        "field_specs": spec.get("fields", []), "fields": fields, "counts": counts, "status": cfg.get("status", "draft"),
        "violations": cfg.get("violations", []), "warnings": cfg.get("warnings", []), "ai_mode": cfg.get("ai_mode", "practice"),
        "origin": "manual" if cfg.get("edited") else "sample" if cfg.get("ai_mode") == "practice" else "live",
        "send_mode": "manual" if cfg.get("pasted_at") else "not_sent", "versions": len(cfg.get("versions", [])),
        "approved_by": cfg.get("approved_by", ""), "approved_at": cfg.get("approved_at"), "pasted_at": cfg.get("pasted_at"),
        "updated_at": cfg.get("updated_at"), "limit_note": spec.get("limit_note", LIMIT_NOTE), "health_items": spec.get("health", []),
    }


def draft_profile(db: Session, client_id: str, platform: str, *, note: str = "", prefer_real: bool = True, runner: HelperRunner | None = None) -> dict[str, Any]:
    cid = require_client_id(client_id)
    if platform not in PLATFORM_SPECS:
        raise ValueError(f"Unknown platform '{platform}'. Pick one of: {', '.join(PLATFORM_SPECS)}.")
    spec = PLATFORM_SPECS[platform]
    facts = _profile_facts(cid)
    payload = {
        "platform": platform, "platform_label": spec["label"],
        "fields": [{"key": f["key"], "label": f["label"], "kind": f["kind"], "limit": f["limit"]} for f in spec["fields"]],
        "services": facts["services"], "case_studies": facts["cases"], "icps": facts["icps"], "regions": facts["regions"],
        "rules": "Stay within each limit. Use only these facts. No invented numbers or prices. No em dashes. Plain words.",
        "title": f"{spec['label']} profile for {facts['name']}",
    }
    if note.strip():
        payload["fix_note"] = note.strip()[:500]
    run = runner or HelperRunner(db, cid)
    out, ai_mode, ai_warnings = run.run_with_meta("profile_writer", payload, prefer_real=prefer_real)
    base = _practice_fields(platform, facts)
    fields: dict[str, Any] = dict(base)
    if ai_mode == "real":
        for item in out.get("items") or []:
            key = str(item.get("key") or "")
            if key in base and item.get("value") not in (None, "", []):
                fields[key] = item.get("value")
    warnings: list[str] = list(ai_warnings)
    for fs in spec["fields"]:
        if fs["kind"] == "text":
            fields[fs["key"]], trimmed = _trim(str(fields.get(fs["key"], "")), fs["limit"])
            if trimmed:
                warnings.append(f"{fs['label']} was trimmed to fit {fs['limit']} characters.")
        elif fs["kind"] == "tags":
            fields[fs["key"]] = [clean_copy(str(t))[: fs.get("item_limit", 60)] for t in list(fields.get(fs["key"]) or [])][: fs["limit"]]
    if not facts["cases"]:
        warnings.append("No real case study in the Business Profile yet; profiles convert better with one.")
    violations, vwarn = validate_fields(platform, fields)
    warnings += vwarn
    row = _row(db, cid, platform)
    if row is None:
        row = SourceRecord(client_id=cid, pillar=PILLAR, source_type=SRC_PROFILE, query=platform, schedule="monthly", config_json={})
        db.add(row)
    cfg = dict(row.config_json or {})
    cfg.update({
        "fields": fields, "status": "draft", "ai_mode": ai_mode, "violations": violations, "warnings": warnings, "edited": False,
        "versions": [*list(cfg.get("versions") or []), {"at": iso(utcnow()), "fields": fields}][-5:], "updated_at": iso(utcnow()),
        "approved_by": "", "approved_at": None,
    })
    row.config_json = cfg
    db.flush()
    return profile_dict(row)


def edit_profile(db: Session, client_id: str, platform: str, fields: dict[str, Any], *, by: str = "operator") -> dict[str, Any]:
    row = _row(db, require_client_id(client_id), platform)
    if row is None:
        raise KeyError(f"No {platform} profile draft yet")
    cfg = dict(row.config_json or {})
    merged = {**cfg.get("fields", {}), **{k: (clean_copy(v) if isinstance(v, str) else v) for k, v in fields.items() if k in {f['key'] for f in PLATFORM_SPECS[platform]['fields']}}}
    violations, warnings = validate_fields(platform, merged)
    cfg.update({"fields": merged, "violations": violations, "warnings": warnings, "edited": True, "edited_by": by, "status": "draft", "updated_at": iso(utcnow())})
    row.config_json = cfg
    db.flush()
    return profile_dict(row)


def approve_profile(db: Session, client_id: str, platform: str, *, by: str = "operator") -> dict[str, Any]:
    row = _row(db, require_client_id(client_id), platform)
    if row is None:
        raise KeyError(f"No {platform} profile draft yet")
    cfg = dict(row.config_json or {})
    violations, _ = validate_fields(platform, cfg.get("fields", {}))
    if violations:
        raise ValueError("Fix these first: " + "; ".join(v["message"] for v in violations[:3]))
    cfg.update({"status": "approved", "approved_by": by, "approved_at": iso(utcnow())})
    row.config_json = cfg
    db.flush()
    return profile_dict(row)


def mark_pasted(db: Session, client_id: str, platform: str, *, by: str = "operator") -> dict[str, Any]:
    row = _row(db, require_client_id(client_id), platform)
    if row is None:
        raise KeyError(f"No {platform} profile draft yet")
    cfg = dict(row.config_json or {})
    if cfg.get("status") != "approved":
        raise ValueError("Approve the profile before marking it as pasted.")
    cfg.update({"pasted_at": iso(utcnow()), "pasted_by": by, "status": "live"})
    row.config_json = cfg
    db.flush()
    return profile_dict(row)


def list_profiles(db: Session, client_id: str) -> list[dict[str, Any]]:
    cid = require_client_id(client_id)
    rows = {r.query: r for r in db.scalars(scoped_select(SourceRecord, cid, SourceRecord.pillar == PILLAR, SourceRecord.source_type == SRC_PROFILE)).all()}
    out = []
    for platform, spec in PLATFORM_SPECS.items():
        if platform in rows:
            out.append(profile_dict(rows[platform]))
        else:
            out.append({"id": None, "platform": platform, "label": spec["label"], "edit_url": spec["edit_url"], "field_specs": spec["fields"], "fields": {}, "counts": {},
                        "status": "not_started", "violations": [], "warnings": [], "ai_mode": "none", "origin": "manual", "send_mode": "not_sent", "versions": 0,
                        "approved_by": "", "approved_at": None, "pasted_at": None, "updated_at": None, "limit_note": spec.get("limit_note", LIMIT_NOTE), "health_items": spec["health"]})
    return out


def create_monthly_health_tasks(db: Session, client_id: str, *, now: Any = None, platforms: list[str] | None = None) -> dict[str, Any]:
    """Scheduler entry point (1st of the month): one listing-health checklist task per platform. Idempotent per month."""
    from datetime import timedelta

    from pillars.jobs.jobs_flow.team_tasks import create_task

    cid = require_client_id(client_id)
    cur = now or utcnow()
    month = cur.strftime("%Y-%m")
    created = 0
    for platform in platforms or list(PLATFORM_SPECS):
        spec = PLATFORM_SPECS[platform]
        checklist = [{"key": f"c{i}", "label": label, "done": False} for i, label in enumerate(spec["health"])]
        _row, new = create_task(
            db, cid, pillar=PILLAR, kind="listing_health", owner=OWNER, ref=f"profile:{platform}",
            title=f"Monthly listing check: {spec['label']}", due_at=cur + timedelta(days=7),
            details={"platform": platform, "edit_url": spec["edit_url"], "month": month}, checklist=checklist,
            dedupe_key=f"health:{platform}:{month}",
        )
        created += int(new)
    return {"month": month, "created": created, "platforms": len(platforms or PLATFORM_SPECS)}
