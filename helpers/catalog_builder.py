"""Create all 23 Section-6 AI & workflow helper folders with prompt.md, schema.py, examples.jsonl, README.md."""

from __future__ import annotations

import json
from pathlib import Path

from core.connectors.practice.fixtures_builder import (
    build_apollo_fixture,
    build_gem_fixture,
    build_jobs_fixture,
    build_threads_fixture,
)

HELPERS_ROOT = Path(__file__).resolve().parent

HELPER_SPECS: list[dict] = [
    {"name": "job_finder", "pillar": "1. Get Listed & Win Jobs", "tier": "none", "schema_kind": "list", "desc": "Pull jobs from Upwork alerts, Freelancer API, and job boards with honest platform labels and deduplication."},
    {"name": "lead_checker_jobs", "pillar": "1. Get Listed & Win Jobs", "tier": "fast_cheap", "schema_kind": "score", "desc": "Score job fit 1-10 with written reasons, matched service, region, and trap/full-time flags."},
    {"name": "bid_writer", "pillar": "1. Get Listed & Win Jobs", "tier": "writer", "schema_kind": "bid", "desc": "Draft <=180-word proposal with hook, 2-3 line plan, 1 case study, AMC upsell, and 1 question."},
    {"name": "profile_writer", "pillar": "1. Get Listed & Win Jobs", "tier": "writer", "schema_kind": "generic", "desc": "Write/improve platform profile titles, overviews, gig packages, and FAQs within character limits."},
    {"name": "buyer_finder", "pillar": "3. Communities", "tier": "none", "schema_kind": "list", "desc": "Query search API watchlists, Discord, and Substack RSS within daily budget caps."},
    {"name": "lead_checker_threads", "pillar": "3. Communities", "tier": "fast_cheap", "schema_kind": "score", "desc": "Score thread buyer intent 1-10 with reasons; traps (Show HN, homework, memes, interns) score <= 3."},
    {"name": "reply_writer", "pillar": "3. Communities", "tier": "writer", "schema_kind": "reply", "desc": "Draft helpful diagnosis-first community reply with no links unless asked and zero em dashes."},
    {"name": "topic_finder", "pillar": "2. Content", "tier": "fast_cheap", "schema_kind": "generic", "desc": "Rank content topics from buyer questions, keyword demand, and competitor winners with evidence."},
    {"name": "competitor_watcher", "pillar": "2. Content", "tier": "writer", "schema_kind": "generic", "desc": "Identify true >= 2.5x per-channel median video outliers and decode hook/format patterns."},
    {"name": "script_writer", "pillar": "2. Content", "tier": "writer", "schema_kind": "generic", "desc": "Write 3 hooks and a channel-formatted script grounded in style samples."},
    {"name": "hook_checker", "pillar": "2. Content", "tier": "fast_cheap", "schema_kind": "hook", "desc": "Score candidate video/post hooks against clarity, curiosity, and ICP relevance rubric."},
    {"name": "fact_checker", "pillar": "2. Content", "tier": "fast_cheap", "schema_kind": "fact", "desc": "Flag any unverified metric or guarantee not backed by the Business Profile before publishing."},
    {"name": "results_reader", "pillar": "2. Content", "tier": "fast_cheap", "schema_kind": "generic", "desc": "Review 48h/7d post metrics against channel median and recommend next topic/follow-up actions."},
    {"name": "lead_finder", "pillar": "4. Outbound", "tier": "none", "schema_kind": "list", "desc": "Pull verified B2B ICP prospects and drop risky/unverified email addresses."},
    {"name": "lead_checker_companies", "pillar": "4. Outbound", "tier": "fast_cheap", "schema_kind": "score", "desc": "Score company ICP fit 1-10 with written operational pain and AssignX/agency trigger reasons."},
    {"name": "email_writer", "pillar": "4. Outbound", "tier": "writer", "schema_kind": "email", "desc": "Write <110-word personalized email grounded in 1 real site fact plus 1 question and opt-out line."},
    {"name": "reply_sorter", "pillar": "4. Outbound", "tier": "fast_cheap", "schema_kind": "reply_sort", "desc": "Classify inbound email replies (interested, later, not_interested, unsubscribe, out_of_office)."},
    {"name": "call_prep", "pillar": "4. Outbound", "tier": "writer", "schema_kind": "generic", "desc": "Generate a 60-second cold call or discovery pre-call brief from prospect triggers and site scan."},
    {"name": "tender_reader", "pillar": "5. Govt Tenders", "tier": "thinker", "schema_kind": "tender", "desc": "Extract GeM/CPPP eligibility requirements, deadlines, and document pass/fail checks quoting source pages."},
    {"name": "shop_finder", "pillar": "6. Offline & Partners", "tier": "none", "schema_kind": "list", "desc": "Pull local businesses by area/category and score missing-website/GBP opportunity."},
    {"name": "case_study_writer", "pillar": "Shared", "tier": "writer", "schema_kind": "generic", "desc": "Draft verified Problem -> Solution -> Result portfolio case study from won deals using real numbers."},
    {"name": "daily_planner", "pillar": "Shared", "tier": "fast_cheap", "schema_kind": "generic", "desc": "Build prioritized Today task list (max 15 items) across all pillar queues and deadlines."},
    {"name": "assistant", "pillar": "Shared", "tier": "thinker", "schema_kind": "generic", "desc": "Natural-language Assistant mapping text/voice requests onto dashboard button actions with confirmation gates."},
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
    red_flags: list[str] = Field(default_factory=list)
''',
    "reply": '''from __future__ import annotations
from pydantic import BaseModel, Field

class OutputSchema(BaseModel):
    reply_text: str = Field(min_length=15)
    includes_link: bool = False
    tone: str = "helpful_diagnostic"
''',
    "bid": '''from __future__ import annotations
from pydantic import BaseModel, Field

class OutputSchema(BaseModel):
    proposal_text: str = Field(min_length=20)
    word_count: int = Field(ge=1, le=200)
    includes_amc_upsell: bool = True
''',
    "email": '''from __future__ import annotations
from pydantic import BaseModel, Field

class OutputSchema(BaseModel):
    subject: str = Field(min_length=3)
    body_text: str = Field(min_length=20)
    word_count: int = Field(ge=1, le=130)
    has_opt_out: bool = True
''',
    "reply_sort": '''from __future__ import annotations
from typing import Literal
from pydantic import BaseModel, Field

class OutputSchema(BaseModel):
    category: Literal["interested", "later", "not_interested", "unsubscribe", "out_of_office"]
    suppress_immediately: bool = False
    confidence: float = Field(ge=0.0, le=1.0, default=0.9)
''',
    "hook": '''from __future__ import annotations
from typing import Any
from pydantic import BaseModel, Field

class OutputSchema(BaseModel):
    hook_scores: list[dict[str, Any]] = Field(default_factory=list)
    best_hook: str = ""
''',
    "fact": '''from __future__ import annotations
from pydantic import BaseModel, Field

class OutputSchema(BaseModel):
    passed: bool
    unverified_claims: list[str] = Field(default_factory=list)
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
''',
}


def _examples_for_helper(name: str) -> list[dict]:
    if name == "lead_checker_jobs":
        return [
            {
                "input": {"title": r["title"], "body": r["body"], "platform": r["platform"]},
                "expected_output": {
                    "score": r["expected_score"],
                    "category": "high_intent" if r["expected_score"] >= 7 else "trap_or_no_fit",
                    "matched_service": r["expected_service"],
                    "region": r["region"],
                    "reasons": [f"Recorded job benchmark ({r['job_type']})"],
                    "red_flags": ["Full-time / outside agency scope"] if r["expected_score"] <= 3 else [],
                },
            }
            for r in build_jobs_fixture()[:60]
        ]
    if name == "lead_checker_threads":
        return [
            {
                "input": {"title": r["title"], "body": r["body"], "platform": r["platform"]},
                "expected_output": {
                    "score": r["expected_intent"],
                    "category": "high_intent" if r["expected_intent"] >= 7 else "trap_or_no_fit",
                    "matched_service": r["expected_service"],
                    "region": r["region"],
                    "reasons": [f"Recorded thread benchmark ({r['platform']})"],
                    "red_flags": ["Non-buyer trap thread"] if r["expected_intent"] <= 3 else [],
                },
            }
            for r in build_threads_fixture()[:80]
        ]
    if name == "lead_checker_companies":
        return [
            {
                "input": {"company_name": r["company_name"], "notes": r["notes"], "region": r["region"]},
                "expected_output": {
                    "score": r["expected_score"],
                    "category": "high_intent" if r["expected_score"] >= 7 else "low_intent",
                    "matched_service": "assignx_saas" if r["expected_score"] >= 7 else "none",
                    "region": r["region"],
                    "reasons": [r["notes"]],
                    "red_flags": [] if r["expected_score"] >= 7 else ["Unverified domain / weak fit"],
                },
            }
            for r in build_apollo_fixture()[:25]
        ]
    if name == "tender_reader":
        return [
            {
                "input": {"bid_number": r["bid_number"], "title": r["title"], "eligibility_checks": r["eligibility_checks"], "deadline": r["deadline"]},
                "expected_output": {
                    "bid_number": r["bid_number"],
                    "score": r["expected_score"],
                    "decision": "bid" if r["expected_score"] >= 7 else "skip",
                    "checks": r["eligibility_checks"],
                    "deadline": r["deadline"],
                },
            }
            for r in build_gem_fixture()[:25]
        ]
    if name == "reply_writer":
        return [
            {
                "input": {"title": "Anyone know how to stop WordPress sites getting hacked after plugin updates?", "body": "Two client sites in Berlin got hit with redirect malware."},
                "expected_output": {
                    "reply_text": "Rotate WP salts and DB creds first, clean infected core/plugin checksums in staging, and lock updates behind daily file-integrity monitoring so malware redirects do not come back.",
                    "includes_link": False,
                    "tone": "helpful_diagnostic",
                },
            }
        ]
    if name == "bid_writer":
        return [
            {
                "input": {"title": "Shopify checkout LCP optimization + monthly AMC", "body": "Need LCP under 2s and monthly monitoring"},
                "expected_output": {
                    "proposal_text": "Hi, reviewed your Shopify checkout brief. Plan: 1) Audit blocking app scripts in 48h, 2) Move fixes to staging, 3) Optional monthly Tech AMC. Case study: cut LCP from 4.6s to 1.8s. Ready for staging access?",
                    "word_count": 37,
                    "includes_amc_upsell": True,
                },
            }
        ]
    if name == "email_writer":
        return [
            {
                "input": {"company_name": "Meridian Clinics", "notes": "Hiring 3 branch coordinators; reporting stuck in spreadsheets"},
                "expected_output": {
                    "subject": "Quick question on ops handoffs at Meridian Clinics",
                    "body_text": "Hi team at Meridian Clinics, noticed you are hiring 3 branch coordinators. AssignX replaces spreadsheet chasing with automated branch SLA alerts. Open to a 12-min demo? Reply STOP to opt out.",
                    "word_count": 31,
                    "has_opt_out": True,
                },
            }
        ]
    if name == "fact_checker":
        return [
            {
                "input": {"script_text": "We helped cut checkout LCP from 4.6s to 1.8s via staged releases."},
                "expected_output": {"passed": True, "unverified_claims": []},
            },
            {
                "input": {"script_text": "We offer a 100% guarantee of $10M revenue next week."},
                "expected_output": {"passed": False, "unverified_claims": ["Unverified guarantee/revenue claim not present in Business Profile."]},
            },
        ]
    if name == "reply_sorter":
        return [
            {"input": {"reply_text": "Please unsubscribe me from this list"}, "expected_output": {"category": "unsubscribe", "suppress_immediately": True, "confidence": 0.99}},
            {"input": {"reply_text": "I am out of office until Jan 12"}, "expected_output": {"category": "out_of_office", "suppress_immediately": False, "confidence": 0.96}},
            {"input": {"reply_text": "Happy to see a 12-min demo Thursday"}, "expected_output": {"category": "interested", "suppress_immediately": False, "confidence": 0.95}},
        ]
    return [
        {
            "input": {"title": f"Sample task for {name}", "body": "Verified sample input"},
            "expected_output": {
                "helper": name,
                "summary": f"Completed {name} sample step.",
                "score": 8,
                "items": [{"label": "sample_item", "status": "ok"}],
                "raw_input_echo": f"Sample task for {name}",
            },
        }
    ]


def build_all_helpers() -> int:
    for spec in HELPER_SPECS:
        hdir = HELPERS_ROOT / spec["name"]
        hdir.mkdir(parents=True, exist_ok=True)
        (hdir / "__init__.py").write_text("", encoding="utf-8")
        (hdir / "README.md").write_text(
            f"# {spec['name']}\n\n- Pillar: {spec['pillar']}\n- Model Tier: {spec['tier']}\n\n{spec['desc']}\n",
            encoding="utf-8",
        )
        (hdir / "prompt.md").write_text(
            f"You are `{spec['name']}` ({spec['pillar']}, tier `{spec['tier']}`).\n"
            f"Goal: {spec['desc']}\n"
            "Rules:\n- Return valid JSON matching schema.py.\n- Never fabricate URLs, metrics, or claims outside the client Business Profile.\n- Never use em dashes or `--` separators.\n",
            encoding="utf-8",
        )
        (hdir / "schema.py").write_text(SCHEMA_TEMPLATES[spec["schema_kind"]], encoding="utf-8")
        ex_rows = _examples_for_helper(spec["name"])
        (hdir / "examples.jsonl").write_text(
            "\n".join(json.dumps(r, ensure_ascii=False) for r in ex_rows) + "\n",
            encoding="utf-8",
        )
    return len(HELPER_SPECS)


if __name__ == "__main__":
    count = build_all_helpers()
    print(f"Built {count} helpers under {HELPERS_ROOT}")
