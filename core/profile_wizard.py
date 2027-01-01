"""Business Profile wizard: a guided, step-by-step editor for what every AI helper knows about a client.

Six steps (What / Why / Who from the founder's notebook):
  1. basics     name, tagline, website, portfolio, booking link, sender names, regions   (YAML)
  2. services   service lines + pricing guidance per service                          (YAML + DB)
  3. who        ideal customer profiles: pains, offer, buying signals                  (YAML)
  4. proof      case studies with real numbers                                         (YAML)
  5. questions  top buyer questions with approved short answers                        (DB)
  6. rules      do-not-offer list, tone rules, banned phrases, link policy             (YAML + DB)

YAML fields live in config/entities/<client>.yaml (validated by EntityProfile before saving).
Pricing and buyer questions live in entities.offer_profile_json; the do-not-offer list in
entities.do_not_offer_json. HelperRunner puts all of it into every AI prompt.
"""

from __future__ import annotations

import re
from typing import Any

import yaml
from sqlalchemy.orm import Session

from core.db.models import EntityRecord
from core.knowledge_base import EntityProfile, KnowledgeBase
from core.models.scope import require_client_id

SECTIONS: tuple[str, ...] = ("basics", "services", "who", "proof", "questions", "rules")
SECTION_LABELS: dict[str, str] = {
    "basics": "Basics",
    "services": "Services & pricing",
    "who": "Who we sell to",
    "proof": "Proof (case studies)",
    "questions": "Top buyer questions",
    "rules": "Rules",
}
PLACEHOLDER = re.compile(r"\[(customize|todo|tbd|fill)[^\]]*\]", re.IGNORECASE)
MIN_QUESTIONS = 10


class ProfileError(ValueError):
    pass


def _clean_list(values: Any, limit: int = 50) -> list[str]:
    if isinstance(values, str):
        values = [v for v in re.split(r"[\n,]", values)]
    out: list[str] = []
    for v in values or []:
        s = str(v).strip()
        if s and s not in out:
            out.append(s[:300])
    return out[:limit]


def _slug(text: str, prefix: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", (text or "").lower()).strip("_")[:40]
    return f"{prefix}_{s}" if s else prefix


def _entity(db: Session, cid: str) -> EntityRecord:
    ent = db.get(EntityRecord, cid)
    if ent is None:
        raise ProfileError(f"Unknown client '{cid}'.")
    return ent


def _raw_yaml(kb: KnowledgeBase, cid: str) -> dict[str, Any]:
    raw = yaml.safe_load(kb.get_entity_yaml(cid)) or {}
    if not isinstance(raw, dict):
        raise ProfileError("Client profile file is not a mapping.")
    return raw


def _save_yaml(kb: KnowledgeBase, cid: str, raw: dict[str, Any]) -> EntityProfile:
    EntityProfile.model_validate(raw)  # fail before touching the file
    text = yaml.safe_dump(raw, sort_keys=False, allow_unicode=True, width=110)
    return kb.save_entity_yaml(cid, text)


# ----------------------------------------------------------------------------- read


def get_profile(db: Session, client_id: str) -> dict[str, Any]:
    cid = require_client_id(client_id)
    kb = KnowledgeBase()
    p = kb.get_entity(cid)
    ent = _entity(db, cid)
    offer = dict(ent.offer_profile_json or {})
    pricing = dict(offer.get("pricing") or {})
    data = {
        "basics": {
            "name": p.name,
            "tagline": p.tagline,
            "product_name": p.product_name,
            "website_url": p.website_url,
            "portfolio_url": p.portfolio_url,
            "calendar_url": p.calendar_url,
            "sender_names": list(p.sender_names),
            "target_regions": list(p.target_regions),
        },
        "services": {
            "service_lines": [
                {
                    "id": s.id,
                    "name": s.name,
                    "billing_model": s.billing_model,
                    "description": s.description,
                    "keywords": list(s.keywords),
                    "price_guide": str((pricing.get(s.id) or {}).get("price_guide", "")),
                    "share_price": bool((pricing.get(s.id) or {}).get("share_price", False)),
                }
                for s in p.service_lines
            ],
        },
        "who": {
            "icps": [
                {"id": i.id, "name": i.name, "regions": list(i.regions), "pain_points": list(i.pain_points), "offer": i.offer, "buying_signals": list(i.buying_signals)}
                for i in p.icps
            ],
        },
        "proof": {
            "case_studies": [
                {
                    "id": c.id, "title": c.title, "service_line": c.service_line, "client_archetype": c.client_archetype,
                    "problem": c.problem, "solution": c.solution, "outcome_metric": c.outcome_metric,
                    "tags": list(c.tags), "approved_for_public": c.approved_for_public,
                }
                for c in p.case_studies
            ],
        },
        "questions": {"buyer_questions": list(offer.get("buyer_questions") or [])},
        "rules": {
            "do_not_offer": list(ent.do_not_offer_json or []),
            "tone_rules": list(p.brand_voice.tone_rules),
            "banned_phrases": list(p.brand_voice.banned_phrases),
            "link_policy": p.brand_voice.link_policy,
            "cta_style": p.brand_voice.cta_style,
            "persona": p.brand_voice.persona,
        },
    }
    checks = completeness(data)
    return {"client_id": cid, "sections": data, "labels": SECTION_LABELS, **checks}


def completeness(data: dict[str, Any]) -> dict[str, Any]:
    """Per-step status and the concrete things still missing."""
    missing: dict[str, list[str]] = {s: [] for s in SECTIONS}
    b = data["basics"]
    if not b["calendar_url"]:
        missing["basics"].append("Booking link (calendar URL): writers never invent one, so replies cannot offer a call.")
    if not b["sender_names"]:
        missing["basics"].append("Sender names: who replies may be signed by.")
    if not b["website_url"]:
        missing["basics"].append("Website URL.")
    if not b["target_regions"]:
        missing["basics"].append("Target regions.")
    svcs = data["services"]["service_lines"]
    if not svcs:
        missing["services"].append("At least one service.")
    no_price = [s["name"] for s in svcs if not s["price_guide"].strip()]
    if no_price:
        missing["services"].append(f"Pricing guide for: {', '.join(no_price)}.")
    icps = data["who"]["icps"]
    if not icps:
        missing["who"].append("At least one ideal customer profile.")
    for i in icps:
        if len(i["pain_points"]) < 2:
            missing["who"].append(f"{i['name']}: add at least 2 pain points.")
        if not i["buying_signals"]:
            missing["who"].append(f"{i['name']}: add buying signals (what they say when they are ready to buy).")
    cases = data["proof"]["case_studies"]
    if len(cases) < 2:
        missing["proof"].append("At least 2 case studies.")
    for c in cases:
        if PLACEHOLDER.search(" ".join([c["title"], c["outcome_metric"]])):
            missing["proof"].append(f"'{PLACEHOLDER.sub('', c['title']).strip()}': replace the placeholder with real numbers.")
    qs = [q for q in data["questions"]["buyer_questions"] if str(q.get("question", "")).strip()]
    if len(qs) < MIN_QUESTIONS:
        missing["questions"].append(f"Add the top {MIN_QUESTIONS} buyer questions ({len(qs)} so far).")
    unanswered = [q["question"] for q in qs if not str(q.get("answer", "")).strip()]
    if unanswered:
        missing["questions"].append(f"{len(unanswered)} question(s) still need an approved answer.")
    r = data["rules"]
    if not r["do_not_offer"]:
        missing["rules"].append("Do-not-offer list: services or promises the AI must never offer.")
    if not r["banned_phrases"]:
        missing["rules"].append("Banned phrases.")
    status = {s: ("done" if not missing[s] else "todo") for s in SECTIONS}
    done = sum(1 for s in SECTIONS if status[s] == "done")
    return {"status": status, "missing": missing, "percent_complete": round(done / len(SECTIONS) * 100)}


# ----------------------------------------------------------------------------- write


def save_section(db: Session, client_id: str, section: str, payload: dict[str, Any]) -> dict[str, Any]:
    cid = require_client_id(client_id)
    if section not in SECTIONS:
        raise ProfileError(f"Unknown section '{section}'. Use one of: {', '.join(SECTIONS)}.")
    kb = KnowledgeBase()
    ent = _entity(db, cid)

    if section == "basics":
        raw = _raw_yaml(kb, cid)
        for key in ("name", "tagline", "product_name", "website_url", "portfolio_url", "calendar_url"):
            if key in payload:
                raw[key] = str(payload[key] or "").strip()
        if not raw.get("name"):
            raise ProfileError("Name cannot be empty.")
        for key in ("sender_names", "target_regions"):
            if key in payload:
                raw[key] = _clean_list(payload[key], 20)
        _save_yaml(kb, cid, raw)
        ent.name = raw["name"]

    elif section == "services":
        rows = list(payload.get("service_lines") or [])
        if not rows:
            raise ProfileError("Add at least one service.")
        raw = _raw_yaml(kb, cid)
        lines, pricing, seen = [], {}, set()
        for r in rows:
            name = str(r.get("name", "")).strip()
            if not name:
                continue
            sid = str(r.get("id") or "").strip() or _slug(name, "svc")
            while sid in seen:
                sid += "_2"
            seen.add(sid)
            lines.append({
                "id": sid, "name": name,
                "billing_model": str(r.get("billing_model", "")).strip() or "Project",
                "description": str(r.get("description", "")).strip() or name,
                "keywords": _clean_list(r.get("keywords"), 30),
            })
            pricing[sid] = {"price_guide": str(r.get("price_guide", "")).strip()[:300], "share_price": bool(r.get("share_price", False))}
        if not lines:
            raise ProfileError("Each service needs a name.")
        raw["service_lines"] = lines
        _save_yaml(kb, cid, raw)
        offer = dict(ent.offer_profile_json or {})
        offer["pricing"] = pricing
        ent.offer_profile_json = offer
        ent.services_json = [x["name"] for x in lines]

    elif section == "who":
        rows = list(payload.get("icps") or [])
        raw = _raw_yaml(kb, cid)
        icps, seen = [], set()
        for r in rows:
            name = str(r.get("name", "")).strip()
            if not name:
                continue
            iid = str(r.get("id") or "").strip() or _slug(name, "icp")
            while iid in seen:
                iid += "_2"
            seen.add(iid)
            icps.append({
                "id": iid, "name": name, "regions": _clean_list(r.get("regions"), 20),
                "pain_points": _clean_list(r.get("pain_points"), 20),
                "offer": str(r.get("offer", "")).strip() or "To be defined",
                "buying_signals": _clean_list(r.get("buying_signals"), 20),
            })
        if not icps:
            raise ProfileError("Add at least one ideal customer profile.")
        raw["icps"] = icps
        _save_yaml(kb, cid, raw)
        ent.icps_json = [x["name"] for x in icps]

    elif section == "proof":
        rows = list(payload.get("case_studies") or [])
        raw = _raw_yaml(kb, cid)
        service_ids = {s.get("id") for s in raw.get("service_lines", [])}
        cases, seen = [], set()
        for r in rows:
            title = str(r.get("title", "")).strip()
            if not title:
                continue
            cid_ = str(r.get("id") or "").strip() or _slug(title, "cs")
            while cid_ in seen:
                cid_ += "_2"
            seen.add(cid_)
            svc = str(r.get("service_line", "")).strip()
            if service_ids and svc not in service_ids:
                raise ProfileError(f"Case study '{title}': pick one of the services ({', '.join(sorted(x for x in service_ids if x))}).")
            cases.append({
                "id": cid_, "title": title, "service_line": svc,
                "client_archetype": str(r.get("client_archetype", "")).strip(),
                "problem": str(r.get("problem", "")).strip(), "solution": str(r.get("solution", "")).strip(),
                "outcome_metric": str(r.get("outcome_metric", "")).strip(),
                "tags": _clean_list(r.get("tags"), 20), "approved_for_public": bool(r.get("approved_for_public", False)),
            })
        raw["case_studies"] = cases
        _save_yaml(kb, cid, raw)

    elif section == "questions":
        qs = []
        for r in list(payload.get("buyer_questions") or [])[:30]:
            q = str(r.get("question", "")).strip()
            if q:
                qs.append({"question": q[:300], "answer": str(r.get("answer", "")).strip()[:1200]})
        offer = dict(ent.offer_profile_json or {})
        offer["buyer_questions"] = qs
        ent.offer_profile_json = offer

    elif section == "rules":
        raw = _raw_yaml(kb, cid)
        voice = dict(raw.get("brand_voice") or {})
        for key in ("tone_rules", "banned_phrases"):
            if key in payload:
                voice[key] = _clean_list(payload[key], 30)
        for key in ("link_policy", "cta_style", "persona"):
            if key in payload and str(payload[key]).strip():
                voice[key] = str(payload[key]).strip()
        voice.setdefault("persona", raw.get("name", cid))
        raw["brand_voice"] = voice
        _save_yaml(kb, cid, raw)
        if "do_not_offer" in payload:
            ent.do_not_offer_json = _clean_list(payload["do_not_offer"], 50)

    db.commit()
    return get_profile(db, cid)


# ----------------------------------------------------------------------------- AI prompt block


def prompt_block(db: Session, client_id: str) -> str:
    """Approved answers + pricing guidance for the AI system prompt (empty when nothing is filled in)."""
    ent = db.get(EntityRecord, client_id)
    if ent is None:
        return ""
    offer = dict(ent.offer_profile_json or {})
    parts: list[str] = []
    qs = [q for q in offer.get("buyer_questions") or [] if str(q.get("answer", "")).strip()]
    if qs:
        parts.append("APPROVED ANSWERS TO COMMON BUYER QUESTIONS (use these facts; do not contradict them):\n" + "\n".join(
            f"- Q: {q['question']}\n  A: {q['answer']}" for q in qs[:15]
        ))
    pricing = {k: v for k, v in (offer.get("pricing") or {}).items() if str((v or {}).get("price_guide", "")).strip()}
    if pricing:
        lines = []
        for sid, v in pricing.items():
            rule = "may be shared if asked" if v.get("share_price") else "INTERNAL ONLY: never state it; say a person will send a quote"
            lines.append(f"- {sid}: {v['price_guide']} ({rule})")
        parts.append("PRICING GUIDE:\n" + "\n".join(lines))
    return ("\n\n" + "\n\n".join(parts)) if parts else ""
