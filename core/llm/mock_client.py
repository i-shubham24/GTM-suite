"""Deterministic offline mock provider for zero-cost testing and local demos."""

from __future__ import annotations

import re
from typing import TypeVar

from pydantic import BaseModel

from core.llm.types import (
    DigestResult,
    DraftReplyResult,
    DraftVariationItem,
    DraftVariationsResult,
    FollowUpResult,
    GeMTenderScoreResult,
    JobFitDraftResult,
    LLMCallMetadata,
    LLMExecutionResult,
    OutboundCopyResult,
    OutboundEnrichResult,
    OutlierDecodeResult,
    ScriptStudioResult,
    SiteAuditBrief,
    TrendClusterResult,
    TrendRankItem,
    TriageResult,
)

T = TypeVar("T", bound=BaseModel)

_NOISE_PATTERNS = (
    "meme",
    "check out my template",
    "free course giveaway",
    "homework",
    "school assignment",
    "self-promotion sunday",
    "upvote if you agree",
)

_REGION_HINTS = {
    "America": ("usa", "us ", "united states", "america", "new york", "texas", "california"),
    "Canada": ("canada", "toronto", "vancouver", "ontario", "cad"),
    "UK": ("uk", "united kingdom", "london", "manchester", "gbp", "£"),
    "Europe": ("europe", "germany", "france", "netherlands", "eu ", "eur"),
    "Australia": ("australia", "sydney", "melbourne", "aud"),
}


def _extract_field(prompt: str, label: str) -> str:
    match = re.search(rf"^{re.escape(label)}:\s*(.+)$", prompt, flags=re.MULTILINE)
    return match.group(1).strip() if match else ""


def _mock_triage(user_prompt: str) -> TriageResult:
    lowered = user_prompt.lower()
    if any(p in lowered for p in _NOISE_PATTERNS):
        return TriageResult(
            intent_score=2,
            intent_category="noise",
            matched_service="none",
            region_match="unknown",
            rationale="Filtered as non-commercial chatter or self-promotion noise.",
            should_draft=False,
        )

    region = "global"
    for r_name, hints in _REGION_HINTS.items():
        if any(h in lowered for h in hints):
            region = r_name
            break

    if any(k in lowered for k in ("gem portal", "government tender", "public sector contract")):
        return TriageResult(
            intent_score=9,
            intent_category="high_intent",
            matched_service="gem_contracts",
            region_match="India",
            rationale="Public-sector tender aligned with GeM Portal capability.",
            should_draft=True,
        )

    if any(k in lowered for k in ("show hn:", "homework", "cs101", "lab assignment", "meme monday", "free volunteer", "looking for an internship", "fresh cs graduate")):
        return TriageResult(
            intent_score=2,
            intent_category="noise",
            matched_service="none",
            region_match=region,
            rationale="Non-buyer trap (Show HN / student homework / meme / job seeker).",
            should_draft=False,
        )

    if any(k in lowered for k in ("assignx", "task assignment", "team delegation", "sla tracking")):
        return TriageResult(
            intent_score=8,
            intent_category="high_intent",
            matched_service="assignx_core",
            region_match=region,
            rationale="Workflow delegation bottleneck aligned with AssignX platform.",
            should_draft=True,
        )

    if any(k in lowered for k in ("white label", "white-label", "dev partner", "overflow", "outsourc", "agency partner")):
        return TriageResult(
            intent_score=9,
            intent_category="high_intent",
            matched_service="tech_outsourcing",
            region_match=region,
            rationale="Agency actively seeking reliable white-label/overflow engineering partner.",
            should_draft=True,
        )

    if any(k in lowered for k in ("maintenance", "amc", "retainer", "keeps going down", "hacked", "core web vitals", "lcp", "disappeared", "broken checkout", "slow")):
        return TriageResult(
            intent_score=9,
            intent_category="high_intent",
            matched_service="tech_amc",
            region_match=region,
            rationale="Buyer experiencing site reliability/speed pain and open to ongoing maintenance.",
            should_draft=True,
        )

    if any(k in lowered for k in ("roas", "seo", "meta ads", "google ads", "traffic dropped", "conversion", "performance marketing")):
        return TriageResult(
            intent_score=8,
            intent_category="medium_intent",
            matched_service="marketing_retainer",
            region_match=region,
            rationale="Business describing acquisition/SEO/ROAS bottleneck aligned with marketing retainers.",
            should_draft=True,
        )

    if any(k in lowered for k in ("rebuild", "redesign", "website", "mvp", "landing page", "developer", "shopify", "wordpress")):
        return TriageResult(
            intent_score=7,
            intent_category="medium_intent",
            matched_service="web_portfolio",
            region_match=region,
            rationale="Prospect evaluating website or MVP development support.",
            should_draft=True,
        )

    return TriageResult(
        intent_score=4,
        intent_category="low_intent",
        matched_service="none",
        region_match=region,
        rationale="General discussion without clear immediate commercial intent.",
        should_draft=False,
    )


def _mock_draft(user_prompt: str) -> DraftReplyResult:
    platform = (_extract_field(user_prompt, "PLATFORM") or "reddit").lower()
    service = _extract_field(user_prompt, "MATCHED_SERVICE") or "tech_amc"
    case_study_id = _extract_field(user_prompt, "CASE_STUDY_ID")

    if service == "tech_outsourcing":
        core_help = (
            "The cleanest way we have seen agencies stop losing margin on overflow builds is separating "
            "discovery/strategy from execution using a locked component kit + staging SLA:\n"
            "- Standardize handoffs (Figma + Loom acceptance checklist) so dev sprints stay predictable.\n"
            "- Bundle post-launch maintenance into every client handoff, preventing random contractor fire drills and adding recurring MRR.\n"
            "- Keep one dedicated engineering pod on a clear rev-share or sprint cadence rather than juggling ad-hoc freelancers."
        )
        proof = (
            "We run this exact white-label setup with partner agencies (shipping client builds on fixed SLAs "
            "with recurring maintenance attached)."
        )
        cta = "Happy to share the handoff & QA checklist we use if it helps."
    elif service == "marketing_retainer":
        core_help = (
            "When paid acquisition or organic rankings dip together, the bottleneck is usually ad-to-page "
            "message match plus technical crawl/LCP drag rather than bid strategy alone:\n"
            "1. Audit mobile LCP and first-screen offer clarity before touching ad budgets.\n"
            "2. Separate high-intent service/product pages from informational posts and verify schema/index coverage.\n"
            "3. Track qualified lead/demo rate per landing variant so creative spend flows only to converting angles."
        )
        proof = "We paired a technical SEO + landing page CRO cleanup with tighter paid targeting on a B2B funnel recently and cut wasted spend quickly."
        cta = "If you want, drop the rough funnel setup (stack + traffic source) and I can point out the quickest wins."
    elif service == "web_portfolio":
        core_help = (
            "Before kicking off a full rebuild, lock down three things so the new site actually pays for itself:\n"
            "- Map each core service/product to one dedicated conversion page with proof right above the fold.\n"
            "- Keep the stack maintainable (clean Next.js, Shopify, or stripped-down WordPress) so small copy/offer tests do not require a full sprint.\n"
            "- Bake analytics events and Core Web Vitals budgets into launch QA from day one."
        )
        proof = "We build conversion hubs this way so clients aren't locked into fragile page-builder bloat."
        cta = "What stack is the current site on, and is the main goal lead capture or direct checkout?"
    else:
        lowered_prompt = user_prompt.lower()
        if "wordpress" in lowered_prompt and ("hack" in lowered_prompt or "malware" in lowered_prompt):
            core_help = (
                "To stop recurring WordPress malware after plugin updates, run an immediate security quarantine:\n"
                "1. Rotate WordPress salts, SFTP/admin logins, and database credentials immediately.\n"
                "2. Diff core files and plugins against clean WordPress.org checksums in staging to strip backdoor scripts.\n"
                "3. Lock production behind staged weekly updates, automated file-integrity alerts, and daily off-site backups."
            )
            proof = (
                "We handle multi-site WordPress security hardening and monthly maintenance retainers so agencies never lose sites to surprise plugin redirects."
            )
            cta = "Which plugins were updated right before the redirect appeared?"
        else:
            core_help = (
                "When a live site keeps breaking or slowing down after a previous dev drops off, run a quick triage in this order:\n"
                "1. Clone production to a staging environment and freeze auto-updates until plugin/dependency conflicts are isolated.\n"
                "2. Check server TTFB, unoptimized media/scripts hurting LCP, and error logs from the last 72 hours.\n"
                "3. Put automated uptime alerts + scheduled weekly backups/patching in place so fixes stay proactive."
            )
            proof = (
                "On a recent DTC storefront rescue, clearing render-blocking scripts and moving to staged weekly "
                "maintenance brought mobile load times back under 2s and stopped peak-traffic checkout errors."
            )
            cta = "If you share which stack/CMS you are running, happy to list the exact diagnostics to run first."

    if platform == "discord":
        reply = f"{core_help.splitlines()[0]}\n{core_help.splitlines()[1]}\n{core_help.splitlines()[2]}\n{cta}"
    elif platform in ("linkedin", "substack"):
        reply = f"{core_help}\n\n{proof}\n\n{cta}"
    else:
        reply = f"{core_help}\n\n{proof} {cta}"

    flags = ["no_links_included"]
    if platform in ("quora", "linkedin", "facebook"):
        flags.append("copy_only_platform")

    return DraftReplyResult(
        reply_text=reply,
        matched_case_study_id=case_study_id,
        angle_summary=f"Diagnostic checklist + non-promotional proof for {service}",
        safety_flags=flags,
    )


def _mock_digest(user_prompt: str) -> DigestResult:
    week = _extract_field(user_prompt, "WEEK_LABEL") or "Weekly Digest"
    return DigestResult(
        title=f"Founder Tech & Growth Field Notes ({week})",
        markdown_body=(
            f"# Founder Tech & Growth Field Notes ({week})\n\n"
            "This week's recurring patterns from founder and agency Q&A threads across Reddit, Discord, and LinkedIn:\n\n"
            "## 1. Site Speed & Maintenance Debt Quietly Kill Paid ROAS\n"
            "Before raising ad spend, isolate render-blocking scripts, verify staging updates, and protect checkout uptime.\n\n"
            "## 2. Marketing Agencies Need Predictable White-Label Tech Fulfillment\n"
            "Agencies win recurring retainers when design, conversion copy, and engineering ship under one SLA.\n\n"
            "*Curated by Humble Solutions GTM Suite. Reply with a bottleneck you want broken down next week.*"
        ),
    )


def _mock_site_audit(user_prompt: str) -> SiteAuditBrief:
    company = _extract_field(user_prompt, "COMPANY") or "Prospect"
    domain = _extract_field(user_prompt, "DOMAIN") or "not provided"
    source = _extract_field(user_prompt, "SOURCE_PILLAR") or "Inbound"
    event = _extract_field(user_prompt, "BOOKING_EVENT") or "Discovery"
    is_assignx = "assignx" in event.lower()
    offer = "AssignX Platform License" if is_assignx else "Tech AMC / Conversion & Growth Retainer"
    return SiteAuditBrief(
        bullets=[
            f"Business & Domain: {company} ({domain}) booked '{event}'.",
            "Likely Bottleneck: Speed/conversion leakage or manual operational handoffs needing structured SLA execution.",
            f"Attribution: Originated via {source}.",
            f"Recommended Wedge: {offer}.",
            "Opening Question: What single bottleneck prompted you to book this week rather than next quarter?",
        ],
        recommended_offer=offer,
    )


def _mock_trend_cluster(user_prompt: str) -> TrendClusterResult:
    channel = _extract_field(user_prompt, "TARGET_CHANNEL") or "youtube"
    if channel not in ("youtube", "tiktok", "instagram", "linkedin", "x"):
        channel = "youtube"
    return TrendClusterResult(
        trends=[
            TrendRankItem(
                topic="Why slow mobile LCP silently kills Meta & Google Ads ROAS",
                channel=channel,  # type: ignore[arg-type]
                demand_score=9,
                keywords=["core web vitals", "roas", "shopify speed", "tech amc"],
                angle="Show 3-step staging speed rescue before raising ad spend.",
            ),
            TrendRankItem(
                topic="How marketing agencies add 20% recurring margin with white-label tech AMC",
                channel="linkedin",
                demand_score=8,
                keywords=["white label dev", "agency partner", "amc retainer"],
                angle="Compare ad-hoc freelancers vs dedicated engineering SLA.",
            ),
        ]
    )


def _mock_outlier_decode(user_prompt: str) -> OutlierDecodeResult:
    title = _extract_field(user_prompt, "VIDEO_TITLE") or "Competitor Outlier"
    return OutlierDecodeResult(
        hook_pattern="Contrarian cost-of-inaction opener in first 3 seconds",
        pacing_structure="0-3s Hook -> 3-15s Live Audit Proof -> 15-40s 3-Step Fix -> 40-50s Soft Checklist CTA",
        cta_formula="Comment 'AUDIT' or check portfolio teardown link in bio.",
        adapted_angle_for_entity=f"Adapt '{title}' as a Humble Solutions real-site speed + Tech AMC teardown.",
    )


def _mock_script_studio(user_prompt: str) -> ScriptStudioResult:
    topic = _extract_field(user_prompt, "TOPIC") or "Why Websites Leak Paid Ad Traffic"
    channel = _extract_field(user_prompt, "CHANNEL") or "youtube"
    return ScriptStudioResult(
        hooks=[
            f"Stop raising your ad budget before fixing this 1 bottleneck behind {topic[:40]}.",
            "Most founders blame their media buyer when the checkout page is taking 4.5 seconds to load.",
            "Here is the exact 3-point staging audit we run before any client spends another dollar on ads.",
        ],
        best_hook_score=9,
        script_body=(
            f"[HOOK - 0:00] Stop raising your ad budget before fixing {topic}.\n"
            "[CONTEXT - 0:06] On a recent DTC storefront rescue, mobile LCP sat above 4.5s and third-party scripts blocked checkout.\n"
            "[3 FIXES - 0:15] 1) Move updates to staging. 2) Defer non-critical scripts. 3) Put weekly AMC uptime checks in place.\n"
            f"[CTA - 0:45] Follow for more {channel} engineering & growth teardowns."
        ),
        broll_cues=["Lighthouse waterfall before/after", "Staging vs prod deploy checklist", "Checkout latency metric"],
        fact_check_notes="Grounded in Humble Solutions cs_amc_stability pattern; no unverified metrics added.",
    )


def _mock_outbound_enrich(user_prompt: str) -> OutboundEnrichResult:
    lowered = user_prompt.lower()
    if "unrelated" in lowered or "student" in lowered:
        return OutboundEnrichResult(
            icp_score=3,
            trigger_signals=[],
            pain_hypothesis="Outside AssignXperts / Humble Solutions target ICP.",
            should_target=False,
        )
    return OutboundEnrichResult(
        icp_score=9,
        trigger_signals=["Scaling operations headcount", "Manual workflow handoff risk"],
        pain_hypothesis="High coordination overhead across distributed teams makes AssignX automation compelling.",
        should_target=True,
    )


def _mock_outbound_copy(user_prompt: str) -> OutboundCopyResult:
    company = _extract_field(user_prompt, "COMPANY") or "your team"
    track = _extract_field(user_prompt, "TRACK") or "cold_email"
    if track == "offline_agency":
        return OutboundCopyResult(
            subject_lines=[f"Overflow web/AMC pod for {company} (20% rev-share)"],
            email_steps=[
                f"Hi, noticed {company} runs paid/SEO campaigns. If dev bottlenecks ever delay client launches, Humble Solutions acts as an invisible white-label tech & AMC partner at 20% recurring rev-share. Open to a 1-page SLA sheet?",
                f"Quick follow-up on {company}'s client dev capacity. Happy to share how partner agencies bundle monthly Tech AMC without hiring full-time engineers.",
            ],
            call_opener=f"Hi, calling from Humble Solutions. Do you handle client web/AMC builds in-house at {company} or use an overflow partner?",
            diagnostic_questions=[
                "Where do client launches usually stall: design handoff, dev capacity, or post-launch maintenance?",
                "If you could keep 20% recurring share on AMC without managing freelancers, would that fit your model?",
            ],
            likely_objections={"We already have freelancers": "We plug in with fixed staging SLAs so you never chase contractors."},
        )
    return OutboundCopyResult(
        subject_lines=[f"Quick workflow question for {company}", f"{company}: cutting SLA handoff lag"],
        email_steps=[
            f"Hi, noticed {company} is scaling operations. AssignXperts built AssignX to eliminate manual task-routing and SLA blind spots across distributed teams. Open to a 90-second walkthrough?",
            f"Following up briefly on {company}'s ops workflow. Happy to send a tailored 3-bullet audit based on your public stack.",
        ],
        call_opener=f"Hi, reaching out from AssignXperts regarding AssignX. Quick 20-second question about how {company} tracks cross-team assignments.",
        diagnostic_questions=[
            "How are recurring client or ops deliverables assigned and escalated when SLAs slip?",
            "What breaks first when volume doubles in a week?",
        ],
        likely_objections={"We use spreadsheets/Slack": "AssignX layers structured ownership & escalation rules over your existing cadence."},
    )


def _mock_gem_tender(user_prompt: str) -> GeMTenderScoreResult:
    from core.ai.practice import score_text_honestly

    title = _extract_field(user_prompt, "TENDER_TITLE") or "Portal AMC Tender"
    scored = score_text_honestly(title, user_prompt, full_time_penalty=False)
    fit = scored["score"] if scored["score"] >= 7 or scored["category"] == "trap_or_no_fit" else 7
    if "server rack" in title.lower() or "cabling" in title.lower() or "hardware" in title.lower():
        fit = 2
    return GeMTenderScoreResult(
        fit_score=fit,
        eligibility_summary=(
            f"Honest fit check ({fit}/10) for '{title}': {'; '.join(scored['reasons'])}"
            if scored["reasons"]
            else f"Technical & AMC alignment check ({fit}/10) for '{title}'."
        ),
        action_checklist=["Verify EMD exemption / MSME status", "Attach prior AMC SLA proof", "Confirm bid submission cutoff"],
    )


def _mock_job_fit(user_prompt: str) -> JobFitDraftResult:
    from core.ai.practice import score_text_honestly

    title = _extract_field(user_prompt, "JOB_TITLE") or "Web & Maintenance Project"
    desc = _extract_field(user_prompt, "DESCRIPTION") or user_prompt
    scored = score_text_honestly(title, desc, full_time_penalty=True)
    return JobFitDraftResult(
        fit_score=scored["score"],
        matched_service=scored["matched_service"] or "none",
        cover_letter=(
            f"Hi, reviewed your brief for '{title}'. "
            f"Focus: {scored['reasons'][0] if scored['reasons'] else 'Scoped sprint delivery'}. "
            "Before writing code, we lock staging, Core Web Vitals targets, and milestone QA. "
            "Are you open to a fixed sprint + optional monthly Tech AMC?"
        ),
        amc_upsell_angle="Include optional 30-day post-launch warranty transitioning into a predictable monthly Tech AMC.",
    )


def _mock_variations(user_prompt: str) -> DraftVariationsResult:
    service = _extract_field(user_prompt, "MATCHED_SERVICE") or "tech_amc"
    return DraftVariationsResult(
        variations=[
            DraftVariationItem(
                label="Option A | Diagnostic Checklist",
                hook_style="Step-by-step technical triage",
                reply_text=(
                    "Isolate this in three quick steps before changing code:\n"
                    "1. Clone production to staging and freeze conflicting plugins.\n"
                    "2. Profile mobile LCP, server TTFB, and error logs from the last 72h.\n"
                    "3. Enforce scheduled backups and uptime alerts so regressions never reach checkout.\n\n"
                    f"Happy to share the {service} triage checklist we run on rescue builds if useful."
                ),
            ),
            DraftVariationItem(
                label="Option B | Outcome Proof First",
                hook_style="Peer metric lead-in",
                reply_text=(
                    "Saw a very similar bottleneck on a client storefront recently. Clearing render-blocking scripts "
                    "and separating staging QA from live deploys brought mobile load under 1.8s without touching ad spend.\n\n"
                    "Which stack or host are you running today? Happy to flag the fastest win first."
                ),
            ),
            DraftVariationItem(
                label="Option C | Ultra-Concise Operator Reply",
                hook_style="Direct 3-line Slack/Discord/Reddit reply",
                reply_text=(
                    "Most teams lose time here because updates ship straight to production without an SLA gate. "
                    "Lock a 48h staging window, trim third-party tags blocking LCP, and put automated monitoring on checkout. "
                    "Let me know your CMS/framework and I can point to the first bottleneck."
                ),
            ),
        ]
    )


def _mock_followup(user_prompt: str) -> FollowUpResult:
    booking_url = _extract_field(user_prompt, "BOOKING_URL") or ""
    link_line = (
        f" If you want us to walk through the exact fix live, you can grab a quick slot here: {booking_url}"
        if booking_url
        else " Happy to run a quick 10-minute look and send over concrete fixes if you share the link."
    )
    return FollowUpResult(
        followup_text=(
            "Makes total sense. Usually the quickest path is a 3-point staging audit covering TTFB, script weight, "
            f"and deployment guardrails so nothing breaks on traffic spikes.{link_line}"
        ),
        cta_type="booking_link" if booking_url else "diagnostic_question",
    )


class MockLLMClient:
    """Zero-cost deterministic provider mimicking Gemini Flash & Claude Sonnet contracts."""

    def generate_structured(
        self,
        *,
        model: str,
        system_prompt: str,  # noqa: ARG002
        user_prompt: str,
        schema: type[T],
        temperature: float = 0.0,  # noqa: ARG002
        max_output_tokens: int = 1500,  # noqa: ARG002
    ) -> LLMExecutionResult[T]:
        if schema is TriageResult:
            parsed: BaseModel = _mock_triage(user_prompt)
        elif schema is DraftReplyResult:
            parsed = _mock_draft(user_prompt)
        elif schema is DigestResult:
            parsed = _mock_digest(user_prompt)
        elif schema is SiteAuditBrief:
            parsed = _mock_site_audit(user_prompt)
        elif schema is TrendClusterResult:
            parsed = _mock_trend_cluster(user_prompt)
        elif schema is OutlierDecodeResult:
            parsed = _mock_outlier_decode(user_prompt)
        elif schema is ScriptStudioResult:
            parsed = _mock_script_studio(user_prompt)
        elif schema is OutboundEnrichResult:
            parsed = _mock_outbound_enrich(user_prompt)
        elif schema is OutboundCopyResult:
            parsed = _mock_outbound_copy(user_prompt)
        elif schema is GeMTenderScoreResult:
            parsed = _mock_gem_tender(user_prompt)
        elif schema is JobFitDraftResult:
            parsed = _mock_job_fit(user_prompt)
        elif schema is DraftVariationsResult:
            parsed = _mock_variations(user_prompt)
        elif schema is FollowUpResult:
            parsed = _mock_followup(user_prompt)
        else:
            raise ValueError(f"Unsupported mock schema: {schema.__name__}")

        in_est = max(40, len(user_prompt) // 4)
        out_est = max(30, len(parsed.model_dump_json()) // 4)
        return LLMExecutionResult(
            parsed=parsed,  # type: ignore[arg-type]
            meta=LLMCallMetadata(
                provider="mock",
                model=model,
                input_tokens=in_est,
                output_tokens=out_est,
                latency_ms=12,
            ),
        )
