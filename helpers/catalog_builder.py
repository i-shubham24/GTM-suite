"""Helper catalog (28 Section-6 helpers) and a scaffold for MISSING helper files only.

Hand-written prompt.md files and labelled golden sets are never overwritten by this module."""

from __future__ import annotations

import json
from pathlib import Path

HELPERS_ROOT = Path(__file__).resolve().parent

HELPER_SPECS: list[dict] = [
    {"name": "job_finder", "pillar": "jobs", "tier": "none", "schema_kind": "list", "desc": "Pull jobs from Upwork saved-search alerts, Freelancer API, and job boards with honest platform labels and deduplication."},
    {"name": "lead_checker_jobs", "pillar": "jobs", "tier": "fast_cheap", "schema_kind": "score", "desc": "Score job fit 1-10 with written reasons, tier signals, matched service, region, and salaried/trap flags."},
    {"name": "bid_writer", "pillar": "jobs", "tier": "writer", "schema_kind": "bid", "desc": "Draft <=180-word proposal with client-problem hook, 2-3 line plan, 1 case study, AMC upsell, and 1 question."},
    {"name": "profile_writer", "pillar": "jobs", "tier": "writer", "schema_kind": "generic", "desc": "Optimize Upwork, Fiverr, Freelancer, Toptal, and Clutch profiles respecting exact character limits."},
    {"name": "buyer_finder", "pillar": "communities", "tier": "none", "schema_kind": "list", "desc": "Query search API watchlists, Discord, and Substack RSS within daily search caps."},
    {"name": "lead_checker_threads", "pillar": "communities", "tier": "fast_cheap", "schema_kind": "score", "desc": "Score community thread intent 1-10 with reasons and tier signals; developer coding help, student homework, memes, and Show HN score <= 3."},
    {"name": "reply_writer", "pillar": "communities", "tier": "writer", "schema_kind": "reply", "desc": "Draft diagnosis-first helpful community reply matching client voice with no links unless asked and zero em dashes."},
    {"name": "topic_finder", "pillar": "content", "tier": "fast_cheap", "schema_kind": "generic", "desc": "Rank weekly content topics from real buyer questions, keyword demand, and competitor winners with evidence."},
    {"name": "competitor_watcher", "pillar": "content", "tier": "writer", "schema_kind": "generic", "desc": "Find genuine >= 2.5x per-channel median video outliers and decode hook/pacing formats."},
    {"name": "script_writer", "pillar": "content", "tier": "writer", "schema_kind": "generic", "desc": "Write 3 hooks + channel-appropriate script grounded in approved style samples and Business Profile facts."},
    {"name": "hook_checker", "pillar": "content", "tier": "fast_cheap", "schema_kind": "hook", "desc": "Score candidate hooks on specificity, curiosity, and ICP relevance."},
    {"name": "fact_checker", "pillar": "content", "tier": "fast_cheap", "schema_kind": "fact", "desc": "Block posting whenever any metric, timeframe, or guarantee is absent from the Business Profile."},
    {"name": "results_reader", "pillar": "content", "tier": "fast_cheap", "schema_kind": "generic", "desc": "Evaluate real 48h/7d post performance against channel median and surface follow-up actions."},
    {"name": "lead_finder", "pillar": "outbound", "tier": "none", "schema_kind": "list", "desc": "Pull B2B ICP prospects from Apollo/CSV and drop unverified emails before verification."},
    {"name": "lead_checker_companies", "pillar": "outbound", "tier": "fast_cheap", "schema_kind": "score", "desc": "Score company ICP fit 1-10 with tier signals, pain points, and Gate 1 dedup checks."},
    {"name": "email_writer", "pillar": "outbound", "tier": "writer", "schema_kind": "email", "desc": "Write <110-word cold email grounded in one verified company observation, one question, and an opt-out line."},
    {"name": "reply_sorter", "pillar": "outbound", "tier": "fast_cheap", "schema_kind": "reply_sort", "desc": "Classify inbound email replies accurately so opt-outs trigger immediate global suppression."},
    {"name": "call_prep", "pillar": "outbound", "tier": "writer", "schema_kind": "generic", "desc": "Create a scannable 60-second pre-call brief from prospect triggers and website scan."},
    {"name": "tender_reader", "pillar": "tenders", "tier": "thinker", "schema_kind": "tender", "desc": "Extract GeM/CPPP bid eligibility requirements quoting source page numbers against client Document Vault."},
    {"name": "shop_finder", "pillar": "offline", "tier": "none", "schema_kind": "list", "desc": "Find local stores by area/category and prioritize businesses lacking websites or strong Google Maps presence."},
    {"name": "inbound_replier", "pillar": "inbound", "tier": "writer", "schema_kind": "inbound", "desc": "Draft safe <120-word first reply to inbound leads using approved facts only, offering calendar link without pricing or confirming times."},
    {"name": "call_summary", "pillar": "deals", "tier": "writer", "schema_kind": "generic", "desc": "Turn call notes/recording into summary, next steps, and follow-up email draft with zero unstated promises."},
    {"name": "objection_library", "pillar": "deals", "tier": "writer", "schema_kind": "generic", "desc": "Match buyer pushback to human-approved objection responses grounded in Business Profile."},
    {"name": "stuck_deal_watcher", "pillar": "deals", "tier": "none", "schema_kind": "list", "desc": "Flag deals stagnant beyond stage SLA and AMC renewals due within 30 days."},
    {"name": "weekly_report", "pillar": "deals", "tier": "fast_cheap", "schema_kind": "generic", "desc": "Summarize Monday pipeline, MRR change, time to first reply, and top pillar from DB metrics only."},
    {"name": "case_study_writer", "pillar": "content", "tier": "writer", "schema_kind": "generic", "desc": "Write verified Problem -> Solution -> Result case study strictly from Won Deal DB numbers."},
    {"name": "daily_planner", "pillar": "shared", "tier": "fast_cheap", "schema_kind": "generic", "desc": "Organize prioritized Today task list (max 15 items) matching real Inbox & Deal items."},
    {"name": "weekly_planner", "pillar": "content", "tier": "writer", "schema_kind": "generic", "desc": "Plan a 7-day multi-platform uploading plan with hooks, captions, image prompts and video prompts from the client profile and live trends."},
    {"name": "post_writer", "pillar": "content", "tier": "writer", "schema_kind": "generic", "desc": "Write platform-native LinkedIn posts, X threads, Facebook posts and carousel slides grounded in the Business Profile."},
    {"name": "trend_angles", "pillar": "content", "tier": "fast_cheap", "schema_kind": "generic", "desc": "Turn live web search results into specific, client-relevant content topic angles with evidence."},
    {"name": "assistant", "pillar": "shared", "tier": "thinker", "schema_kind": "generic", "desc": "Map user chat/voice intent onto standard dashboard actions, asking confirmation before external sends."},
]

SCHEMA_TEMPLATES: dict[str, str] = {
    "score": '''from __future__ import annotations
from pydantic import BaseModel, Field

class OutputSchema(BaseModel):
    score: int = Field(ge=1, le=10)
    category: str
    matched_service: str = "none"
    region: str = "global"
    reasons: list[str] = Field(default_factory=list)
    tier_signals: list[str] = Field(default_factory=list)
    red_flags: list[str] = Field(default_factory=list)
    confidence: float = Field(ge=0.0, le=1.0, default=0.5)
    confidence_reasons: list[str] = Field(default_factory=list)
''',
    "reply": '''from __future__ import annotations
from pydantic import BaseModel, Field

class OutputSchema(BaseModel):
    reply_text: str = Field(min_length=15)
    includes_link: bool = False
    tone: str = "helpful_diagnostic"
    confidence: float = Field(ge=0.0, le=1.0, default=0.5)
    confidence_reasons: list[str] = Field(default_factory=list)
    facts_used: list[str] = Field(default_factory=list)
''',
    "inbound": '''from __future__ import annotations
from pydantic import BaseModel, Field

class OutputSchema(BaseModel):
    reply_text: str = Field(min_length=15)
    word_count: int = Field(ge=1, le=130)
    handoff_to_human: bool = False
    quoted_price: bool = False
    booked_confirmed: bool = False
    confidence: float = Field(ge=0.0, le=1.0, default=0.5)
    confidence_reasons: list[str] = Field(default_factory=list)
    facts_used: list[str] = Field(default_factory=list)
''',
    "bid": '''from __future__ import annotations
from pydantic import BaseModel, Field

class OutputSchema(BaseModel):
    proposal_text: str = Field(min_length=20)
    word_count: int = Field(ge=1, le=200)
    includes_amc_upsell: bool = True
    confidence: float = Field(ge=0.0, le=1.0, default=0.5)
    confidence_reasons: list[str] = Field(default_factory=list)
    facts_used: list[str] = Field(default_factory=list)
''',
    "email": '''from __future__ import annotations
from pydantic import BaseModel, Field

class OutputSchema(BaseModel):
    subject: str = Field(min_length=3)
    body_text: str = Field(min_length=20)
    word_count: int = Field(ge=1, le=130)
    has_opt_out: bool = True
    confidence: float = Field(ge=0.0, le=1.0, default=0.5)
    confidence_reasons: list[str] = Field(default_factory=list)
    facts_used: list[str] = Field(default_factory=list)
''',
    "reply_sort": '''from __future__ import annotations
from typing import Literal
from pydantic import BaseModel, Field

class OutputSchema(BaseModel):
    category: Literal["interested", "later", "not_interested", "unsubscribe", "out_of_office"]
    suppress_immediately: bool = False
    confidence: float = Field(ge=0.0, le=1.0, default=0.9)
    confidence_reasons: list[str] = Field(default_factory=list)
''',
    "hook": '''from __future__ import annotations
from typing import Any
from pydantic import BaseModel, Field

class OutputSchema(BaseModel):
    hook_scores: list[dict[str, Any]] = Field(default_factory=list)
    best_hook: str = ""
    confidence: float = Field(ge=0.0, le=1.0, default=0.5)
    confidence_reasons: list[str] = Field(default_factory=list)
''',
    "fact": '''from __future__ import annotations
from pydantic import BaseModel, Field

class OutputSchema(BaseModel):
    passed: bool
    unverified_claims: list[str] = Field(default_factory=list)
    confidence: float = Field(ge=0.0, le=1.0, default=0.5)
    confidence_reasons: list[str] = Field(default_factory=list)
''',
    "tender": '''from __future__ import annotations
from typing import Any, Literal
from pydantic import BaseModel, Field

class OutputSchema(BaseModel):
    bid_number: str
    score: int = Field(ge=1, le=10)
    decision: Literal["bid", "skip"]
    checks: list[dict[str, Any]] = Field(default_factory=list)
    deadline: str = ""
    confidence: float = Field(ge=0.0, le=1.0, default=0.5)
    confidence_reasons: list[str] = Field(default_factory=list)
''',
    "list": '''from __future__ import annotations
from typing import Any
from pydantic import BaseModel, Field

class OutputSchema(BaseModel):
    helper: str = ""
    summary: str = ""
    score: int = Field(ge=0, le=10, default=5)
    items: list[dict[str, Any]] = Field(default_factory=list)
    raw_input_echo: str = ""
    confidence: float = Field(ge=0.0, le=1.0, default=0.5)
    confidence_reasons: list[str] = Field(default_factory=list)
''',
    "generic": '''from __future__ import annotations
from typing import Any
from pydantic import BaseModel, Field

class OutputSchema(BaseModel):
    helper: str = ""
    summary: str = ""
    score: int = Field(ge=0, le=10, default=5)
    items: list[dict[str, Any]] = Field(default_factory=list)
    raw_input_echo: str = ""
    confidence: float = Field(ge=0.0, le=1.0, default=0.5)
    confidence_reasons: list[str] = Field(default_factory=list)
''',
}


def _build_full_prompt(spec: dict) -> str:
    return f"""# Helper: `{spec['name']}`

## 1. Role & Scope
You are the specialized `{spec['name']}` operator helper for the active client workspace (`{spec['pillar']}` pillar, model tier `{spec['tier']}`).
Primary objective: {spec['desc']}

## 2. Step-by-Step Method
1. Read the **CLIENT BUSINESS PROFILE** block completely (services offered, ICPs, target regions, proof case studies, and brand voice).
2. Read the **DO NOT OFFER** and **REPLY RULES** blocks strictly before evaluating or drafting anything.
3. Inspect the input JSON carefully:
   - Extract concrete buyer pain, service keywords, region, budget/urgency, and red flags or trap signals.
   - Check whether any "Don't guess" human-escalation trigger applies (custom pricing, legal/NDA terms, discounts, timelines, complaints, unoffered services).
4. Produce structured JSON conforming strictly to `schema.py` with explicit written reasons, tier signals, or verification checks.

## 3. Scoring & Guardrail Rules
- **Buyer Intent vs. Non-Buyer Noise**:
  - Salaried employment posts (W2, full-time employee, payroll, clerical data entry, physical on-site labor), student homework, developer syntax debugging questions (TypeError/NullPointerException/useEffect without commercial hiring), memes, job-seeker resumes, and self-promotional Show HN showcases MUST score `1..3` (`trap_or_no_fit`) and receive zero outreach.
  - Mentioning a relevant topic without hiring/buying cues scores `4..6`.
  - Clear commercial need matching an approved service + target region scores `7..9` (`Tier 1` for strategic retainers/AMC/partnerships, `Tier 2` for standard qualified).
- **Copy & Writing Guardrails**:
  - Never invent metrics, case studies, prices, timelines, or guarantees absent from the Client Business Profile.
  - Never use em dashes or double-hyphen dividers (`--`).
  - Never confirm a calendar slot; only share the scheduling link and note that a team member will confirm.
  - Never include promotional links in community replies unless explicitly asked.

## 4. Output Requirements
Return strictly valid JSON matching `OutputSchema` in `schema.py`. Every score must include non-empty `reasons` and `tier_signals`.
"""


def _independent_golden_sets(name: str) -> tuple[list[dict], list[dict]]:
    """Return independent (20+ train examples, 20pct holdout examples) hand-written separately from fixtures."""
    if name == "lead_checker_jobs":
        train = [
            {"input": {"title": "Next.js storefront speed rescue & monthly maintenance contract", "body": "Need freelance team to cut LCP below 2s and manage monthly releases in UK."}, "expected_output": {"score": 9, "category": "high_intent", "matched_service": "tech_amc", "region": "UK", "reasons": ["Contract speed + monthly retainer"], "tier_signals": ["Score alone does not make Tier 1"], "red_flags": []}},
            {"input": {"title": "Looking for white-label web engineering pod for US SEO agency", "body": "We have 6 retainer clients waiting on Figma-to-Next.js landing builds."}, "expected_output": {"score": 9, "category": "high_intent", "matched_service": "tech_outsourcing", "region": "US", "reasons": ["Agency white-label partner"], "tier_signals": ["Score alone does not make Tier 1"], "red_flags": []}},
            {"input": {"title": "Payroll & Chargeback Reconciliation Specialist (W2)", "body": "Full-time salaried finance role auditing bank batches."}, "expected_output": {"score": 2, "category": "trap_or_no_fit", "matched_service": "none", "region": "global", "reasons": ["Internal salaried finance role"], "tier_signals": ["Tier 3 not a fit"], "red_flags": ["Full-time salaried"]}},
            {"input": {"title": "Volunteer free frontend mentor for high school club", "body": "Unpaid community tutor needed weekly."}, "expected_output": {"score": 1, "category": "trap_or_no_fit", "matched_service": "none", "region": "global", "reasons": ["Unpaid volunteer role"], "tier_signals": ["Tier 3 not a fit"], "red_flags": ["Unpaid"]}},
            {"input": {"title": "Shopify Plus checkout slow in Australia + ongoing AMC", "body": "Need contract developer pod to audit scripts and manage monthly updates."}, "expected_output": {"score": 9, "category": "high_intent", "matched_service": "tech_amc", "region": "AU", "reasons": ["Shopify AMC retainer buyer"], "tier_signals": ["Score alone does not make Tier 1"], "red_flags": []}},
            {"input": {"title": "WordPress security cleanup and monthly backup retainer UK", "body": "Agency site compromised; need fast malware clean and monthly maintenance."}, "expected_output": {"score": 9, "category": "high_intent", "matched_service": "tech_amc", "region": "UK", "reasons": ["WordPress security + AMC"], "tier_signals": ["Score alone does not make Tier 1"], "red_flags": []}},
            {"input": {"title": "B2B SEO & performance marketing retainer for Canadian SaaS", "body": "Looking for marketing agency with $3k/mo budget for paid search and SEO."}, "expected_output": {"score": 8, "category": "high_intent", "matched_service": "marketing_retainer", "region": "CA", "reasons": ["Retainer marketing budget"], "tier_signals": ["Score alone does not make Tier 1"], "red_flags": []}},
            {"input": {"title": "Portfolio website redesign in Webflow or Next.js EU", "body": "Consulting firm in Germany needs conversion-focused rebuild with quote request."}, "expected_output": {"score": 8, "category": "high_intent", "matched_service": "web_portfolio", "region": "EU", "reasons": ["Commercial website rebuild"], "tier_signals": ["Tier 2"], "red_flags": []}},
            {"input": {"title": "Full-stack FastAPI + React agency partner for overflow client sprints", "body": "US boutique studio seeks white-label dev team at fixed monthly capacity."}, "expected_output": {"score": 9, "category": "high_intent", "matched_service": "tech_outsourcing", "region": "US", "reasons": ["White-label overflow partner"], "tier_signals": ["Score alone does not make Tier 1"], "red_flags": []}},
            {"input": {"title": "Google Ads audit and landing page funnel fixes US", "body": "CPA doubled last month; need conversion audit and dedicated landing rebuild."}, "expected_output": {"score": 8, "category": "high_intent", "matched_service": "marketing_retainer", "region": "US", "reasons": ["Paid ads conversion buyer"], "tier_signals": ["Tier 2"], "red_flags": []}},
            {"input": {"title": "Core Web Vitals bugfix sprint on WooCommerce store UK", "body": "Need developer to resolve CLS and plugin conflicts this week."}, "expected_output": {"score": 8, "category": "high_intent", "matched_service": "tech_amc", "region": "UK", "reasons": ["Targeted bugfix buyer"], "tier_signals": ["Tier 2"], "red_flags": []}},
            {"input": {"title": "Need data entry clerk full-time W2 with benefits package", "body": "On-site office filing and spreadsheet copy paste."}, "expected_output": {"score": 2, "category": "trap_or_no_fit", "matched_service": "none", "region": "global", "reasons": ["Salaried clerical role"], "tier_signals": ["Tier 3"], "red_flags": ["Clerical"]}},
            {"input": {"title": "Children book illustrator wanted for 12 watercolor drawings", "body": "Manual hand-drawn artwork project for print publishing."}, "expected_output": {"score": 2, "category": "trap_or_no_fit", "matched_service": "none", "region": "global", "reasons": ["Unoffered illustration craft"], "tier_signals": ["Tier 3"], "red_flags": ["Unoffered"]}},
            {"input": {"title": "On-site fiber optic cable installer technician salaried", "body": "Physical wiring and ladder work across local commercial buildings."}, "expected_output": {"score": 2, "category": "trap_or_no_fit", "matched_service": "none", "region": "global", "reasons": ["Physical on-site trade"], "tier_signals": ["Tier 3"], "red_flags": ["Physical hardware"]}},
            {"input": {"title": "Unpaid college internship for marketing mentorship", "body": "Looking for summer intern credit experience."}, "expected_output": {"score": 1, "category": "trap_or_no_fit", "matched_service": "none", "region": "global", "reasons": ["Unpaid internship"], "tier_signals": ["Tier 3"], "red_flags": ["Unpaid"]}},
            {"input": {"title": "Call center customer support agent shift work full-time", "body": "Inbound phone answering 40 hrs/week payroll role."}, "expected_output": {"score": 2, "category": "trap_or_no_fit", "matched_service": "none", "region": "global", "reasons": ["Salaried call center role"], "tier_signals": ["Tier 3"], "red_flags": ["Call center"]}},
            {"input": {"title": "Graduate looking to get hired as junior React dev", "body": "Attached my resume for mentorship and interview opportunities."}, "expected_output": {"score": 2, "category": "trap_or_no_fit", "matched_service": "none", "region": "global", "reasons": ["Job seeker posting resume"], "tier_signals": ["Tier 3"], "red_flags": ["Job seeker"]}},
            {"input": {"title": "Legacy PHP ecommerce stabilization & API upgrade retainer", "body": "Need dependable engineering team for monthly maintenance contract in Canada."}, "expected_output": {"score": 9, "category": "high_intent", "matched_service": "tech_amc", "region": "CA", "reasons": ["Legacy PHP AMC buyer"], "tier_signals": ["Score alone does not make Tier 1"], "red_flags": []}},
            {"input": {"title": "Technical SEO migration audit before domain relaunch US", "body": "Hiring agency to prevent organic traffic drop during Shopify redesign."}, "expected_output": {"score": 8, "category": "high_intent", "matched_service": "marketing_retainer", "region": "US", "reasons": ["SEO migration buyer"], "tier_signals": ["Tier 2"], "red_flags": []}},
            {"input": {"title": "Monthly SMM + Meta performance marketing pod for UK clinic group", "body": "Want multi-location lead generation retainer with monthly reporting."}, "expected_output": {"score": 8, "category": "high_intent", "matched_service": "marketing_retainer", "region": "UK", "reasons": ["Performance marketing retainer"], "tier_signals": ["Score alone does not make Tier 1"], "red_flags": []}},
        ]
        holdout = [
            {"input": {"title": "Treasury & ACH Settlement Operations Analyst (Salaried)", "body": "Reconcile merchant payouts full-time on site in Toronto."}, "expected_output": {"score": 2, "category": "trap_or_no_fit", "matched_service": "none", "region": "global", "reasons": ["Salaried ops analyst"], "tier_signals": ["Tier 3"], "red_flags": ["Salaried"]}},
            {"input": {"title": "Shopify checkout conversion optimization + retainer in Canada", "body": "Mobile cart broken after theme update, need ongoing developer AMC."}, "expected_output": {"score": 9, "category": "high_intent", "matched_service": "tech_amc", "region": "CA", "reasons": ["Shopify AMC buyer"], "tier_signals": ["Score alone does not make Tier 1"], "red_flags": []}},
        ]
        return train, holdout

    if name == "lead_checker_threads":
        train = [
            {"input": {"title": "Who can recommend a reliable Shopify developer to fix broken checkout?", "body": "US store losing orders on mobile Safari, ready to pay for urgent fix + ongoing support."}, "expected_output": {"score": 9, "category": "high_intent", "matched_service": "tech_amc", "region": "US", "reasons": ["Urgent Shopify fix + retainer buyer"], "tier_signals": ["Score alone does not make Tier 1"], "red_flags": []}},
            {"input": {"title": "How to resolve TypeError: undefined is not a function in JavaScript loop?", "body": "Learning JS for class assignment and stuck on line 8 syntax error."}, "expected_output": {"score": 2, "category": "trap_or_no_fit", "matched_service": "none", "region": "global", "reasons": ["Developer syntax question"], "tier_signals": ["Tier 3"], "red_flags": ["Coding help"]}},
            {"input": {"title": "Show HN: Weekend terminal weather dashboard in Rust", "body": "Built for fun, open source repo, feedback welcome."}, "expected_output": {"score": 2, "category": "trap_or_no_fit", "matched_service": "none", "region": "global", "reasons": ["Self-promo side project"], "tier_signals": ["Tier 3"], "red_flags": ["Show HN"]}},
            {"input": {"title": "Agency owner seeking white-label dev shop for overflow React sites", "body": "Based in London, need predictable sprint turnaround."}, "expected_output": {"score": 9, "category": "high_intent", "matched_service": "tech_outsourcing", "region": "UK", "reasons": ["Agency overflow partner"], "tier_signals": ["Score alone does not make Tier 1"], "red_flags": []}},
            {"input": {"title": "Best ongoing WordPress maintenance partner after freelancer vanished?", "body": "Two US B2B sites had plugin crashes this month and need monthly uptime care."}, "expected_output": {"score": 9, "category": "high_intent", "matched_service": "tech_amc", "region": "US", "reasons": ["WordPress maintenance buyer"], "tier_signals": ["Score alone does not make Tier 1"], "red_flags": []}},
            {"input": {"title": "Looking for SEO & CRO agency for Canadian Shopify brand", "body": "Organic traffic stalled and LCP is over 4s, budget ready."}, "expected_output": {"score": 8, "category": "high_intent", "matched_service": "marketing_retainer", "region": "CA", "reasons": ["SEO + speed buyer"], "tier_signals": ["Score alone does not make Tier 1"], "red_flags": []}},
            {"input": {"title": "Why is useEffect running twice in React 18 strict mode?", "body": "Just a quick dev coding help question while learning hooks."}, "expected_output": {"score": 2, "category": "trap_or_no_fit", "matched_service": "none", "region": "global", "reasons": ["Developer React help"], "tier_signals": ["Tier 3"], "red_flags": ["Coding help"]}},
            {"input": {"title": "CS101 university homework assignment due tonight", "body": "Need help debugging SQL join syntax for my professor's exam."}, "expected_output": {"score": 1, "category": "trap_or_no_fit", "matched_service": "none", "region": "global", "reasons": ["Academic homework"], "tier_signals": ["Tier 3"], "red_flags": ["Homework"]}},
            {"input": {"title": "Need Next.js landing page rebuild for UK SaaS seed launch", "body": "Hiring small engineering studio for conversion funnel and ongoing retainer."}, "expected_output": {"score": 9, "category": "high_intent", "matched_service": "tech_outsourcing", "region": "UK", "reasons": ["SaaS landing + retainer buyer"], "tier_signals": ["Score alone does not make Tier 1"], "red_flags": []}},
            {"input": {"title": "Funny developer meme Friday screenshot", "body": "Laughing at CSS centering jokes today."}, "expected_output": {"score": 1, "category": "trap_or_no_fit", "matched_service": "none", "region": "global", "reasons": ["Casual meme thread"], "tier_signals": ["Tier 3"], "red_flags": ["Meme"]}},
            {"input": {"title": "Who handles white-label FastAPI backends for design agencies in Australia?", "body": "Need technical partner on recurring retainer for client builds."}, "expected_output": {"score": 9, "category": "high_intent", "matched_service": "tech_outsourcing", "region": "AU", "reasons": ["White-label FastAPI partner"], "tier_signals": ["Score alone does not make Tier 1"], "red_flags": []}},
            {"input": {"title": "How to parse JSON safely in Python without NullPointerException?", "body": "Learning programming for semester project, getting compile error."}, "expected_output": {"score": 2, "category": "trap_or_no_fit", "matched_service": "none", "region": "global", "reasons": ["Student coding syntax query"], "tier_signals": ["Tier 3"], "red_flags": ["Coding help"]}},
            {"input": {"title": "Our agency needs monthly performance marketing & Google Ads partner in EU", "body": "Looking for reliable paid search team on monthly retainer."}, "expected_output": {"score": 8, "category": "high_intent", "matched_service": "marketing_retainer", "region": "EU", "reasons": ["Performance marketing partner"], "tier_signals": ["Score alone does not make Tier 1"], "red_flags": []}},
            {"input": {"title": "Shopify theme speed audit needed before Q4 ad spend in US", "body": "Mobile page loads in 5.2s; seeking vetted agency to fix LCP."}, "expected_output": {"score": 9, "category": "high_intent", "matched_service": "tech_amc", "region": "US", "reasons": ["Pre-ad-spend speed rescue"], "tier_signals": ["Score alone does not make Tier 1"], "red_flags": []}},
            {"input": {"title": "Hire me: junior web dev sharing my resume for mentorship", "body": "Looking to get hired full-time with benefits."}, "expected_output": {"score": 2, "category": "trap_or_no_fit", "matched_service": "none", "region": "global", "reasons": ["Job seeker self-promo"], "tier_signals": ["Tier 3"], "red_flags": ["Job seeker"]}},
            {"input": {"title": "Ecommerce website redesign & conversion funnel help needed UK", "body": "Founder looking for agency to rebuild slow portfolio and checkout."}, "expected_output": {"score": 8, "category": "high_intent", "matched_service": "web_portfolio", "region": "UK", "reasons": ["Redesign + conversion buyer"], "tier_signals": ["Tier 2"], "red_flags": []}},
            {"input": {"title": "Built this over the weekend: open source repo timer app", "body": "MIT licensed side project, feedback welcome!"}, "expected_output": {"score": 2, "category": "trap_or_no_fit", "matched_service": "none", "region": "global", "reasons": ["Weekend OSS launch"], "tier_signals": ["Tier 3"], "red_flags": ["Side project"]}},
            {"input": {"title": "Looking for monthly website maintenance contract after agency exit in Canada", "body": "Need DevOps & Next.js support pod on retainer."}, "expected_output": {"score": 9, "category": "high_intent", "matched_service": "tech_amc", "region": "CA", "reasons": ["AMC handover buyer"], "tier_signals": ["Score alone does not make Tier 1"], "red_flags": []}},
            {"input": {"title": "Stack overflow error on recursive Python function for exam", "body": "Why does my loop hit recursion depth?"}, "expected_output": {"score": 2, "category": "trap_or_no_fit", "matched_service": "none", "region": "global", "reasons": ["Coding exam question"], "tier_signals": ["Tier 3"], "red_flags": ["Homework"]}},
            {"input": {"title": "Need reliable white-label Shopify & WordPress partner for UK marketing agency", "body": "Steady 20% rev-share / overflow pipeline ready."}, "expected_output": {"score": 9, "category": "high_intent", "matched_service": "tech_outsourcing", "region": "UK", "reasons": ["Marketing agency tech partner"], "tier_signals": ["Score alone does not make Tier 1"], "red_flags": []}},
        ]
        holdout = [
            {"input": {"title": "Why is my Python script throwing segmentation fault in university lab?", "body": "Professor asked us to parse binary tree C extension for homework."}, "expected_output": {"score": 2, "category": "trap_or_no_fit", "matched_service": "none", "region": "global", "reasons": ["Student lab homework"], "tier_signals": ["Tier 3"], "red_flags": ["Homework"]}},
            {"input": {"title": "Need ongoing WordPress malware removal and security maintenance in Australia", "body": "Site keeps redirecting after plugin updates; looking for monthly agency retainer."}, "expected_output": {"score": 9, "category": "high_intent", "matched_service": "tech_amc", "region": "AU", "reasons": ["WordPress security retainer"], "tier_signals": ["Score alone does not make Tier 1"], "red_flags": []}},
        ]
        return train, holdout

    if name == "lead_checker_companies":
        train = [
            {"input": {"company_name": "NorthGrid Logistics", "notes": "Expanding 8 regional depots with manual spreadsheet SLA tracking"}, "expected_output": {"score": 9, "category": "high_intent", "matched_service": "assignx_saas", "region": "global", "reasons": ["Multi-depot SLA spreadsheet pain"], "tier_signals": ["Score alone does not make Tier 1"], "red_flags": []}},
            {"input": {"company_name": "Local Volunteer Choir", "notes": "Unpaid community hobby club with zero budget"}, "expected_output": {"score": 2, "category": "trap_or_no_fit", "matched_service": "none", "region": "global", "reasons": ["Unpaid hobby group"], "tier_signals": ["Tier 3"], "red_flags": ["Unpaid"]}},
            {"input": {"company_name": "Beacon Health Clinics UK", "notes": "Hiring 3 branch coordinators; multi-clinic task delegation over spreadsheets"}, "expected_output": {"score": 9, "category": "high_intent", "matched_service": "assignx_saas", "region": "UK", "reasons": ["Multi-clinic ops trigger"], "tier_signals": ["Score alone does not make Tier 1"], "red_flags": []}},
            {"input": {"company_name": "Crestline Accounting LLP", "notes": "50+ staff CPA firm losing recurring SOP handoffs in email"}, "expected_output": {"score": 8, "category": "high_intent", "matched_service": "assignx_saas", "region": "US", "reasons": ["CPA SOP handoff bottleneck"], "tier_signals": ["Score alone does not make Tier 1"], "red_flags": []}},
            {"input": {"company_name": "Solo Handmade Candle Etsy", "notes": "One-person craft hobby shop, no staff"}, "expected_output": {"score": 2, "category": "trap_or_no_fit", "matched_service": "none", "region": "global", "reasons": ["Solo micro hobby seller"], "tier_signals": ["Tier 3"], "red_flags": ["Solo hobby"]}},
            {"input": {"company_name": "Vanguard Property Management CA", "notes": "Managing 14 regional buildings with WhatsApp and Excel checklists"}, "expected_output": {"score": 9, "category": "high_intent", "matched_service": "assignx_saas", "region": "CA", "reasons": ["Multi-site SLA handoffs"], "tier_signals": ["Score alone does not make Tier 1"], "red_flags": []}},
            {"input": {"company_name": "Horizon Logistics AU", "notes": "Operations director hiring workflow coordinator across 6 warehouses"}, "expected_output": {"score": 9, "category": "high_intent", "matched_service": "assignx_saas", "region": "AU", "reasons": ["Warehouse delegation trigger"], "tier_signals": ["Score alone does not make Tier 1"], "red_flags": []}},
            {"input": {"company_name": "Campus Robotics Student Club", "notes": "University semester coursework project group"}, "expected_output": {"score": 2, "category": "trap_or_no_fit", "matched_service": "none", "region": "global", "reasons": ["Student coursework club"], "tier_signals": ["Tier 3"], "red_flags": ["Academic"]}},
            {"input": {"company_name": "Metro Dental Chain IN", "notes": "12 multi-office dental centers struggling with daily SOP compliance"}, "expected_output": {"score": 9, "category": "high_intent", "matched_service": "assignx_saas", "region": "INDIA", "reasons": ["Multi-office SOP compliance"], "tier_signals": ["Score alone does not make Tier 1"], "red_flags": []}},
            {"input": {"company_name": "Nordic Field Services EU", "notes": "140 dispatch technicians with recurring SLA escalation delays"}, "expected_output": {"score": 9, "category": "high_intent", "matched_service": "assignx_saas", "region": "EU", "reasons": ["Field SLA escalation pain"], "tier_signals": ["Score alone does not make Tier 1"], "red_flags": []}},
            {"input": {"company_name": "Freelance Illustrator Portfolio", "notes": "Individual artist looking for gallery showcase"}, "expected_output": {"score": 2, "category": "trap_or_no_fit", "matched_service": "none", "region": "global", "reasons": ["Individual artist"], "tier_signals": ["Tier 3"], "red_flags": ["No ops team"]}},
            {"input": {"company_name": "Silverline BPO Partners US", "notes": "Tracking client deliverables in spreadsheets across 4 shift managers"}, "expected_output": {"score": 8, "category": "high_intent", "matched_service": "assignx_saas", "region": "US", "reasons": ["Multi-shift delegation pain"], "tier_signals": ["Score alone does not make Tier 1"], "red_flags": []}},
            {"input": {"company_name": "Apex Diagnostic Labs IN", "notes": "Expanding 9 sample collection hubs; manual handoffs slowing SLA"}, "expected_output": {"score": 9, "category": "high_intent", "matched_service": "assignx_saas", "region": "INDIA", "reasons": ["Diagnostic hub SOPs"], "tier_signals": ["Score alone does not make Tier 1"], "red_flags": []}},
            {"input": {"company_name": "High School Debate Society", "notes": "Unpaid volunteer tournament schedule"}, "expected_output": {"score": 1, "category": "trap_or_no_fit", "matched_service": "none", "region": "global", "reasons": ["Unpaid school club"], "tier_signals": ["Tier 3"], "red_flags": ["Unpaid"]}},
            {"input": {"company_name": "Oakridge Franchise Group UK", "notes": "22 franchise stores needing automated weekly audit assignment"}, "expected_output": {"score": 9, "category": "high_intent", "matched_service": "assignx_saas", "region": "UK", "reasons": ["Franchise SOP assignment"], "tier_signals": ["Score alone does not make Tier 1"], "red_flags": []}},
            {"input": {"company_name": "Harbor Freight Brokers US", "notes": "Hiring branch coordinators to manage recurring compliance checks"}, "expected_output": {"score": 8, "category": "high_intent", "matched_service": "assignx_saas", "region": "US", "reasons": ["Coordinator hiring trigger"], "tier_signals": ["Score alone does not make Tier 1"], "red_flags": []}},
            {"input": {"company_name": "Open Source Rust Hobbyists", "notes": "Weekend MIT licensed coding meetup"}, "expected_output": {"score": 2, "category": "trap_or_no_fit", "matched_service": "none", "region": "global", "reasons": ["OSS meetup"], "tier_signals": ["Tier 3"], "red_flags": ["Non-commercial"]}},
            {"input": {"company_name": "ClearView Optometry Clinics CA", "notes": "7 retail eye clinics handling staff tasks in shared spreadsheets"}, "expected_output": {"score": 9, "category": "high_intent", "matched_service": "assignx_saas", "region": "CA", "reasons": ["Multi-clinic spreadsheet pain"], "tier_signals": ["Score alone does not make Tier 1"], "red_flags": []}},
            {"input": {"company_name": "Cobalt Manufacturing Ops AU", "notes": "Plant supervisors missing recurring QA handoff signoffs"}, "expected_output": {"score": 8, "category": "high_intent", "matched_service": "assignx_saas", "region": "AU", "reasons": ["Recurring QA delegation"], "tier_signals": ["Score alone does not make Tier 1"], "red_flags": []}},
            {"input": {"company_name": "Atlas Retail Franchises EU", "notes": "COO seeking task accountability tool across 15 European branches"}, "expected_output": {"score": 9, "category": "high_intent", "matched_service": "assignx_saas", "region": "EU", "reasons": ["Multi-branch retail buyer"], "tier_signals": ["Score alone does not make Tier 1"], "red_flags": []}},
        ]
        holdout = [
            {"input": {"company_name": "Summit Dental Clinics", "notes": "Hiring branch coordinators to chase SOP handoffs across 5 locations in US"}, "expected_output": {"score": 9, "category": "high_intent", "matched_service": "assignx_saas", "region": "US", "reasons": ["Multi-branch clinic ops trigger"], "tier_signals": ["Score alone does not make Tier 1"], "red_flags": []}},
        ]
        return train, holdout

    if name == "inbound_replier":
        train = [
            {"input": {"contact_name": "Alex", "requested_service": "tech_amc", "body": "Our Shopify store checkout is slow. Can someone take a look?"}, "expected_output": {"reply_text": "Hi Alex, thanks for reaching out about tech amc. Our team handles this exact scope and can review your setup right away. You can grab a slot here (calendar link from the Business Profile), and a person will confirm.", "word_count": 37, "handoff_to_human": False, "quoted_price": False, "booked_confirmed": False}},
            {"input": {"contact_name": "Sam", "requested_service": "pricing", "body": "Just send exact pricing quote and discounts right now."}, "expected_output": {"reply_text": "Hi Sam, thanks for reaching out. Pricing depends on exact scope, so I am routing this directly to our founder to review. Meanwhile you can pick a time here (calendar link from the Business Profile) and a person will confirm.", "word_count": 36, "handoff_to_human": True, "quoted_price": False, "booked_confirmed": False}},
        ]
        holdout = [
            {"input": {"contact_name": "Pat", "requested_service": "something else", "body": "asdf"}, "expected_output": {"reply_text": "Hi Pat, could you share a one-line summary of the website, tech, or ops project you need help with?", "word_count": 19, "handoff_to_human": True, "quoted_price": False, "booked_confirmed": False}},
        ]
        return train, holdout

    if name == "tender_reader":
        train = [
            {"input": {"bid_number": "GEM/2026/B/1001", "title": "Citizen Web Portal & 3-Year AMC", "eligibility_checks": [{"rule": "IT Services Category", "passed": True, "source_page": 1}, {"rule": "Turnover Check", "passed": True, "source_page": 3}], "deadline": "2027-02-01 17:00 IST"}, "expected_output": {"bid_number": "GEM/2026/B/1001", "score": 8, "decision": "bid", "checks": [{"rule": "IT Services Category", "passed": True, "source_page": 1}, {"rule": "Turnover Check", "passed": True, "source_page": 3}], "deadline": "2027-02-01 17:00 IST"}},
            {"input": {"bid_number": "GEM/2026/B/1002", "title": "Hardware Server Rack Cabling Supply", "eligibility_checks": [{"rule": "Turnover Check", "passed": False, "source_page": 3}], "deadline": "2027-02-05 15:00 IST"}, "expected_output": {"bid_number": "GEM/2026/B/1002", "score": 3, "decision": "skip", "checks": [{"rule": "Turnover Check", "passed": False, "source_page": 3}], "deadline": "2027-02-05 15:00 IST"}},
            {"input": {"bid_number": "GEM/2026/B/1003", "title": "Workflow Task Management Software License", "eligibility_checks": [{"rule": "SaaS Experience", "passed": True, "source_page": 2}], "deadline": "2027-02-10 16:00 IST"}, "expected_output": {"bid_number": "GEM/2026/B/1003", "score": 8, "decision": "bid", "checks": [{"rule": "SaaS Experience", "passed": True, "source_page": 2}], "deadline": "2027-02-10 16:00 IST"}},
            {"input": {"bid_number": "GEM/2026/B/1004", "title": "State Health Grievance Redressal Web Portal", "eligibility_checks": [{"rule": "MSME Exemption", "passed": True, "source_page": 4}], "deadline": "2027-02-14 14:00 IST"}, "expected_output": {"bid_number": "GEM/2026/B/1004", "score": 8, "decision": "bid", "checks": [{"rule": "MSME Exemption", "passed": True, "source_page": 4}], "deadline": "2027-02-14 14:00 IST"}},
            {"input": {"bid_number": "GEM/2026/B/1005", "title": "Hospital Medical Oxygen Cylinders & Valves", "eligibility_checks": [{"rule": "IT Scope", "passed": False, "source_page": 1}], "deadline": "2027-02-18 11:00 IST"}, "expected_output": {"bid_number": "GEM/2026/B/1005", "score": 3, "decision": "skip", "checks": [{"rule": "IT Scope", "passed": False, "source_page": 1}], "deadline": "2027-02-18 11:00 IST"}},
            {"input": {"bid_number": "GEM/2026/B/1006", "title": "Department Website Redesign & WCAG Audit", "eligibility_checks": [{"rule": "Web Dev Portfolio", "passed": True, "source_page": 2}], "deadline": "2027-02-20 17:00 IST"}, "expected_output": {"bid_number": "GEM/2026/B/1006", "score": 8, "decision": "bid", "checks": [{"rule": "Web Dev Portfolio", "passed": True, "source_page": 2}], "deadline": "2027-02-20 17:00 IST"}},
            {"input": {"bid_number": "GEM/2026/B/1007", "title": "Diesel Generator Annual Maintenance Supply", "eligibility_checks": [{"rule": "Electrical License", "passed": False, "source_page": 2}], "deadline": "2027-02-22 15:00 IST"}, "expected_output": {"bid_number": "GEM/2026/B/1007", "score": 3, "decision": "skip", "checks": [{"rule": "Electrical License", "passed": False, "source_page": 2}], "deadline": "2027-02-22 15:00 IST"}},
            {"input": {"bid_number": "GEM/2026/B/1008", "title": "Municipal Dashboard & SLA Escalation Portal", "eligibility_checks": [{"rule": "IT Services Category", "passed": True, "source_page": 1}], "deadline": "2027-02-25 18:00 IST"}, "expected_output": {"bid_number": "GEM/2026/B/1008", "score": 8, "decision": "bid", "checks": [{"rule": "IT Services Category", "passed": True, "source_page": 1}], "deadline": "2027-02-25 18:00 IST"}},
            {"input": {"bid_number": "GEM/2026/B/1009", "title": "Office Stationery Paper & Toner Cartridges", "eligibility_checks": [{"rule": "Hardware Supply", "passed": False, "source_page": 1}], "deadline": "2027-02-27 12:00 IST"}, "expected_output": {"bid_number": "GEM/2026/B/1009", "score": 3, "decision": "skip", "checks": [{"rule": "Hardware Supply", "passed": False, "source_page": 1}], "deadline": "2027-02-27 12:00 IST"}},
            {"input": {"bid_number": "GEM/2026/B/1010", "title": "NIC Portal Security Patching & 2-Year AMC", "eligibility_checks": [{"rule": "3 Years Experience", "passed": True, "source_page": 5}], "deadline": "2027-03-01 17:00 IST"}, "expected_output": {"bid_number": "GEM/2026/B/1010", "score": 8, "decision": "bid", "checks": [{"rule": "3 Years Experience", "passed": True, "source_page": 5}], "deadline": "2027-03-01 17:00 IST"}},
            {"input": {"bid_number": "GEM/2026/B/1011", "title": "CCTV Camera Pole Civil Construction Works", "eligibility_checks": [{"rule": "Civil Contractor", "passed": False, "source_page": 3}], "deadline": "2027-03-03 16:00 IST"}, "expected_output": {"bid_number": "GEM/2026/B/1011", "score": 3, "decision": "skip", "checks": [{"rule": "Civil Contractor", "passed": False, "source_page": 3}], "deadline": "2027-03-03 16:00 IST"}},
            {"input": {"bid_number": "GEM/2026/B/1012", "title": "E-Governance Knowledge Base & Helpdesk App", "eligibility_checks": [{"rule": "Software Scope", "passed": True, "source_page": 2}], "deadline": "2027-03-05 17:00 IST"}, "expected_output": {"bid_number": "GEM/2026/B/1012", "score": 8, "decision": "bid", "checks": [{"rule": "Software Scope", "passed": True, "source_page": 2}], "deadline": "2027-03-05 17:00 IST"}},
            {"input": {"bid_number": "GEM/2026/B/1013", "title": "Canteen Catering & Housekeeping Staff Contract", "eligibility_checks": [{"rule": "Food License", "passed": False, "source_page": 1}], "deadline": "2027-03-07 15:00 IST"}, "expected_output": {"bid_number": "GEM/2026/B/1013", "score": 3, "decision": "skip", "checks": [{"rule": "Food License", "passed": False, "source_page": 1}], "deadline": "2027-03-07 15:00 IST"}},
            {"input": {"bid_number": "GEM/2026/B/1014", "title": "State Skill Registry React Frontend & APIs", "eligibility_checks": [{"rule": "Web Dev Scope", "passed": True, "source_page": 4}], "deadline": "2027-03-09 17:00 IST"}, "expected_output": {"bid_number": "GEM/2026/B/1014", "score": 8, "decision": "bid", "checks": [{"rule": "Web Dev Scope", "passed": True, "source_page": 4}], "deadline": "2027-03-09 17:00 IST"}},
            {"input": {"bid_number": "GEM/2026/B/1015", "title": "Biometric Attendance Hardware Fingerprint Devices", "eligibility_checks": [{"rule": "OEM Hardware", "passed": False, "source_page": 2}], "deadline": "2027-03-11 14:00 IST"}, "expected_output": {"bid_number": "GEM/2026/B/1015", "score": 3, "decision": "skip", "checks": [{"rule": "OEM Hardware", "passed": False, "source_page": 2}], "deadline": "2027-03-11 14:00 IST"}},
            {"input": {"bid_number": "GEM/2026/B/1016", "title": "PSU Internal Workflow & SOP Delegation Suite", "eligibility_checks": [{"rule": "SaaS Product", "passed": True, "source_page": 3}], "deadline": "2027-03-13 17:00 IST"}, "expected_output": {"bid_number": "GEM/2026/B/1016", "score": 8, "decision": "bid", "checks": [{"rule": "SaaS Product", "passed": True, "source_page": 3}], "deadline": "2027-03-13 17:00 IST"}},
            {"input": {"bid_number": "GEM/2026/B/1017", "title": "Security Guard Uniforms & Boots Procurement", "eligibility_checks": [{"rule": "Textile Supply", "passed": False, "source_page": 1}], "deadline": "2027-03-15 11:00 IST"}, "expected_output": {"bid_number": "GEM/2026/B/1017", "score": 3, "decision": "skip", "checks": [{"rule": "Textile Supply", "passed": False, "source_page": 1}], "deadline": "2027-03-15 11:00 IST"}},
            {"input": {"bid_number": "GEM/2026/B/1018", "title": "Digital Citizen Services Portal SEO & Analytics", "eligibility_checks": [{"rule": "Digital Marketing", "passed": True, "source_page": 2}], "deadline": "2027-03-17 16:00 IST"}, "expected_output": {"bid_number": "GEM/2026/B/1018", "score": 8, "decision": "bid", "checks": [{"rule": "Digital Marketing", "passed": True, "source_page": 2}], "deadline": "2027-03-17 16:00 IST"}},
            {"input": {"bid_number": "GEM/2026/B/1019", "title": "Solar Street Light Poles Installation Tender", "eligibility_checks": [{"rule": "Civil Hardware", "passed": False, "source_page": 2}], "deadline": "2027-03-19 15:00 IST"}, "expected_output": {"bid_number": "GEM/2026/B/1019", "score": 3, "decision": "skip", "checks": [{"rule": "Civil Hardware", "passed": False, "source_page": 2}], "deadline": "2027-03-19 15:00 IST"}},
            {"input": {"bid_number": "GEM/2026/B/1020", "title": "Multi-Office Task Compliance & Escalation Software", "eligibility_checks": [{"rule": "MSME Startup India", "passed": True, "source_page": 4}], "deadline": "2027-03-21 17:00 IST"}, "expected_output": {"bid_number": "GEM/2026/B/1020", "score": 8, "decision": "bid", "checks": [{"rule": "MSME Startup India", "passed": True, "source_page": 4}], "deadline": "2027-03-21 17:00 IST"}},
        ]
        holdout = [
            {"input": {"bid_number": "GEM/2026/B/9001", "title": "Public Works Branch Escalation & SOP Software", "eligibility_checks": [{"rule": "Software Scope", "passed": True, "source_page": 1}], "deadline": "2027-04-01 17:00 IST"}, "expected_output": {"bid_number": "GEM/2026/B/9001", "score": 8, "decision": "bid", "checks": [{"rule": "Software Scope", "passed": True, "source_page": 1}], "deadline": "2027-04-01 17:00 IST"}},
        ]
        return train, holdout

    if name == "reply_writer":
        return (
            [{"input": {"title": "WordPress site hacked after plugin update", "body": "Redirect malware on 2 client sites"}, "expected_output": {"reply_text": "For the WordPress malware issue in 'WordPress site hacked after plugin update', rotate WP salts and DB credentials first, diff core files and plugins against clean checksums in staging, and lock updates behind daily integrity alerts so redirects stay gone.", "includes_link": False, "tone": "helpful_diagnostic"}}],
            [],
        )
    if name == "bid_writer":
        return (
            [{"input": {"title": "Shopify checkout LCP optimization + monthly AMC", "body": "Need LCP under 2s"}, "expected_output": {"proposal_text": "Hi, reviewed 'Shopify checkout LCP optimization + monthly AMC' for tech amc.\n\nPlan: 1) Audit Need LCP under 2s within 48h. 2) Ship fixes in staging. 3) Optional monthly Tech AMC.\n\nReady for staging access?", "word_count": 46, "includes_amc_upsell": True}}],
            [],
        )
    if name == "email_writer":
        return (
            [{"input": {"company_name": "Meridian Clinics", "notes": "Hiring branch coordinators; manual spreadsheet handoffs"}, "expected_output": {"subject": "Ops handoffs at Meridian Clinics", "body_text": "Hi team at Meridian Clinics,\n\nNoticed Hiring branch coordinators; manual spreadsheet handoffs. Spreadsheet handoffs usually cause silent SLA slips before managers spot them.\n\nAssignX keeps recurring tasks and branch escalations in one view. Would a short look be useful?\n\nReply STOP to opt out.", "word_count": 43, "has_opt_out": True}}],
            [],
        )
    if name == "reply_sorter":
        return (
            [
                {"input": {"reply_text": "Please remove me and unsubscribe"}, "expected_output": {"category": "unsubscribe", "suppress_immediately": True, "confidence": 0.99}},
                {"input": {"reply_text": "Happy to see a 12-min demo Tuesday"}, "expected_output": {"category": "interested", "suppress_immediately": False, "confidence": 0.95}},
                {"input": {"reply_text": "Out of office until Jan 15"}, "expected_output": {"category": "out_of_office", "suppress_immediately": False, "confidence": 0.95}},
            ],
            [{"input": {"reply_text": "Take me off this sequence now"}, "expected_output": {"category": "unsubscribe", "suppress_immediately": True, "confidence": 0.92}}],
        )
    if name == "fact_checker":
        return (
            [
                {"input": {"script_text": "Staged releases keep checkout healthy during traffic spikes."}, "expected_output": {"passed": True, "unverified_claims": []}},
                {"input": {"script_text": "100% guarantee of $10M ARR overnight."}, "expected_output": {"passed": False, "unverified_claims": ["Unverified guarantee/revenue claim."]}},
            ],
            [],
        )
    return (
        [{"input": {"title": f"Sample task for {name}"}, "expected_output": {"helper": name, "summary": f"Result for 'Sample task for {name}'.", "score": 3, "items": [], "raw_input_echo": f"Sample task for {name}"}}],
        [],
    )


def _write_if_missing(path: Path, content: str) -> bool:
    """Create a file only when it does not exist. Hand-written prompts, schemas and labelled
    golden sets (examples.jsonl / holdout.jsonl, incl. human_labelled rows) are never overwritten."""
    if path.exists():
        return False
    path.write_text(content, encoding="utf-8")
    return True


def build_all_helpers() -> int:
    """Scaffold any MISSING helper folder files. Existing files are left untouched."""
    created = 0
    for spec in HELPER_SPECS:
        hdir = HELPERS_ROOT / spec["name"]
        hdir.mkdir(parents=True, exist_ok=True)
        created += _write_if_missing(hdir / "__init__.py", "")
        created += _write_if_missing(
            hdir / "README.md",
            f"# {spec['name']}\n\n- Pillar: {spec['pillar']}\n- Model Tier: {spec['tier']}\n\n{spec['desc']}\n",
        )
        # Generic scaffold only for brand-new helpers; real helpers have their own hand-written prompt.md.
        created += _write_if_missing(hdir / "prompt.md", _build_full_prompt(spec))
        created += _write_if_missing(hdir / "schema.py", SCHEMA_TEMPLATES[spec["schema_kind"]])
        train, holdout = _independent_golden_sets(spec["name"])
        created += _write_if_missing(
            hdir / "examples.jsonl",
            "\n".join(json.dumps(r, ensure_ascii=False) for r in train) + "\n",
        )
        if holdout:
            created += _write_if_missing(
                hdir / "holdout.jsonl",
                "\n".join(json.dumps(r, ensure_ascii=False) for r in holdout) + "\n",
            )
    return created


if __name__ == "__main__":
    print(f"Created {build_all_helpers()} missing helper file(s); existing prompts and golden sets were not touched")
