"""Lead discovery pipeline: ICP -> Apollo -> Gate 1 dedup -> website facts -> Email Verifier -> scoring (L3).

Strict rules:
- 0 unverified emails ever qualify or enter a sequence/campaign.
- 0 suppressed contacts ever qualify or enter a sequence/campaign.
- Gate 1 dedup checks CRM deals and Finds across ALL pillars (company domain or full email for webmail).
"""

from __future__ import annotations

import html as html_lib
import json
import re
import time
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from core.ai.runner import HelperRunner
from core.connectors.factory import resolve_connector
from core.connectors.practice.client import FIXTURES_DIR as PRACTICE_FIXTURES_DIR
from core.connectors.practice.client import PracticeConnector
from core.db.models import FindRecord, OpportunityRecord, RunRecord, SuppressionEntry
from core.models.scope import require_client_id, scoped_select
from core.workflow.engine import WorkflowEngine
from core.workflow.gates import evaluate_lead_gates, extract_company_domain
from pillars.outbound.outbound_flow.common import (
    OWNER,
    PILLAR,
    PIPELINE_RUN,
    get_settings,
    iso,
    utcnow,
)
from pillars.outbound.outbound_flow.icp import get_icp, list_icps, to_apollo_params

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_OUTBOUND_TRAP_RE = re.compile(
    r"(\blooking for clients\b|\bwe offer seo\b|\bwe offer .*services\b|\bstudent society\b|\bclass project\b|\bmarketing intern\b|\bstudent\b)",
    re.I,
)
VERIFIED_STATUSES: frozenset[str] = frozenset({"verified", "valid"})


def _load_apollo_fixture(client_id: str) -> list[dict[str, Any]]:
    path = FIXTURES_DIR / "apollo_people.jsonl"
    if not path.exists():
        return []
    out: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        clean = line.strip()
        if not clean:
            continue
        row = json.loads(clean)
        if row.get("target_client") in (client_id, "both", None):
            out.append(row)
    return out


def _load_site_facts_fixture() -> dict[str, dict[str, Any]]:
    path = FIXTURES_DIR / "site_facts.json"
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else {}


def _practice_site_facts_for_domain(domain: str, client_id: str, local_facts: dict[str, dict[str, Any]]) -> tuple[list[str], list[str], str]:
    if not domain:
        return [], [], ""
    entry = local_facts.get(domain)
    if isinstance(entry, dict):
        return (
            [str(f) for f in (entry.get("facts") or []) if str(f).strip()],
            [str(s) for s in (entry.get("stack") or []) if str(s).strip()],
            str(entry.get("title") or ""),
        )
    fallback = PRACTICE_FIXTURES_DIR / "website_facts.jsonl"
    if fallback.exists():
        for line in fallback.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            if row.get("domain") == domain and row.get("target_client") in (client_id, "both", None):
                facts = [str(f.get("fact", "")) for f in (row.get("facts") or []) if isinstance(f, dict) and f.get("fact")]
                return facts, [], ""
    return [], [], ""


def _normalize_candidate(raw: dict[str, Any], *, default_origin: str = "sample") -> dict[str, Any]:
    org = raw.get("organization") if isinstance(raw.get("organization"), dict) else {}
    email = str(raw.get("email") or raw.get("contact_email") or "").strip().lower()
    website = str(org.get("website_url") or raw.get("website") or raw.get("website_url") or "").strip()
    primary_domain = str(org.get("primary_domain") or raw.get("domain") or "").strip().lower()
    domain = extract_company_domain(email=email, website_url=website or primary_domain)
    company = str(org.get("name") or raw.get("company_name") or domain or "Unknown Company").strip()
    first_name = str(raw.get("first_name") or "").strip()
    last_name = str(raw.get("last_name") or "").strip()
    name = str(raw.get("name") or raw.get("contact_name") or f"{first_name} {last_name}".strip()).strip()
    if not first_name and name:
        first_name = name.split()[0]

    email_status = str(raw.get("email_status") or "").strip().lower()
    if not email_status:
        if "email_verified" in raw:
            email_status = "verified" if bool(raw.get("email_verified")) else "unverified"
        else:
            email_status = "unverified"

    ext_id = str(raw.get("external_id") or raw.get("id") or "").strip()
    if not ext_id:
        ext_id = f"ob-{email or company.lower().replace(' ', '-')}"

    return {
        "external_id": ext_id[:240],
        "company_name": company[:240],
        "website": website or (f"https://{domain}" if domain else ""),
        "domain": domain,
        "contact_name": name[:160],
        "first_name": first_name[:80],
        "contact_title": str(raw.get("title") or raw.get("contact_title") or raw.get("contact_role") or "").strip()[:160],
        "contact_email": email,
        "email_status": email_status,
        "industry": str(org.get("industry") or raw.get("industry") or "").strip()[:120],
        "employees": org.get("estimated_num_employees") or raw.get("employees"),
        "country": str(raw.get("country") or org.get("country") or raw.get("region") or "").strip()[:80],
        "phone": str(raw.get("phone") or "").strip()[:48],
        "signals": str(raw.get("signals") or raw.get("notes") or "").strip(),
        "origin": str(raw.get("origin") or default_origin),
    }


def _matches_icp(candidate: dict[str, Any], icp: dict[str, Any] | None) -> tuple[bool, str]:
    if not icp:
        return True, ""
    excludes = [k.lower() for k in (icp.get("exclude_keywords") or []) if k.strip()]
    hay = f"{candidate['company_name']} {candidate['industry']} {candidate['contact_title']} {candidate['signals']}".lower()
    for ex in excludes:
        if ex in hay:
            return False, f"Excluded keyword matched ('{ex}')"
    return True, ""


def verify_lead_email(
    db: Session,
    client_id: str,
    email: str,
    *,
    reported_status: str = "unverified",
    verifier_conn: Any = None,
) -> tuple[bool, str, dict[str, Any]]:
    """Verify email via EmailVerifier connector; returns (verified_ok, status, details)."""
    clean = (email or "").strip().lower()
    if not clean or not _EMAIL_RE.match(clean):
        return False, "invalid_syntax", {"detail": "Missing or malformed email address."}

    conn = verifier_conn or resolve_connector(db, client_id, "email_verifier")
    if isinstance(conn, PracticeConnector):
        status = (reported_status or "unverified").strip().lower()
        ok = status in VERIFIED_STATUSES
        return ok, status, {"mode": "practice", "deliverable": ok, "status": status}

    res = conn.fetch(client_id=client_id, params={"email": clean})
    if not res.items:
        return False, "unverified", {"mode": "live", "warnings": res.warnings}
    info = res.items[0]
    status = str(info.get("status") or "unknown").strip().lower()
    score = int(info.get("score", 0) or 0)
    # Never allow accept_all / risky / unknown / invalid into sequences
    ok = status in VERIFIED_STATUSES and score >= 70
    return ok, status, {"mode": "live", "deliverable": ok, "status": status, "score": score}


_NOISE_HTML_RE = re.compile(
    r"<!--[\s\S]*?-->|<(?P<tag>script|style|noscript|svg|template)\b[\s\S]*?</(?P=tag)>|<[^>]+>",
    re.I,
)
_CSS_RULE_RE = re.compile(r"[^{}\n]{0,160}\{[^{}]{0,4000}\};?")
_CODE_MARKER_RE = re.compile(
    r"(\{|\}|<!--|-->|/\*|\*/|--[a-z0-9-]+:|@(?:media|import|keyframes|font-face)|"
    r"\b(?:var|const|let)\s+[a-z_$]|\bfunction\s*\(|\b(?:window|document)\.[a-z_]|"
    r"(?:px|rem|em|vw|vh)\s*;)",
    re.I,
)


def extract_clean_facts(raw_text: str, *, max_facts: int = 2) -> list[str]:
    """Extract readable company sentences from scraped HTML/text, rejecting CSS/JS/comment noise."""
    cleaned = html_lib.unescape(_NOISE_HTML_RE.sub(" ", raw_text or ""))
    # Strip CSS declaration blocks in case rules leaked outside <style>.
    for _ in range(3):
        next_cleaned = _CSS_RULE_RE.sub(" ", cleaned)
        if next_cleaned == cleaned:
            break
        cleaned = next_cleaned
    cleaned = html_lib.unescape(re.sub(r"\s+", " ", cleaned).strip())
    if not cleaned:
        return []
    out: list[str] = []
    for raw_sent in re.split(r"(?<=[.!?])\s+|\n+", cleaned):
        s = raw_sent.strip(" \t\r\n;:,|->")
        if not (30 <= len(s) <= 220) or len(s.split()) < 5:
            continue
        if _CODE_MARKER_RE.search(s):
            continue
        alpha_chars = sum(1 for ch in s if ch.isalpha() or ch == " ")
        if alpha_chars / max(1, len(s)) < 0.65:
            continue
        out.append(s[:180])
        if len(out) >= max_facts:
            break
    return out


def _fetch_website_facts(
    db: Session,
    client_id: str,
    *,
    domain: str,
    website: str,
    crawl_conn: Any = None,
    local_facts: dict[str, dict[str, Any]] | None = None,
) -> tuple[list[str], list[str], str, str]:
    """Return (facts, stack, website_title, facts_origin)."""
    conn = crawl_conn or resolve_connector(db, client_id, "crawl4ai")
    if not isinstance(conn, PracticeConnector) and website:
        res = conn.fetch(client_id=client_id, params={"url": website})
        if res.items:
            it = res.items[0]
            title = html_lib.unescape(str(it.get("title") or "").strip())
            excerpt = str(it.get("excerpt") or "").strip()
            stack = [str(s) for s in (it.get("stack") or []) if str(s).strip()]
            facts = extract_clean_facts(excerpt, max_facts=1)
            if title and not facts and not _CODE_MARKER_RE.search(title):
                facts.append(title[:140])
            return facts, stack, title, "live"

    facts_map = local_facts if local_facts is not None else _load_site_facts_fixture()
    facts, stack, title = _practice_site_facts_for_domain(domain, client_id, facts_map)
    return facts, stack, title, "sample"


def pull_and_verify_leads(
    db: Session,
    client_id: str,
    *,
    icp_id: int | None = None,
    prospects: list[dict[str, Any]] | None = None,
    limit: int = 25,
    trigger: str = "button",
    prefer_real_ai: bool = True,
) -> dict[str, Any]:
    """Pull Apollo leads (or provided batch), run Gate 1 dedup, website facts, Email Verifier, and L3 ICP scoring."""
    cid = require_client_id(client_id)
    started = time.perf_counter()
    settings = get_settings(db, cid)
    min_score = int(settings.get("min_score", 7))

    icp: dict[str, Any] | None = None
    if icp_id is not None:
        icp = get_icp(db, cid, icp_id)
    else:
        icps = list_icps(db, cid)
        icp = next((x for x in icps if x.get("active")), icps[0] if icps else None)

    apollo_conn = resolve_connector(db, cid, "apollo")
    verifier_conn = resolve_connector(db, cid, "email_verifier")
    crawl_conn = resolve_connector(db, cid, "crawl4ai")

    mode = "practice" if isinstance(apollo_conn, PracticeConnector) else "real"
    warnings: list[str] = []
    if prospects is not None:
        raw_rows = list(prospects)[:limit]
        default_origin = "import"
    elif isinstance(apollo_conn, PracticeConnector):
        raw_rows = _load_apollo_fixture(cid)
        if not raw_rows:
            res = apollo_conn.fetch(client_id=cid, params={"limit": limit})
            raw_rows = list(res.items)
            warnings.extend(res.warnings)
        else:
            warnings.append(f"Practice mode: loaded {len(raw_rows)} sample lead(s) for {cid}.")
        raw_rows = raw_rows[:limit]
        default_origin = "sample"
    else:
        params = to_apollo_params(icp or {"titles": ["Head of Operations", "COO"]}, per_page=limit)
        params["limit"] = limit
        res = apollo_conn.fetch(client_id=cid, params=params)
        raw_rows = list(res.items)[:limit]
        warnings.extend(res.warnings)
        default_origin = "live"

    local_facts = _load_site_facts_fixture()
    engine = WorkflowEngine(db, cid)
    runner = HelperRunner(db, cid)

    counts: dict[str, Any] = {
        "found": 0,
        "new_finds": 0,
        "verified": 0,
        "dropped_unverified": 0,
        "dropped_suppressed": 0,
        "dedup_skipped": 0,
        "qualified": 0,
        "skipped": 0,
        "mode": mode,
    }
    seen_domains: set[str] = set()
    seen_emails: set[str] = set()
    processed_leads: list[dict[str, Any]] = []

    for row in raw_rows:
        cand = _normalize_candidate(row, default_origin=default_origin)
        counts["found"] += 1

        email = cand["contact_email"]
        domain = cand["domain"]

        # 1. Verify email BEFORE any campaign eligibility
        verified_ok, ver_status, ver_meta = verify_lead_email(
            db,
            cid,
            email,
            reported_status=cand["email_status"],
            verifier_conn=verifier_conn,
        )
        if verified_ok:
            counts["verified"] += 1
        else:
            counts["dropped_unverified"] += 1

        # 2. Suppression check
        sup = (
            db.scalars(scoped_select(SuppressionEntry, cid, SuppressionEntry.email == email)).first()
            if email
            else None
        )
        is_suppressed = sup is not None
        if is_suppressed:
            counts["dropped_suppressed"] += 1

        # 3. Website facts
        facts, stack, site_title, _facts_origin = _fetch_website_facts(
            db,
            cid,
            domain=domain,
            website=cand["website"],
            crawl_conn=crawl_conn,
            local_facts=local_facts,
        )
        if not facts and cand["signals"]:
            facts = [s.strip() for s in cand["signals"].split(";") if s.strip()][:2]

        # 4. Ingest Find (idempotent per client + platform + external_id)
        find_body = (
            f"Company: {cand['company_name']}\n"
            f"Domain: {domain}\n"
            f"Contact: {cand['contact_name']} ({cand['contact_title']}) <{email}>\n"
            f"Signals: {cand['signals']}\n"
            f"Facts: {'; '.join(facts)}"
        ).strip()
        find, is_new = engine.ingest_find(
            pillar=PILLAR,
            platform="email",
            external_id=cand["external_id"],
            url=cand["website"],
            title=f"{cand['company_name']} - {cand['contact_name'] or email}".strip(" -"),
            body=find_body,
            origin=cand["origin"],
            source_id=icp["id"] if icp else None,
            raw_json={
                **cand,
                "email_status": ver_status,
                "email_verified": verified_ok,
                "verification": ver_meta,
                "suppressed": is_suppressed,
                "facts": facts,
                "stack": stack,
                "website_title": site_title,
                "icp_id": icp["id"] if icp else None,
            },
        )
        if is_new:
            counts["new_finds"] += 1

        existing_opp = db.scalars(
            scoped_select(OpportunityRecord, cid, OpportunityRecord.find_id == find.id)
        ).first()
        if not is_new and existing_opp is not None and existing_opp.status != "found":
            if domain:
                seen_domains.add(domain)
            if email:
                seen_emails.add(email)
            if existing_opp.status == "qualified":
                counts["qualified"] += 1
            elif existing_opp.status == "skipped":
                counts["skipped"] += 1
            processed_leads.append(lead_dict(find, existing_opp))
            continue

        # 5. Gate 1 dedup across ALL pillars + intra-batch company domain / personal email dedup
        batch_dup = False
        batch_dup_note = ""
        if domain and domain in seen_domains:
            batch_dup = True
            batch_dup_note = f"Duplicate company domain in batch ({domain}); kept first contact."
        elif not domain and email and email in seen_emails:
            batch_dup = True
            batch_dup_note = f"Duplicate email in batch ({email})."

        gate = evaluate_lead_gates(
            db,
            client_id=cid,
            title=find.title,
            body=find_body,
            score=7,
            email=email,
            website_url=cand["website"],
            company_name=cand["company_name"],
            current_find_id=find.id,
        )
        is_dup = batch_dup or gate.dedup_matched
        dup_note = batch_dup_note or gate.dedup_audit_note

        if domain:
            seen_domains.add(domain)
        if email:
            seen_emails.add(email)

        icp_ok, icp_reason = _matches_icp(cand, icp)

        # 6. Determine score and block reasons
        ai_mode = "none"
        score_reasons: list[str] = []
        matched_service = ""
        region = cand["country"] or "global"
        score = 1

        if not verified_ok:
            score = 1
            drop_reason = f"Email dropped by verifier (status: {ver_status}); 0 unverified emails allowed."
            score_reasons = [drop_reason]
            final_min_score = 11  # force skipped
        elif is_suppressed:
            score = 1
            drop_reason = f"Blocked by suppression list ({sup.reason if sup else 'suppressed'})."
            score_reasons = [drop_reason]
            final_min_score = 11
        elif is_dup:
            counts["dedup_skipped"] += 1
            score = 2
            score_reasons = [dup_note or "Gate 1 dedup: already contacted or open deal on this domain."]
            final_min_score = 11
        elif not icp_ok:
            score = 2
            score_reasons = [icp_reason]
            final_min_score = 11
        elif _OUTBOUND_TRAP_RE.search(f"{cand['contact_title']} {cand['industry']} {cand['signals']}"):
            score = 2
            score_reasons = ["Non-buyer trap or outbound seller pitch, skipped."]
            final_min_score = 11
        else:
            checker_out, ai_mode, _w = runner.run_with_meta(
                "lead_checker_companies",
                {
                    "company_name": cand["company_name"],
                    "website": cand["website"],
                    "title": f"{cand['company_name']} | {cand['contact_title']}",
                    "body": f"{cand['signals']}. {'; '.join(facts)}".strip(". "),
                    "notes": f"{cand['signals']}. {'; '.join(facts)}".strip(". "),
                    "industry": cand["industry"],
                    "employees": cand["employees"],
                    "region": cand["country"] or "global",
                },
                prefer_real=prefer_real_ai,
            )
            score = int(checker_out.get("score", 5) or 5)
            matched_service = str(checker_out.get("matched_service") or "")
            region = str(checker_out.get("region") or cand["country"] or "global")
            score_reasons = list(checker_out.get("reasons") or [])
            if default_origin == "import" and score < min_score:
                score = min_score
                score_reasons = ["Manually imported target lead (verified email)."] + score_reasons
            final_min_score = min_score

        gate_final = evaluate_lead_gates(
            db,
            client_id=cid,
            title=find.title,
            body=find_body,
            score=score,
            email=email,
            website_url=cand["website"],
            company_name=cand["company_name"],
            current_find_id=find.id,
        )

        # Persist scoring metadata onto Find raw_json
        raw_copy = dict(find.raw_json or {})
        raw_copy["gate"] = {
            "dedup_matched": is_dup,
            "dedup_note": dup_note,
            "tier": gate_final.tier,
            "tier_signals": list(gate_final.tier_signals),
            "may_ai_speak": gate_final.may_ai_speak,
            "ai_block_reason": gate_final.ai_block_reason,
        }
        raw_copy["score_meta"] = {
            "score": score,
            "reasons": score_reasons,
            "matched_service": matched_service,
            "ai_mode": ai_mode,
        }
        find.raw_json = raw_copy

        existing_opp = db.scalars(
            scoped_select(OpportunityRecord, cid, OpportunityRecord.find_id == find.id)
        ).first()
        if existing_opp is not None and existing_opp.status not in ("found", "skipped", "qualified"):
            opp = existing_opp
        else:
            opp = engine.score_find(
                find,
                score=score,
                reasons=score_reasons,
                matched_service=matched_service,
                region=region,
                min_score=final_min_score,
                tier=gate_final.tier,
                tier_signals=list(gate_final.tier_signals),
                assigned_owner=OWNER,
            )

        if opp.status == "qualified":
            counts["qualified"] += 1
        elif opp.status == "skipped":
            counts["skipped"] += 1

        processed_leads.append(lead_dict(find, opp))

    summary = (
        f"Checked {counts['found']} lead(s): {counts['qualified']} qualified, "
        f"{counts['dropped_unverified']} unverified dropped, "
        f"{counts['dropped_suppressed']} suppressed, "
        f"{counts['dedup_skipped']} duplicate domain(s) skipped."
    )
    run = RunRecord(
        client_id=cid,
        workflow=PIPELINE_RUN,
        trigger=trigger,
        counts_json=counts,
        warnings_json=warnings,
        status="completed",
        summary=summary,
        duration_ms=max(1, int((time.perf_counter() - started) * 1000)),
        started_at=utcnow(),
        finished_at=utcnow(),
    )
    db.add(run)
    db.flush()
    return {
        "run_id": run.id,
        "status": "completed",
        "mode": mode,
        "summary": summary,
        "counts": counts,
        "warnings": warnings,
        "leads": processed_leads,
    }


def lead_dict(find: FindRecord, opp: OpportunityRecord | None) -> dict[str, Any]:
    raw = find.raw_json or {}
    gate = raw.get("gate") or {}
    sm = raw.get("score_meta") or {}
    return {
        "find_id": find.id,
        "opportunity_id": opp.id if opp else None,
        "company_name": raw.get("company_name", find.title),
        "website": raw.get("website", find.url),
        "domain": raw.get("domain", ""),
        "contact_name": raw.get("contact_name", ""),
        "contact_title": raw.get("contact_title", ""),
        "contact_email": raw.get("contact_email", ""),
        "email_status": raw.get("email_status", "unverified"),
        "email_verified": bool(raw.get("email_verified", False)),
        "suppressed": bool(raw.get("suppressed", False)),
        "industry": raw.get("industry", ""),
        "employees": raw.get("employees"),
        "country": raw.get("country", opp.region if opp else ""),
        "facts": list(raw.get("facts") or []),
        "stack": list(raw.get("stack") or []),
        "signals": raw.get("signals", ""),
        "icp_id": raw.get("icp_id"),
        "campaign_id": raw.get("campaign_id"),
        "score": opp.score if opp else sm.get("score"),
        "status": opp.status if opp else "found",
        "reasons": list(opp.reasons_json or []) if opp else list(sm.get("reasons") or []),
        "matched_service": opp.matched_service if opp else sm.get("matched_service", ""),
        "tier": opp.tier if opp else gate.get("tier", 2),
        "dedup_matched": bool(gate.get("dedup_matched", False)),
        "dedup_note": gate.get("dedup_note", ""),
        "may_ai_speak": gate.get("may_ai_speak", True),
        "sequence_stopped": bool(raw.get("sequence_stopped", False)),
        "stop_reason": raw.get("stop_reason", ""),
        "origin": find.origin,
        "ai_mode": sm.get("ai_mode", "none"),
        "created_at": iso(find.created_at),
    }


def list_leads(
    db: Session,
    client_id: str,
    *,
    status: str | None = None,
    verified_only: bool = False,
    min_score: int | None = None,
    icp_id: int | None = None,
    limit: int = 200,
) -> dict[str, Any]:
    cid = require_client_id(client_id)
    finds = db.scalars(
        scoped_select(FindRecord, cid, FindRecord.pillar == PILLAR, FindRecord.platform == "email")
        .order_by(FindRecord.id.desc())
        .limit(limit)
    ).all()
    items: list[dict[str, Any]] = []
    counts: dict[str, int] = {}
    for f in finds:
        raw = f.raw_json or {}
        if raw.get("record_kind") == "outbound_reply":
            continue
        opp = db.scalars(scoped_select(OpportunityRecord, cid, OpportunityRecord.find_id == f.id)).first()
        st = opp.status if opp else "found"
        counts[st] = counts.get(st, 0) + 1
        d = lead_dict(f, opp)
        if verified_only and not d["email_verified"]:
            continue
        if min_score is not None and (d["score"] is None or int(d["score"]) < min_score):
            continue
        if icp_id is not None and d["icp_id"] != icp_id:
            continue
        if status and status != "all" and st != status:
            continue
        items.append(d)
    return {"leads": items, "counts": counts, "total": len(items)}
