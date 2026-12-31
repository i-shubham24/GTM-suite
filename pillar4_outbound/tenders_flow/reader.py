"""Read a bid, check it against the document vault, suggest Bid / No-bid, and queue it for Ops.

Order of truth, per field:
1. ``pillar4_outbound.tender_pdf`` regex reader on the bid PDF / text (every value carries a page and a quote);
2. the ``tender_reader`` helper, ONLY for fields the regex missed, ONLY with real AI, and ONLY when the value it
   returns is quoted word for word in the bid text (else it is dropped: we never guess);
3. the listing row (bid number and end date from the GeM list) when no document was read.

The vault comes from ``client_documents``. Each rule is pass / fail / unknown (unknown whenever either side is
missing). Scoring is L3 (automatic), the Bid / Skip decision is L2 (Ops taps it), submission is L1 (by hand on GeM).
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from core.db.models import ClientDocumentVault, DraftRecord, FindRecord, InboxItemRecord, OpportunityRecord
from core.models.scope import require_client_id, scoped_select, verify_client_record
from core.workflow.engine import WorkflowEngine
from pillar4_outbound.tender_pdf import (
    FIELD_NAMES,
    CompanyVault,
    FieldHit,
    TenderFields,
    VaultMatch,
    match_against_vault,
    parse_tender_datetime,
    parse_tender_text,
    read_tender_pdf,
)
from pillar4_outbound.tenders_flow.common import (
    IST,
    OWNER_ROLE,
    RAW_MARK,
    TASK,
    WORKFLOW,
    as_utc,
    clean_copy,
    get_settings,
    inr,
    iso,
    parse_ist,
    platform_label,
    utcnow,
)

CORE_RULES = ("turnover", "experience", "emd", "oem_authorization", "past_performance")
CRITICAL_RULES = ("deadline", "turnover", "experience", "oem_authorization")
SUGGESTION_LABELS = {"bid": "Bid", "no_bid": "No-bid", "check": "Check first"}
FIELD_LABELS = {
    "bid_number": "Bid number", "bid_end_datetime": "Bid end date", "bid_opening_datetime": "Bid opening date",
    "pre_bid_datetime": "Pre-bid meeting", "emd_amount_inr": "EMD amount", "emd_required": "EMD required",
    "estimated_value_inr": "Estimated value", "min_avg_turnover_inr": "Minimum average turnover",
    "past_experience_years": "Years of experience", "past_performance_pct": "Past performance",
    "mse_exemption": "MSE exemption", "startup_exemption": "Startup exemption",
    "oem_authorization_required": "OEM authorisation", "item_category": "Item category", "ministry": "Ministry",
    "department": "Department", "organisation": "Organisation", "documents_required": "Documents required",
}
AI_FILLABLE = ("bid_end_datetime", "bid_opening_datetime", "pre_bid_datetime", "emd_amount_inr", "estimated_value_inr",
               "min_avg_turnover_inr", "past_experience_years", "past_performance_pct", "item_category", "ministry",
               "department", "organisation", "bid_number")


# ---------------------------------------------------------------- vault


def vault_documents(db: Session, client_id: str) -> list[ClientDocumentVault]:
    return list(db.scalars(scoped_select(ClientDocumentVault, client_id).order_by(ClientDocumentVault.id)).all())


def build_vault(db: Session, client_id: str) -> tuple[CompanyVault, list[dict[str, Any]]]:
    """Company facts from client_documents. Anything not recorded stays None (gives "unknown")."""
    cid = require_client_id(client_id)
    settings = get_settings(db, cid)
    rows = vault_documents(db, cid)
    verified = [r for r in rows if r.verified]
    turnover = [r.turnover_inr for r in verified if (r.doc_type or "").lower() == "turnover" and (r.turnover_inr or 0) > 0]
    years = [r.years_experience for r in verified if (r.doc_type or "").lower() in ("experience", "incorporation") and r.years_experience is not None]
    orders = [r.turnover_inr for r in verified if (r.doc_type or "").lower() in ("work_order", "experience") and (r.turnover_inr or 0) > 0]
    types = {(r.doc_type or "").lower() for r in verified}
    vault = CompanyVault(
        avg_annual_turnover_inr=max(turnover) if turnover else None,
        years_of_experience=float(max(years)) if years else None,
        is_mse=True if types & {"msme", "udyam", "mse"} else None,
        is_startup=True if types & {"startup_india", "startup", "dpiit"} else None,
        largest_similar_order_inr=max(orders) if orders else None,
        max_emd_inr=settings.get("max_emd_inr"),
        documents=[f"{r.label} ({r.doc_type})" for r in verified],
    )
    docs = [
        {"id": r.id, "doc_type": r.doc_type, "label": r.label, "value_or_url": r.value_or_url, "turnover_inr": r.turnover_inr,
         "years_experience": r.years_experience, "verified": r.verified, "updated_at": iso(r.updated_at)}
        for r in rows
    ]
    return vault, docs


def add_vault_document(db: Session, client_id: str, data: dict[str, Any]) -> ClientDocumentVault:
    cid = require_client_id(client_id)
    label = str(data.get("label") or "").strip()
    if not label:
        raise ValueError("Give the document a name, for example 'GST certificate'.")
    row = ClientDocumentVault(
        client_id=cid, doc_type=str(data.get("doc_type") or "other").strip().lower()[:48], label=label[:160],
        value_or_url=str(data.get("value_or_url") or "")[:512], turnover_inr=float(data.get("turnover_inr") or 0.0),
        years_experience=int(data.get("years_experience") or 0), verified=bool(data.get("verified", True)),
    )
    db.add(row)
    db.flush()
    return row


# ---------------------------------------------------------------- fields


def hit_dict(hit: FieldHit | None, source: str = "regex") -> dict[str, Any] | None:
    if hit is None:
        return None
    return {"value": hit.value, "raw": hit.raw, "page": hit.page, "snippet": hit.snippet, "confidence": round(hit.confidence, 2), "source": source}


def fields_from_dict(data: dict[str, Any]) -> TenderFields:
    out = TenderFields()
    for name in FIELD_NAMES:
        d = data.get(name)
        if d:
            setattr(out, name, FieldHit(value=d.get("value"), raw=str(d.get("raw") or ""), page=d.get("page"), snippet=str(d.get("snippet") or ""), confidence=float(d.get("confidence") or 0)))
    return out


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip().lower()


def ai_fallback(
    db: Session,
    client_id: str,
    pages: list[str],
    found: dict[str, Any],
    *,
    prefer_real: bool,
    runner: Any = None,
) -> tuple[dict[str, Any], str, list[str]]:
    """Fill ONLY fields the regex missed, ONLY with real AI, ONLY with values quoted in the bid text."""
    missing = [n for n in AI_FILLABLE if not found.get(n)]
    if not missing or not pages or not prefer_real:
        return {}, "none", []
    from core.ai.runner import HelperRunner

    run = runner or HelperRunner(db, client_id)
    text = "\n".join(f"--- page {i} ---\n{p}" for i, p in enumerate(pages, start=1))
    payload = {
        "title": "Tender document", "body": text[:12000], "missing_fields": missing,
        "instructions": "Return only fields listed in missing_fields. For each, give value, page and an exact quote from the text.",
    }
    try:
        out, ai_mode, warnings = run.run_with_meta("tender_reader", payload, prefer_real=True)
    except Exception as exc:  # noqa: BLE001
        return {}, "none", [f"Tender Reader helper failed ({str(exc)[:80]}); regex fields only."]
    if ai_mode != "real":
        return {}, ai_mode, []  # practice helper only echoes input, so it never fills a field
    norm_pages = [_norm(p) for p in pages]
    filled: dict[str, Any] = {}
    dropped: list[str] = []

    def quoted(quote: str) -> int | None:
        q = _norm(quote)
        if len(q) < 4:
            return None
        for i, p in enumerate(norm_pages, start=1):
            if q in p:
                return i
        return None

    candidates: list[dict[str, Any]] = []
    for c in out.get("checks") or []:
        if isinstance(c, dict) and c.get("field"):
            candidates.append(c)
    if out.get("bid_number"):
        candidates.append({"field": "bid_number", "value": out["bid_number"], "quote": out["bid_number"]})
    if out.get("deadline"):
        candidates.append({"field": "bid_end_datetime", "value": out["deadline"], "quote": out.get("deadline_quote") or out["deadline"]})
    for c in candidates:
        name = str(c.get("field"))
        if name not in missing or name in filled:
            continue  # regex hits are never overridden
        quote = str(c.get("quote") or c.get("value") or "")
        page = quoted(quote)
        if page is None:
            dropped.append(name)
            continue
        value: Any = c.get("value")
        if name.endswith("_datetime"):
            parts = str(value).replace("T", " ").split(" ")
            parsed = parse_tender_datetime(parts[0], parts[1] if len(parts) > 1 else None) or (str(value) if re.match(r"^\d{4}-\d{2}-\d{2}", str(value)) else None)
            if parsed is None:
                dropped.append(name)
                continue
            value = parsed
        elif name.endswith("_inr") or name.endswith("_pct") or name.endswith("_years"):
            try:
                value = float(str(value).replace(",", ""))
            except ValueError:
                dropped.append(name)
                continue
            if name.endswith("_years"):
                value = int(value)
        filled[name] = {"value": value, "raw": quote[:120], "page": page, "snippet": quote[:120], "confidence": 0.6, "source": "ai"}
    warnings = list(warnings or [])
    if dropped:
        warnings.append(f"Tender Reader answers dropped because the quote is not in the bid text: {', '.join(sorted(set(dropped)))}.")
    return filled, ai_mode, warnings


def extract(pages: list[str] | None = None, pdf_bytes: bytes | None = None) -> tuple[TenderFields, str]:
    if pdf_bytes:
        fields = read_tender_pdf(pdf_bytes)
        return fields, ("read" if fields.source_status == "ok" else f"pdf_{fields.source_status}")
    if pages:
        return parse_tender_text(pages), "read"
    return TenderFields(source_status="no_document"), "listing_only"


# ---------------------------------------------------------------- scoring


def score_bid(
    fields: dict[str, Any], match: VaultMatch, settings: dict[str, Any], listing: dict[str, Any], *, days: float | None
) -> tuple[int, str, list[str]]:
    reasons: list[str] = []
    score = 5.0
    text = f"{listing.get('title', '')} {listing.get('category', '')} {(fields.get('item_category') or {}).get('value', '')}".lower()
    hits = [k for k in settings.get("keywords") or [] if k and k in text]
    if hits:
        score += 1
        reasons.append(f"Matches your keywords: {', '.join(hits[:4])}.")
    by_rule = {r.rule: r for r in match.rules}
    critical_fail = False
    if by_rule.get("deadline") and by_rule["deadline"].status == "fail":
        return 1, "no_bid", ["The bid has already closed."]
    doc_fail = 0
    unknown = 0
    for r in match.rules:
        if r.rule == "deadline":
            continue
        if r.status == "fail":
            if r.rule in CRITICAL_RULES or r.rule in CORE_RULES:
                score -= 3
                critical_fail = critical_fail or r.rule in CRITICAL_RULES
                reasons.append(f"Fails {r.rule.replace('_', ' ')}: needs {r.required or 'see bid'}, we have {r.have or 'nothing recorded'}.")
            else:
                doc_fail += 1
        elif r.status == "unknown":
            unknown += 1
    if doc_fail:
        score -= min(3, doc_fail)
        reasons.append(f"{doc_fail} required document(s) not in the vault yet.")
    if unknown:
        score -= min(2.0, unknown * 0.5)
        reasons.append(f"{unknown} rule(s) unknown: the bid or the vault does not say.")
    must = [by_rule[k] for k in ("turnover", "experience", "emd") if k in by_rule]
    if must and all(r.status == "pass" for r in must) and getattr(by_rule.get("oem_authorization"), "status", "") != "fail":
        score += 2
        reasons.append("Passes turnover, experience and EMD checks.")
    value = (fields.get("estimated_value_inr") or {}).get("value") or listing.get("estimated_value_inr")
    if value:
        lo, hi = float(settings.get("min_value_inr") or 0), float(settings.get("max_value_inr") or 0)
        if value >= lo and (not hi or value <= hi):
            score += 1
            reasons.append(f"Value {inr(value)} is inside your range.")
        else:
            score -= 2
            reasons.append(f"Value {inr(value)} is outside your range.")
    if days is not None and days <= 2:
        score -= 1
        reasons.append(f"Only {max(days, 0):.1f} days left to prepare.")
    final = int(max(1, min(10, round(score))))
    core_unknown = any(by_rule[k].status == "unknown" for k in ("turnover", "experience") if k in by_rule)
    if critical_fail:
        suggestion = "no_bid"
    elif final >= 7 and not core_unknown:
        suggestion = "bid"
    else:
        suggestion = "check"
    return final, suggestion, reasons


# ---------------------------------------------------------------- read + check


def _summary_text(bid: str, deadline: datetime | None, score: int, suggestion: str, match: VaultMatch, missing: list[str]) -> str:
    lines = [f"Bid {bid}" + (f", closes {deadline.strftime('%d %b %Y %H:%M')} IST." if deadline else ", end date not found: check the bid document.")]
    lines.append(f"Suggestion: {SUGGESTION_LABELS[suggestion]} (score {score}/10). Ops decides Bid or Skip.")
    for status, title in (("pass", "Pass"), ("fail", "Fail"), ("unknown", "Unknown")):
        rules = match.by_status(status)  # type: ignore[arg-type]
        if rules:
            lines.append(f"{title}: " + "; ".join(r.rule.replace("_", " ") for r in rules) + ".")
    if missing:
        lines.append("Not found in the bid: " + ", ".join(FIELD_LABELS.get(m, m) for m in missing[:8]) + ".")
    lines.append("Submit on GeM by hand with your DSC. The tool never submits.")
    return clean_copy("\n".join(lines))


def _match_dict(match: VaultMatch) -> dict[str, Any]:
    return {"overall": match.overall, "rules": [r.model_dump() for r in match.rules]}


def read_and_check(
    db: Session,
    client_id: str,
    find: FindRecord,
    *,
    now: datetime | None = None,
    prefer_real_ai: bool = True,
    pdf_bytes: bytes | None = None,
    pages: list[str] | None = None,
    runner: Any = None,
) -> dict[str, Any]:
    cid = require_client_id(client_id)
    if verify_client_record(db, FindRecord, find.id, cid) is None:
        raise PermissionError("This bid belongs to another client.")
    cur = as_utc(now) or utcnow()
    raw = dict(find.raw_json or {})
    listing = dict(raw.get("listing") or {})
    warnings: list[str] = []
    doc_pages = pages if pages is not None else list(raw.get("document_pages") or [])
    if pdf_bytes is None and not doc_pages and find.url and find.origin == "live" and "showbidDocument" in find.url:
        pdf_bytes = _download_pdf(find.url, warnings)
    fields, read_status = extract(doc_pages, pdf_bytes)
    warnings += [w for w in fields.warnings if w]
    found: dict[str, Any] = {n: hit_dict(getattr(fields, n)) for n in FIELD_NAMES if getattr(fields, n) is not None}
    if pdf_bytes and read_status == "read":
        from pillar4_outbound.tender_pdf import extract_pdf_text

        doc_pages = extract_pdf_text(pdf_bytes).pages

    filled, ai_mode, ai_warn = ai_fallback(db, cid, doc_pages, found, prefer_real=prefer_real_ai, runner=runner)
    warnings += ai_warn
    for name, val in filled.items():
        if name not in found:  # never override a regex hit
            found[name] = val

    bid_hit = found.get("bid_number")
    if bid_hit and str(bid_hit["value"]).upper() != str(raw.get("bid_number", find.external_id)).upper():
        warnings.append(f"The document says bid {bid_hit['value']} but the listing says {find.external_id}. Check you attached the right PDF.")
    if not found.get("bid_number"):
        found["bid_number"] = {"value": find.external_id, "raw": find.external_id, "page": None, "snippet": "From the bid list", "confidence": 0.9, "source": "listing"}
    listing_deadline = parse_ist(listing.get("deadline"))
    if not found.get("bid_end_datetime") and listing_deadline is not None:
        found["bid_end_datetime"] = {
            "value": listing_deadline.replace(tzinfo=None).isoformat(), "raw": str(listing.get("deadline")), "page": None,
            "snippet": "From the bid list", "confidence": 0.7, "source": "listing",
        }
    deadline = parse_ist((found.get("bid_end_datetime") or {}).get("value"))
    if deadline and listing_deadline and abs((deadline - listing_deadline).total_seconds()) > 3600:
        warnings.append("The bid list and the bid document show different end dates; the document date is used.")

    tf = fields_from_dict(found)
    vault, _docs = build_vault(db, cid)
    match = match_against_vault(tf, vault, now=cur.astimezone(IST).replace(tzinfo=None))
    settings = get_settings(db, cid)
    days = round((deadline - cur.astimezone(IST)).total_seconds() / 86400, 2) if deadline else None
    score, suggestion, reasons = score_bid(found, match, settings, listing, days=days)
    missing = [n for n in FIELD_NAMES if n not in found]
    key_conf = [found[n]["confidence"] for n in ("bid_number", "bid_end_datetime", "min_avg_turnover_inr", "past_experience_years", "emd_amount_inr") if n in found]
    confidence = round(sum(key_conf) / 5, 3) if key_conf else 0.0

    raw.update({
        RAW_MARK: True, "fields": found, "missing_fields": missing, "read_status": read_status, "vault_match": _match_dict(match),
        "score": score, "suggestion": suggestion, "reasons": reasons, "ai_mode": ai_mode, "read_at": iso(cur),
        "deadline_ist": deadline.isoformat() if deadline else None, "read_warnings": warnings, "document_pages": doc_pages,
        "field_confidence": confidence,
    })
    find.raw_json = raw
    category = str((found.get("item_category") or {}).get("value") or listing.get("category") or "")[:120]
    status, inbox_id = _route(db, cid, find, score=score, reasons=reasons, suggestion=suggestion, category=category,
                              region=str(listing.get("state") or "India")[:60], settings=settings, deadline=deadline,
                              text=_summary_text(find.external_id, deadline, score, suggestion, match, missing),
                              ai_mode=ai_mode if ai_mode == "real" else "none", confidence=confidence)
    db.flush()
    return {"find_id": find.id, "status": status, "inbox_id": inbox_id, "score": score, "suggestion": suggestion, "warnings": warnings}


def _download_pdf(url: str, warnings: list[str]) -> bytes | None:
    from pillar4_outbound.tenders_flow import sources

    try:
        with sources.HttpClient(timeout=30.0, follow_redirects=True) as client:
            resp = client.get(url)
            resp.raise_for_status()
            if resp.content[:4] == b"%PDF":
                return resp.content
            warnings.append("The bid link did not return a PDF (GeM may ask for a captcha). Attach the PDF by hand.")
    except Exception as exc:  # noqa: BLE001
        warnings.append(f"Could not download the bid PDF ({str(exc)[:80]}). Attach it by hand.")
    return None


def _source_text(find: FindRecord) -> str:
    raw = find.raw_json or {}
    parts = [find.title, find.body, *[str(p) for p in raw.get("document_pages") or []]]
    for name, d in (raw.get("fields") or {}).items():
        parts.append(f"{name}: {d.get('value')}")
    for r in (raw.get("vault_match") or {}).get("rules", []):
        parts.append(f"{r.get('required', '')} {r.get('have', '')}")
    return "\n".join(str(p) for p in parts if p)


def _route(
    db: Session, cid: str, find: FindRecord, *, score: int, reasons: list[str], suggestion: str, category: str, region: str,
    settings: dict[str, Any], deadline: datetime | None, text: str, ai_mode: str, confidence: float,
) -> tuple[str, int | None]:
    engine = WorkflowEngine(db, cid)
    min_score = int(settings.get("min_score") or 5)
    opp = db.scalars(scoped_select(OpportunityRecord, cid, OpportunityRecord.find_id == find.id)).first()
    label = f"{suggestion.replace('_', '-')}"
    all_reasons = [f"Suggestion: {SUGGESTION_LABELS[suggestion]}", *reasons]
    if opp is not None and opp.status not in ("found", "skipped", "qualified"):
        # Re-read after a PDF / vault change: refresh the facts, keep the decision state.
        opp.score, opp.reasons_json, opp.matched_service = score, all_reasons, category
        item = db.scalars(scoped_select(InboxItemRecord, cid, InboxItemRecord.opportunity_id == opp.id)).first()
        if item is not None:
            item.draft_text, item.intent_score = text, score
            item.due_at = deadline
            draft = db.get(DraftRecord, item.draft_id) if item.draft_id else None
            if draft is not None and draft.kind == "checklist":
                draft.text = text
                draft.versions_json = [*list(draft.versions_json or []), text][-10:]
        return opp.status, item.id if item else None
    opp = engine.score_find(
        find, score=score, reasons=all_reasons, matched_service=category, region=region, min_score=min_score,
        tier=2, tier_signals=[label], assigned_owner=OWNER_ROLE,
    )
    if opp.status != "qualified":
        return opp.status, None
    draft = engine.save_draft(
        opp, kind="checklist", text=text, ai_mode=ai_mode,
        checks_passed={"confidence": confidence, "source_text": _source_text(find), "suggestion": suggestion},
    )
    item = engine.push_to_inbox(
        opp, draft, assignee=OWNER_ROLE, priority=3 if suggestion == "bid" else 5,
        channel_label=f"{platform_label(find.platform)} bid", source_ref=f"{find.platform}:{find.external_id}",
        workflow_name=WORKFLOW, auto_dispatch_if_earned=False, human_only=True, task_key=TASK,
    )
    item.automation_level = "L2"
    item.due_at = deadline
    return opp.status, item.id


def reread(db: Session, client_id: str, find_id: int, *, now: datetime | None = None, pdf_bytes: bytes | None = None,
           text: str | None = None, prefer_real_ai: bool = False) -> dict[str, Any]:
    """Attach a bid PDF or pasted text (or just re-check after a vault change) and read again."""
    cid = require_client_id(client_id)
    find = verify_client_record(db, FindRecord, find_id, cid)
    if find is None or not (find.raw_json or {}).get(RAW_MARK):
        raise KeyError(f"Bid {find_id} not found for this client")
    pages = None
    if text is not None:
        from pillar4_outbound.tender_pdf import split_pages

        pages = split_pages(text)
        if not any(p.strip() for p in pages):
            raise ValueError("The pasted bid text is empty.")
    return read_and_check(db, cid, find, now=now, prefer_real_ai=prefer_real_ai, pdf_bytes=pdf_bytes, pages=pages)


def recheck_all(db: Session, client_id: str, *, now: datetime | None = None) -> int:
    """Re-run the vault check on open bids (after a vault document is added)."""
    cid = require_client_id(client_id)
    rows = db.scalars(scoped_select(FindRecord, cid, FindRecord.pillar == "tenders")).all()
    n = 0
    for f in rows:
        raw = f.raw_json or {}
        if not raw.get(RAW_MARK):
            continue
        opp = db.scalars(scoped_select(OpportunityRecord, cid, OpportunityRecord.find_id == f.id)).first()
        if opp is not None and opp.status in ("sent", "won", "lost", "rejected"):
            continue
        read_and_check(db, cid, f, now=now, prefer_real_ai=False, pages=list(raw.get("document_pages") or []))
        n += 1
    return n
