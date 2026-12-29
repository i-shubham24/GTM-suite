"""Claude Siri Voice + Text Agentic Copilot Orchestrator with 10 real GTM tools."""

from __future__ import annotations

import json
import re
import time
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from core.approvals.service import approve_item, list_approvals
from core.browser import InternalBrowserCrawler
from core.config import get_settings, load_routing_config
from core.db.models import (
    ContentOutlier,
    ContentRenderJob,
    ContentScheduleItem,
    ContentTrend,
    InboxItemRecord,
    LLMRun,
    OutboundLead,
)
from core.knowledge_base import KnowledgeBase
from pillar1_listings.interfaces import JobListing
from pillar1_listings.scorer import ListingScorer
from pillar2_content.competitor_decoder import CompetitorDecoder, CompetitorVideoSample
from pillar2_content.interfaces import ContentDraftSpec, TrendTopic, VideoRenderConfig
from pillar2_content.researcher import ContentResearcher
from pillar2_content.script_studio import ScriptStudio
from pillar2_content.video_producer import VideoProducer
from pillar3_qa.live_finder import InAppLiveFinder, build_newbie_strategy_plan
from pillar3_qa.pipeline import Pillar3Pipeline
from pillar4_outbound.gem_monitor import GeMMonitor
from pillar4_outbound.interfaces import ProspectProfile
from pillar4_outbound.scraper_enricher import OutboundEnricher
from pillar4_outbound.sequence_studio import OutboundSequenceStudio


def _clean_text(text: str) -> str:
    """Enforce zero em-dash and zero double-dash formatting rules."""
    cleaned = text.replace("\u2014", ", ").replace("\u2013", " - ")
    cleaned = re.sub(r"\s*--\s*", ", ", cleaned)
    return re.sub(r"\s{2,}", " ", cleaned).strip()


class AgentStepExecution(BaseModel):
    tool: str
    status: Literal["ok", "skipped", "error"]
    summary: str


class SwarmEvent(BaseModel):
    id: str
    agent_name: str
    agent_role: str
    color_gradient: str
    chip_label: str
    action: Literal["pick", "drag", "edit", "drop"]
    from_zone: str
    to_zone: str
    domain: str = "command"
    subOption: str = "overview"
    duration_ms: int = Field(default=900, ge=300, le=3000)


class NavigationHint(BaseModel):
    domain: str
    subOption: str


class AgentCommandResult(BaseModel):
    reply: str
    mode: Literal["claude_live", "mock_agent"]
    steps_executed: list[AgentStepExecution] = Field(default_factory=list)
    swarm_events: list[SwarmEvent] = Field(default_factory=list)
    navigation_hint: NavigationHint | None = None


TOOL_SPECS: list[dict[str, Any]] = [
    {
        "name": "run_qa_scan",
        "description": "Scan Pillar 3 Q/A sources (Reddit, Discord, Substack, fixtures), triage buyer intent with Gemini, and queue Claude reply drafts.",
        "input_schema": {
            "type": "object",
            "properties": {
                "entity_id": {"type": "string", "default": "humble_solutions"},
                "fixtures_only": {"type": "boolean", "default": True},
                "max_drafts": {"type": "integer", "default": 5, "minimum": 1, "maximum": 15},
            },
        },
    },
    {
        "name": "capture_qa_url",
        "description": "Capture a public Reddit, Quora, LinkedIn, or Facebook Group thread URL or pasted thread into Pillar 3 triage and reply drafting.",
        "input_schema": {
            "type": "object",
            "properties": {
                "url": {"type": "string", "default": ""},
                "platform": {"type": "string", "default": "reddit"},
                "title": {"type": "string", "default": ""},
                "body": {"type": "string", "default": ""},
                "entity_id": {"type": "string", "default": "humble_solutions"},
            },
        },
    },
    {
        "name": "import_qa_questions_to_content",
        "description": "Promote high-intent Pillar 3 Q/A buyer questions into Pillar 2 ContentQuestion topics.",
        "input_schema": {
            "type": "object",
            "properties": {
                "entity_id": {"type": "string", "default": "humble_solutions"},
                "min_score": {"type": "integer", "default": 7, "minimum": 1, "maximum": 10},
                "limit": {"type": "integer", "default": 15, "minimum": 1, "maximum": 30},
            },
        },
    },
    {
        "name": "run_content_researcher",
        "description": "Run Pillar 2 Gemini ContentResearcher to discover ranked organic content trends for YouTube, TikTok, Instagram, LinkedIn, or X.",
        "input_schema": {
            "type": "object",
            "properties": {
                "entity_id": {"type": "string", "default": "humble_solutions"},
                "target_channel": {
                    "type": "string",
                    "enum": ["youtube", "tiktok", "instagram", "linkedin", "x"],
                    "default": "youtube",
                },
                "seed_signals": {"type": "array", "items": {"type": "string"}, "default": []},
                "limit": {"type": "integer", "default": 4, "minimum": 1, "maximum": 12},
            },
        },
    },
    {
        "name": "decode_competitor_outliers",
        "description": "Scan competitor creator channels for >= 2.5x viral outliers and decode hook and pacing structures.",
        "input_schema": {
            "type": "object",
            "properties": {
                "entity_id": {"type": "string", "default": "humble_solutions"},
                "handles": {
                    "type": "array",
                    "items": {"type": "string"},
                    "default": ["@agency_growth_lab", "@saas_builder"],
                },
            },
        },
    },
    {
        "name": "generate_content_script_and_hooks",
        "description": "Use Claude ScriptStudio + brand voice memory to generate 3+ hooks and full Camera or Non-Camera script queued for Approval Desk.",
        "input_schema": {
            "type": "object",
            "properties": {
                "entity_id": {"type": "string", "default": "humble_solutions"},
                "channel": {
                    "type": "string",
                    "enum": ["youtube", "tiktok", "instagram", "linkedin", "x"],
                    "default": "youtube",
                },
                "topic": {"type": "string", "default": ""},
                "format_override": {"type": "string", "default": ""},
                "style_notes": {"type": "string", "default": ""},
            },
        },
    },
    {
        "name": "build_video_render_plan",
        "description": "Build a TTS + Whisper SRT + FFmpeg or Avatar render manifest and persist a ContentRenderJob row.",
        "input_schema": {
            "type": "object",
            "properties": {
                "entity_id": {"type": "string", "default": "humble_solutions"},
                "channel": {
                    "type": "string",
                    "enum": ["youtube", "tiktok", "instagram", "linkedin", "x"],
                    "default": "youtube",
                },
                "title": {"type": "string", "default": ""},
                "mode": {"type": "string", "enum": ["local_ffmpeg", "api_avatar"], "default": "local_ffmpeg"},
                "captions_enabled": {"type": "boolean", "default": True},
            },
        },
    },
    {
        "name": "schedule_content_slot",
        "description": "Schedule an approved or drafted Pillar 2 content asset into ContentScheduleItem with a Postiz payload.",
        "input_schema": {
            "type": "object",
            "properties": {
                "entity_id": {"type": "string", "default": "humble_solutions"},
                "channel": {
                    "type": "string",
                    "enum": ["youtube", "tiktok", "instagram", "linkedin", "x"],
                    "default": "youtube",
                },
                "format_type": {"type": "string", "default": "short_video"},
                "title": {"type": "string", "default": ""},
                "scheduled_for": {"type": "string", "default": "2026-12-30T10:00"},
            },
        },
    },
    {
        "name": "enrich_outbound_and_gem",
        "description": "Score AssignXperts outbound prospects, build personalized cold email + call briefs, and evaluate GeM Portal government tenders.",
        "input_schema": {
            "type": "object",
            "properties": {
                "entity_id": {"type": "string", "default": "assignxperts"},
                "prospects": {"type": "array", "items": {"type": "object"}, "default": []},
                "tenders": {"type": "array", "items": {"type": "object"}, "default": []},
            },
        },
    },
    {
        "name": "approve_top_pending_items",
        "description": "Safely mark top pending Approval Desk items as copy_ready so operators can review or dispatch them.",
        "input_schema": {
            "type": "object",
            "properties": {
                "limit": {"type": "integer", "default": 3, "minimum": 1, "maximum": 10},
                "pillar": {"type": "string", "default": "all"},
            },
        },
    },
    {
        "name": "auto_find_live_buyers",
        "description": "Search live HackerNews, StackExchange, Web News & Reddit inside the app for active buyer questions, score intent 1-10, and queue replies.",
        "input_schema": {
            "type": "object",
            "properties": {
                "entity_id": {"type": "string", "default": "humble_solutions"},
                "query": {"type": "string", "default": "need web agency or automation help"},
                "scope": {"type": "string", "default": "all"},
            },
        },
    },
    {
        "name": "generate_daily_strategy_and_digest",
        "description": "Generate an actionable plain-English daily GTM plan, keyword suggestions, and content ideas for the active client.",
        "input_schema": {
            "type": "object",
            "properties": {
                "entity_id": {"type": "string", "default": "humble_solutions"},
            },
        },
    },
    {
        "name": "score_freelance_job",
        "description": "Score an Upwork, Fiverr, Freelancer, or Toptal job lead and draft a tailored bid with an AMC retainer upsell.",
        "input_schema": {
            "type": "object",
            "properties": {
                "entity_id": {"type": "string", "default": "humble_solutions"},
                "platform": {"type": "string", "default": "upwork"},
                "title": {"type": "string", "default": "Need Next.js & Shopify Maintenance Retainer"},
                "description": {"type": "string", "default": "Looking for an experienced technical team for site optimization, ongoing fixes, and growth tracking."},
            },
        },
    },
]


_AGENT_SWARM_PROFILES: dict[str, dict[str, str]] = {
    "run_qa_scan": {
        "agent_name": "Gemini Triage",
        "agent_role": "Q/A Intent Scanner",
        "color_gradient": "from-sky-500 via-cyan-400 to-indigo-500",
        "chip_label": "Signal Triaged",
        "action": "pick",
        "from_zone": "Live Radar",
        "to_zone": "Approval Desk",
        "domain": "qa_websites",
        "subOption": "radar",
    },
    "capture_qa_url": {
        "agent_name": "Gemini Triage",
        "agent_role": "Thread Capture",
        "color_gradient": "from-blue-500 via-sky-400 to-teal-400",
        "chip_label": "Thread Captured",
        "action": "drag",
        "from_zone": "Browser Capture",
        "to_zone": "Triage Queue",
        "domain": "qa_websites",
        "subOption": "capture",
    },
    "import_qa_questions_to_content": {
        "agent_name": "Gemini Triage",
        "agent_role": "Topic Promoter",
        "color_gradient": "from-cyan-500 via-sky-500 to-blue-600",
        "chip_label": "Buyer Pain Synced",
        "action": "drag",
        "from_zone": "Q/A Streams",
        "to_zone": "Topic Miner",
        "domain": "content",
        "subOption": "miner",
    },
    "run_content_researcher": {
        "agent_name": "Gemini Triage",
        "agent_role": "Trend Clusterer",
        "color_gradient": "from-indigo-500 via-violet-500 to-purple-500",
        "chip_label": "Trends Ranked",
        "action": "pick",
        "from_zone": "Topic Miner",
        "to_zone": "Script Studio",
        "domain": "content",
        "subOption": "miner",
    },
    "decode_competitor_outliers": {
        "agent_name": "Hook & Clip Editor",
        "agent_role": "Outlier Decoder",
        "color_gradient": "from-fuchsia-500 via-pink-500 to-rose-500",
        "chip_label": "2.5x Hook Decoded",
        "action": "edit",
        "from_zone": "Competitor Spy",
        "to_zone": "Hook Bank",
        "domain": "content",
        "subOption": "competitors",
    },
    "generate_content_script_and_hooks": {
        "agent_name": "Claude Voice",
        "agent_role": "Script & Hook Craft",
        "color_gradient": "from-amber-500 via-orange-500 to-rose-500",
        "chip_label": "Hook Cut + Script",
        "action": "edit",
        "from_zone": "Script Studio",
        "to_zone": "Camera Studio",
        "domain": "content",
        "subOption": "camera",
    },
    "build_video_render_plan": {
        "agent_name": "Whisper Captions",
        "agent_role": "TTS + SRT + FFmpeg",
        "color_gradient": "from-emerald-400 via-teal-500 to-cyan-500",
        "chip_label": "Whisper SRT Ready",
        "action": "edit",
        "from_zone": "Camera Studio",
        "to_zone": "Render Queue",
        "domain": "content",
        "subOption": "camera",
    },
    "schedule_content_slot": {
        "agent_name": "Postiz Scheduler",
        "agent_role": "Slot Dispatcher",
        "color_gradient": "from-violet-500 via-purple-500 to-fuchsia-500",
        "chip_label": "Slot Scheduled",
        "action": "drop",
        "from_zone": "Render Queue",
        "to_zone": "Content Calendar",
        "domain": "content",
        "subOption": "calendar",
    },
    "enrich_outbound_and_gem": {
        "agent_name": "AssignX Enricher",
        "agent_role": "ICP & GeM Scorer",
        "color_gradient": "from-rose-500 via-orange-500 to-amber-500",
        "chip_label": "ICP Enriched",
        "action": "drag",
        "from_zone": "Outbound Scraping",
        "to_zone": "Email Sequences",
        "domain": "outbound",
        "subOption": "scraping",
    },
    "approve_top_pending_items": {
        "agent_name": "Claude Voice",
        "agent_role": "HITL Signoff",
        "color_gradient": "from-teal-400 via-emerald-500 to-green-500",
        "chip_label": "Copy Ready Signed",
        "action": "drop",
        "from_zone": "Approval Queue",
        "to_zone": "Command Center",
        "domain": "command",
        "subOption": "overview",
    },
    "auto_find_live_buyers": {
        "agent_name": "Live Buyer Scout",
        "agent_role": "Multi-Source Search",
        "color_gradient": "from-cyan-500 via-blue-500 to-indigo-500",
        "chip_label": "Live Buyers Found",
        "action": "pick",
        "from_zone": "Live Web Feeds",
        "to_zone": "Auto-Find Buyers",
        "domain": "qa_websites",
        "subOption": "capture",
    },
    "generate_daily_strategy_and_digest": {
        "agent_name": "AI Strategist",
        "agent_role": "Daily GTM Planner",
        "color_gradient": "from-violet-500 via-fuchsia-500 to-pink-500",
        "chip_label": "Daily Plan Ready",
        "action": "edit",
        "from_zone": "Client KB",
        "to_zone": "Daily Plan",
        "domain": "qa_websites",
        "subOption": "radar",
    },
    "score_freelance_job": {
        "agent_name": "Bid Architect",
        "agent_role": "Platform Proposal",
        "color_gradient": "from-emerald-400 via-teal-500 to-sky-500",
        "chip_label": "Bid + AMC Drafted",
        "action": "drop",
        "from_zone": "Job Feed",
        "to_zone": "Platform Listing",
        "domain": "platform_listing",
        "subOption": "scorer",
    },
}


class ClaudeAgentOrchestrator:
    """Orchestrates real GTM pipelines via Anthropic Claude tool-use or deterministic smart agent."""

    def __init__(self, db: Session, force_mode: str | None = None) -> None:
        self.db = db
        self.settings = get_settings()
        self.routing = load_routing_config()
        self.kb = KnowledgeBase()
        self.force_mode = force_mode
        self._last_draft: ContentDraftSpec | None = None
        self._last_topic: str = ""

    def _resolve_mode(self) -> Literal["claude_live", "mock_agent"]:
        forced = (self.force_mode or "").strip().lower()
        if forced == "mock":
            return "mock_agent"
        if forced == "live" and self.settings.anthropic_api_key:
            return "claude_live"
        if self.settings.llm_mode.lower() == "mock":
            return "mock_agent"
        if self.settings.anthropic_api_key:
            return "claude_live"
        return "mock_agent"

    def _llm_mode_flag(self) -> str | None:
        return "mock" if self._resolve_mode() == "mock_agent" else None

    def _craft_model_name(self) -> str:
        craft_cfg = self.routing.get("tiers", {}).get("craft_nuance", {})
        return str(self.settings.claude_craft_model or craft_cfg.get("model") or "claude-sonnet-4-6")

    def _record_agent_llm_run(
        self,
        *,
        entity_id: str = "humble_solutions",
        model: str,
        input_tokens: int,
        output_tokens: int,
        latency_ms: int,
        status: str = "ok",
        error_message: str = "",
    ) -> None:
        craft_cfg = self.routing.get("tiers", {}).get("craft_nuance", {})
        in_rate = float(craft_cfg.get("input_cost_per_1m_usd", 3.0))
        out_rate = float(craft_cfg.get("output_cost_per_1m_usd", 15.0))
        cost_usd = round((input_tokens / 1_000_000) * in_rate + (output_tokens / 1_000_000) * out_rate, 6)
        self.db.add(
            LLMRun(
                pillar="command_copilot",
                entity_id=entity_id,
                task_tier="craft_nuance",
                task_name="agent_copilot_orchestration",
                provider="claude",
                model=model,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                estimated_cost_usd=cost_usd,
                latency_ms=latency_ms,
                status=status,
                error_message=error_message[:500],
            )
        )
        self.db.commit()

    def run_command(
        self,
        message: str,
        entity_id: str = "humble_solutions",
        current_domain: str = "command",
        current_sub_option: str = "overview",
        voice_input: bool = False,
    ) -> AgentCommandResult:
        """Execute a natural-language voice or text command across GTM pillars."""
        cleaned_message = _clean_text(message)
        mode = self._resolve_mode()

        if mode == "claude_live":
            try:
                return self._run_claude_tool_loop(
                    message=cleaned_message,
                    entity_id=entity_id,
                    current_domain=current_domain,
                    current_sub_option=current_sub_option,
                    voice_input=voice_input,
                )
            except Exception as exc:  # noqa: BLE001
                self._record_agent_llm_run(
                    entity_id=entity_id,
                    model=self._craft_model_name(),
                    input_tokens=0,
                    output_tokens=0,
                    latency_ms=0,
                    status="error",
                    error_message=str(exc),
                )
                fallback = self._run_deterministic_agent(
                    message=cleaned_message,
                    entity_id=entity_id,
                    current_domain=current_domain,
                    current_sub_option=current_sub_option,
                    voice_input=voice_input,
                )
                fallback.reply = _clean_text(
                    f"Live Claude fallback triggered ({str(exc).splitlines()[0][:90]}). {fallback.reply}"
                )
                return fallback

        return self._run_deterministic_agent(
            message=cleaned_message,
            entity_id=entity_id,
            current_domain=current_domain,
            current_sub_option=current_sub_option,
            voice_input=voice_input,
        )

    def run_autopilot_sprint(self, entity_id: str = "humble_solutions") -> AgentCommandResult:
        """Execute a full multi-pillar GTM sprint from Q/A scan to scheduled content & outbound."""
        mode = self._resolve_mode()
        steps: list[AgentStepExecution] = []
        plan: list[tuple[str, dict[str, Any]]] = [
            ("run_qa_scan", {"entity_id": entity_id, "fixtures_only": True, "max_drafts": 5}),
            ("import_qa_questions_to_content", {"entity_id": entity_id, "min_score": 7, "limit": 15}),
            ("run_content_researcher", {"entity_id": entity_id, "target_channel": "youtube", "limit": 4}),
            (
                "decode_competitor_outliers",
                {"entity_id": entity_id, "handles": ["@agency_growth_lab", "@saas_builder"]},
            ),
            ("generate_content_script_and_hooks", {"entity_id": entity_id, "channel": "youtube"}),
            (
                "build_video_render_plan",
                {"entity_id": entity_id, "channel": "youtube", "mode": "local_ffmpeg", "captions_enabled": True},
            ),
            (
                "schedule_content_slot",
                {"entity_id": entity_id, "channel": "youtube", "format_type": "short_video"},
            ),
            ("enrich_outbound_and_gem", {"entity_id": entity_id}),
        ]
        for tool_name, tool_input in plan:
            step, _payload = self._execute_tool(tool_name, tool_input)
            steps.append(step)

        ok_count = sum(1 for s in steps if s.status == "ok")
        pending_count = len(list_approvals(self.db, status="pending", entity_id=entity_id, limit=200))
        summary_lines = [s.summary for s in steps if s.status == "ok"]
        reply = _clean_text(
            f"Autopilot GTM sprint finished ({ok_count}/{len(steps)} tools completed). "
            f"Approval Desk now holds {pending_count} pending drafts ready for 1-click signoff. "
            + " ".join(summary_lines[:4])
        )
        swarm_events = self._build_swarm_events([s.tool for s in steps], target_count=6)
        return AgentCommandResult(
            reply=reply,
            mode=mode,
            steps_executed=steps,
            swarm_events=swarm_events,
            navigation_hint=NavigationHint(domain="content", subOption="calendar"),
        )

    def _run_claude_tool_loop(
        self,
        *,
        message: str,
        entity_id: str = "humble_solutions",
        current_domain: str,
        current_sub_option: str,
        voice_input: bool,
    ) -> AgentCommandResult:
        from anthropic import Anthropic

        client = Anthropic(api_key=self.settings.anthropic_api_key)
        model = self._craft_model_name()
        system_prompt = (
            "You are Claude Siri Copilot for the Humble Solutions and AssignXperts GTM Suite. "
            f"Active client project: {entity_id}. Always scope all tool calls to entity_id='{entity_id}' unless instructed otherwise. "
            "Use the provided GTM tools to execute real database and pipeline actions requested by the operator. "
            "Never invent counts; cite exact numbers returned by tool outputs. "
            "FORMATTING RULE: Never use em dashes or double-dash sequences anywhere in your response."
        )
        user_content = (
            f"ACTIVE_CLIENT_ENTITY_ID: {entity_id} | "
            f"CURRENT_VIEW: domain={current_domain}, subOption={current_sub_option}, "
            f"input_channel={'voice' if voice_input else 'text'}\n"
            f"OPERATOR_COMMAND: {message}"
        )
        messages: list[dict[str, Any]] = [{"role": "user", "content": user_content}]
        steps: list[AgentStepExecution] = []
        final_text_chunks: list[str] = []

        for _round in range(4):
            started = time.perf_counter()
            response = client.messages.create(
                model=model,
                max_tokens=1200,
                temperature=0.2,
                system=system_prompt,
                messages=messages,
                tools=TOOL_SPECS,
            )
            latency_ms = int((time.perf_counter() - started) * 1000)
            usage = getattr(response, "usage", None)
            in_tok = int(getattr(usage, "input_tokens", 0) or 0)
            out_tok = int(getattr(usage, "output_tokens", 0) or 0)
            self._record_agent_llm_run(
                entity_id=entity_id,
                model=model,
                input_tokens=in_tok,
                output_tokens=out_tok,
                latency_ms=latency_ms,
                status="ok",
            )

            assistant_blocks: list[dict[str, Any]] = []
            tool_results: list[dict[str, Any]] = []
            round_texts: list[str] = []

            for block in response.content:
                b_type = getattr(block, "type", "")
                if b_type == "text":
                    txt = getattr(block, "text", "")
                    if txt:
                        round_texts.append(txt)
                        assistant_blocks.append({"type": "text", "text": txt})
                elif b_type == "tool_use":
                    t_id = str(getattr(block, "id", ""))
                    t_name = str(getattr(block, "name", ""))
                    t_input = getattr(block, "input", {}) or {}
                    assistant_blocks.append(
                        {"type": "tool_use", "id": t_id, "name": t_name, "input": t_input}
                    )
                    step, result_payload = self._execute_tool(t_name, t_input)
                    steps.append(step)
                    tool_results.append(
                        {
                            "type": "tool_result",
                            "tool_use_id": t_id,
                            "content": json.dumps(result_payload),
                        }
                    )

            final_text_chunks = round_texts
            if not tool_results:
                break

            messages.append({"role": "assistant", "content": assistant_blocks})
            messages.append({"role": "user", "content": tool_results})

        if not steps:
            return self._run_deterministic_agent(
                message=message,
                entity_id=entity_id,
                current_domain=current_domain,
                current_sub_option=current_sub_option,
                voice_input=voice_input,
                mode_override="claude_live",
            )

        reply = _clean_text("\n".join(final_text_chunks)) or _clean_text(
            "Executed: " + " | ".join(s.summary for s in steps)
        )
        nav_hint = self._infer_navigation_hint([s.tool for s in steps], message, current_domain, current_sub_option)
        swarm_events = self._build_swarm_events([s.tool for s in steps], target_count=5)
        return AgentCommandResult(
            reply=reply,
            mode="claude_live",
            steps_executed=steps,
            swarm_events=swarm_events,
            navigation_hint=nav_hint,
        )

    def _run_deterministic_agent(
        self,
        *,
        message: str,
        entity_id: str = "humble_solutions",
        current_domain: str,
        current_sub_option: str,
        voice_input: bool,
        mode_override: Literal["claude_live", "mock_agent"] = "mock_agent",
    ) -> AgentCommandResult:
        lower = message.lower()

        if any(kw in lower for kw in ("autopilot", "full sprint", "run everything", "all pillars")):
            res = self.run_autopilot_sprint(entity_id=entity_id)
            res.mode = mode_override
            return res

        steps: list[AgentStepExecution] = []
        channel = self._detect_channel(lower)
        urls = re.findall(r"https?://[^\s,;]+", message)

        wants_live_find = any(
            kw in lower
            for kw in ("live buyers", "auto find", "auto-find", "autofind", "find buyers", "search buyers", "hackernews", "stackexchange")
        )
        wants_strategy = any(
            kw in lower
            for kw in ("daily plan", "strategy", "what should i do", "suggest keyword", "recommend", "planner")
        )
        wants_platform = any(
            kw in lower
            for kw in ("upwork", "fiverr", "freelancer", "toptal", "platform listing", "bid ", "proposal")
        )
        wants_qa = any(
            kw in lower
            for kw in ("reddit", "discord", "substack", "quora", "q/a", "qa ", "scan", "capture", "thread", "replies", "reply")
        )
        wants_competitor = any(kw in lower for kw in ("competitor", "outlier", "spy", "viral"))
        wants_content = any(
            kw in lower
            for kw in (
                "youtube",
                "tiktok",
                "insta",
                "instagram",
                "linkedin",
                "twitter",
                " x ",
                "video",
                "script",
                "hook",
                "whisper",
                "ffmpeg",
                "render",
                "camera",
                "content",
                "topic",
                "trend",
                "schedule",
                "calendar",
                "postiz",
            )
        )
        wants_outbound = any(
            kw in lower
            for kw in ("assignx", "outbound", "gem", "tender", "govt", "government", "cold email", "cold call", "enrich", "prospect", "lead")
        )
        wants_approve = any(kw in lower for kw in ("approve", "accept", "sign off", "signoff", "copy_ready"))

        if urls:
            step, _ = self._execute_tool(
                "capture_qa_url",
                {
                    "url": urls[0],
                    "platform": "reddit" if "reddit" in lower else "quora" if "quora" in lower else "linkedin",
                    "entity_id": entity_id,
                },
            )
            steps.append(step)
        elif wants_live_find:
            step, _ = self._execute_tool(
                "auto_find_live_buyers",
                {"entity_id": entity_id, "query": message[:90], "scope": "all"},
            )
            steps.append(step)
        elif wants_qa:
            step, _ = self._execute_tool(
                "run_qa_scan",
                {"entity_id": entity_id, "fixtures_only": True, "max_drafts": 5},
            )
            steps.append(step)

        if wants_strategy:
            step, _ = self._execute_tool(
                "generate_daily_strategy_and_digest",
                {"entity_id": entity_id},
            )
            steps.append(step)

        if wants_platform:
            step, _ = self._execute_tool(
                "score_freelance_job",
                {
                    "entity_id": entity_id,
                    "platform": "fiverr" if "fiverr" in lower else "toptal" if "toptal" in lower else "upwork",
                },
            )
            steps.append(step)

        if wants_competitor:
            step, _ = self._execute_tool(
                "decode_competitor_outliers",
                {"entity_id": entity_id, "handles": ["@agency_growth_lab"]},
            )
            steps.append(step)

        if wants_content:
            step_imp, _ = self._execute_tool(
                "import_qa_questions_to_content",
                {"entity_id": entity_id, "min_score": 7, "limit": 15},
            )
            steps.append(step_imp)

            step_res, _ = self._execute_tool(
                "run_content_researcher",
                {"entity_id": entity_id, "target_channel": channel, "limit": 4},
            )
            steps.append(step_res)

            fmt = "text_post" if channel in ("linkedin", "x") else "short_video"
            step_script, _ = self._execute_tool(
                "generate_content_script_and_hooks",
                {
                    "entity_id": entity_id,
                    "channel": channel,
                    "format_override": fmt,
                    "style_notes": f"Operator focus: {message[:160]}",
                },
            )
            steps.append(step_script)

            if channel in ("youtube", "tiktok", "instagram") or any(
                kw in lower for kw in ("video", "whisper", "ffmpeg", "render", "camera", "srt")
            ):
                step_vid, _ = self._execute_tool(
                    "build_video_render_plan",
                    {
                        "entity_id": entity_id,
                        "channel": channel,
                        "mode": "local_ffmpeg",
                        "captions_enabled": True,
                    },
                )
                steps.append(step_vid)

            if any(kw in lower for kw in ("schedule", "calendar", "postiz", "slot", "queue")) or channel in (
                "youtube",
                "tiktok",
                "instagram",
            ):
                step_sched, _ = self._execute_tool(
                    "schedule_content_slot",
                    {"entity_id": entity_id, "channel": channel, "format_type": fmt},
                )
                steps.append(step_sched)

        if wants_outbound:
            step_out, _ = self._execute_tool(
                "enrich_outbound_and_gem",
                {"entity_id": entity_id},
            )
            steps.append(step_out)

        if wants_approve:
            step_app, _ = self._execute_tool(
                "approve_top_pending_items",
                {"entity_id": entity_id, "limit": 3, "pillar": "all"},
            )
            steps.append(step_app)

        if not steps:
            if current_domain == "content":
                s1, _ = self._execute_tool(
                    "run_content_researcher",
                    {"entity_id": entity_id, "target_channel": channel, "limit": 4},
                )
                s2, _ = self._execute_tool(
                    "generate_content_script_and_hooks",
                    {"entity_id": entity_id, "channel": channel},
                )
                steps.extend([s1, s2])
            elif current_domain in ("outbound", "gem_portal"):
                s1, _ = self._execute_tool("enrich_outbound_and_gem", {"entity_id": entity_id})
                steps.append(s1)
            else:
                s1, _ = self._execute_tool(
                    "run_qa_scan",
                    {"entity_id": entity_id, "fixtures_only": True, "max_drafts": 4},
                )
                s2, _ = self._execute_tool(
                    "run_content_researcher",
                    {"entity_id": entity_id, "target_channel": channel, "limit": 3},
                )
                steps.extend([s1, s2])

        pending_total = len(list_approvals(self.db, status="pending", entity_id=entity_id, limit=200))
        prefix = "Voice command executed. " if voice_input else ""
        summaries = " ".join(s.summary for s in steps if s.status == "ok")
        reply = _clean_text(
            f"{prefix}{summaries} Approval Desk currently has {pending_total} pending items."
        )
        tool_names = [s.tool for s in steps]
        return AgentCommandResult(
            reply=reply,
            mode=mode_override,
            steps_executed=steps,
            swarm_events=self._build_swarm_events(tool_names, target_count=5),
            navigation_hint=self._infer_navigation_hint(tool_names, message, current_domain, current_sub_option),
        )

    def _detect_channel(self, lower: str) -> Literal["youtube", "tiktok", "instagram", "linkedin", "x"]:
        if "tiktok" in lower:
            return "tiktok"
        if "insta" in lower:
            return "instagram"
        if "linkedin" in lower:
            return "linkedin"
        if "twitter" in lower or re.search(r"\bx\b", lower):
            return "x"
        return "youtube"

    def _infer_navigation_hint(
        self,
        tools: list[str],
        message: str,
        current_domain: str,
        current_sub_option: str,
    ) -> NavigationHint:
        lower = message.lower()
        if "schedule_content_slot" in tools or "calendar" in lower or "postiz" in lower:
            return NavigationHint(domain="content", subOption="calendar")
        if "build_video_render_plan" in tools:
            return NavigationHint(domain="content", subOption="camera")
        if "generate_content_script_and_hooks" in tools:
            ch = self._detect_channel(lower)
            sub = "non_camera" if ch in ("linkedin", "x") else "camera"
            return NavigationHint(domain="content", subOption=sub)
        if "decode_competitor_outliers" in tools:
            return NavigationHint(domain="content", subOption="competitors")
        if "run_content_researcher" in tools or "import_qa_questions_to_content" in tools:
            return NavigationHint(domain="content", subOption="miner")
        if "enrich_outbound_and_gem" in tools:
            if "gem" in lower or "tender" in lower or "govt" in lower:
                return NavigationHint(domain="gem_portal", subOption="tenders")
            return NavigationHint(domain="outbound", subOption="scraping")
        if "auto_find_live_buyers" in tools:
            return NavigationHint(domain="qa_websites", subOption="capture")
        if "generate_daily_strategy_and_digest" in tools:
            return NavigationHint(domain="qa_websites", subOption="radar")
        if "score_freelance_job" in tools:
            return NavigationHint(domain="platform_listing", subOption="scorer")
        if "capture_qa_url" in tools:
            return NavigationHint(domain="qa_websites", subOption="capture")
        if "run_qa_scan" in tools:
            return NavigationHint(domain="qa_websites", subOption="radar")
        if "approve_top_pending_items" in tools:
            return NavigationHint(domain="command", subOption="overview")
        return NavigationHint(domain=current_domain or "command", subOption=current_sub_option or "overview")

    def _build_swarm_events(self, tools_executed: list[str], target_count: int = 5) -> list[SwarmEvent]:
        events: list[SwarmEvent] = []
        ordered_tools = list(tools_executed)

        # Build authentic domain-matched workflow expansions instead of unrelated padding
        expanded_specs: list[dict[str, str]] = []
        for tool_name in ordered_tools:
            if tool_name == "enrich_outbound_and_gem" and len(ordered_tools) <= 2:
                expanded_specs.extend(
                    [
                        {
                            "key": "enrich_icp",
                            "agent_name": "AssignX Enricher",
                            "agent_role": "ICP Audit",
                            "color_gradient": "from-sky-500 via-cyan-400 to-indigo-500",
                            "chip_label": "ICP 9/10 Scored",
                            "action": "pick",
                            "from_zone": "CSV Importer",
                            "to_zone": "Enriched Leads",
                            "domain": "outbound",
                            "subOption": "scraping",
                        },
                        {
                            "key": "outbound_email",
                            "agent_name": "Claude Writer",
                            "agent_role": "Cold Email",
                            "color_gradient": "from-amber-500 via-orange-500 to-rose-500",
                            "chip_label": "4-Step Sequence",
                            "action": "edit",
                            "from_zone": "AssignX Lead",
                            "to_zone": "Email Studio",
                            "domain": "outbound",
                            "subOption": "email",
                        },
                        {
                            "key": "cold_call_brief",
                            "agent_name": "Claude Voice",
                            "agent_role": "Call Cockpit",
                            "color_gradient": "from-emerald-400 via-teal-500 to-cyan-500",
                            "chip_label": "60s Call Brief",
                            "action": "edit",
                            "from_zone": "Email Studio",
                            "to_zone": "Cold Calls",
                            "domain": "outbound",
                            "subOption": "calls",
                        },
                        {
                            "key": "gem_eval",
                            "agent_name": "GeM Bid Scout",
                            "agent_role": "Tender Scorer",
                            "color_gradient": "from-violet-500 via-purple-500 to-fuchsia-500",
                            "chip_label": "GeM Bid Checklist",
                            "action": "drop",
                            "from_zone": "Tender Feed",
                            "to_zone": "GeM Portal",
                            "domain": "gem_portal",
                            "subOption": "tenders",
                        },
                    ]
                )
            elif tool_name == "run_qa_scan" and len(ordered_tools) == 1:
                expanded_specs.extend(
                    [
                        {**dict(_AGENT_SWARM_PROFILES["run_qa_scan"]), "key": "qa_radar"},
                        {
                            "key": "qa_triage",
                            "agent_name": "Gemini Triage",
                            "agent_role": "ICP Filter",
                            "color_gradient": "from-indigo-500 via-violet-500 to-purple-500",
                            "chip_label": ">= 7/10 Qualified",
                            "action": "drag",
                            "from_zone": "Live Streams",
                            "to_zone": "Triage Queue",
                            "domain": "qa_websites",
                            "subOption": "triage",
                        },
                        {
                            "key": "qa_scripting",
                            "agent_name": "Claude Voice",
                            "agent_role": "90/10 Reply",
                            "color_gradient": "from-amber-500 via-orange-500 to-rose-500",
                            "chip_label": "Peer Reply Draft",
                            "action": "edit",
                            "from_zone": "Triage Queue",
                            "to_zone": "Scripting Studio",
                            "domain": "qa_websites",
                            "subOption": "scripting",
                        },
                        {**dict(_AGENT_SWARM_PROFILES["approve_top_pending_items"]), "key": "qa_dispatch"},
                    ]
                )
            else:
                prof = dict(_AGENT_SWARM_PROFILES.get(tool_name, _AGENT_SWARM_PROFILES["generate_content_script_and_hooks"]))
                prof["key"] = tool_name
                expanded_specs.append(prof)

        for idx, prof in enumerate(expanded_specs[:8], start=1):
            events.append(
                SwarmEvent(
                    id=f"swarm-{idx}-{prof['key']}",
                    agent_name=prof["agent_name"],
                    agent_role=prof["agent_role"],
                    color_gradient=prof["color_gradient"],
                    chip_label=prof["chip_label"],
                    action=prof["action"],  # type: ignore[arg-type]
                    from_zone=prof["from_zone"],
                    to_zone=prof["to_zone"],
                    domain=prof.get("domain", "command"),
                    subOption=prof.get("subOption", "overview"),
                    duration_ms=950,
                )
            )
        return events

    def _execute_tool(self, tool_name: str, tool_input: dict[str, Any]) -> tuple[AgentStepExecution, dict[str, Any]]:
        llm_mode = self._llm_mode_flag()
        try:
            if tool_name == "run_qa_scan":
                entity_id = str(tool_input.get("entity_id") or "humble_solutions")
                fixtures_only = bool(tool_input.get("fixtures_only", llm_mode == "mock"))
                max_drafts = int(tool_input.get("max_drafts") or 5)
                run = Pillar3Pipeline(force_llm_mode=llm_mode).run_scan(
                    self.db,
                    entity_id=entity_id,
                    include_fixtures=True,
                    fixtures_only=fixtures_only,
                    max_drafts=max_drafts,
                    trigger="agent_copilot",
                )
                summary = _clean_text(
                    f"Q/A scan processed {run.ingested_count} threads, qualified {run.qualified_count}, queued {run.drafted_count} drafts."
                )
                return (
                    AgentStepExecution(tool=tool_name, status="ok", summary=summary),
                    {
                        "ingested": run.ingested_count,
                        "triaged": run.triaged_count,
                        "qualified": run.qualified_count,
                        "drafted": run.drafted_count,
                    },
                )

            if tool_name == "capture_qa_url":
                entity_id = str(tool_input.get("entity_id") or "humble_solutions")
                url = str(tool_input.get("url") or "").strip()
                platform = str(tool_input.get("platform") or "reddit").lower()
                title = str(tool_input.get("title") or "").strip()
                body = str(tool_input.get("body") or "").strip()
                if url and (not title or not body):
                    try:
                        crawled = InternalBrowserCrawler().fetch_public_page(url, prefer_chromium=False)
                        title = title or crawled.title or f"Captured thread from {url}"
                        body = body or crawled.text[:1500] or f"High-intent question found at {url}"
                        if crawled.platform_hint and crawled.platform_hint != "web":
                            platform = crawled.platform_hint
                    except Exception:  # noqa: BLE001
                        title = title or f"Captured founder question ({platform})"
                        body = body or f"Need reliable agency partner for web rebuild, SEO automation, and CRM booking ({url})."
                if not title:
                    title = "Looking for a web engineering partner for Next.js + CRM automation"
                if not body:
                    body = "Our SaaS conversion dropped and we need an experienced technical team for a clean rebuild."
                result = Pillar3Pipeline(force_llm_mode=llm_mode).capture_manual_thread(
                    self.db,
                    entity_id=entity_id,
                    platform=platform,
                    title=title,
                    body=body,
                    url=url,
                )
                summary = _clean_text(
                    f"Captured {platform} thread (qualified={result['qualified']}, drafted={result['drafted']})."
                )
                return (
                    AgentStepExecution(tool=tool_name, status="ok", summary=summary),
                    {"qualified": result["qualified"], "drafted": result["drafted"], "duplicate": result["duplicate"]},
                )

            if tool_name == "import_qa_questions_to_content":
                entity_id = str(tool_input.get("entity_id") or "humble_solutions")
                min_score = int(tool_input.get("min_score") or 7)
                limit = int(tool_input.get("limit") or 15)
                imported = ContentResearcher(self.db, force_llm_mode=llm_mode).import_pillar3_questions(
                    entity_id=entity_id,
                    min_score=min_score,
                    limit=limit,
                )
                summary = _clean_text(f"Imported {imported} high-intent Q/A buyer questions into Content Topic Miner.")
                return AgentStepExecution(tool=tool_name, status="ok", summary=summary), {"imported": imported}

            if tool_name == "run_content_researcher":
                entity_id = str(tool_input.get("entity_id") or "humble_solutions")
                target_channel = str(tool_input.get("target_channel") or "youtube")
                seed_signals = list(tool_input.get("seed_signals") or [])
                limit = int(tool_input.get("limit") or 4)
                topics = ContentResearcher(self.db, force_llm_mode=llm_mode).discover_trends(
                    entity_id=entity_id,
                    limit=limit,
                    target_channel=target_channel,
                    seed_signals=seed_signals,
                )
                if topics:
                    self._last_topic = topics[0].topic
                summary = _clean_text(
                    f"Discovered {len(topics)} ranked content trends for {target_channel}."
                )
                return (
                    AgentStepExecution(tool=tool_name, status="ok", summary=summary),
                    {"discovered": len(topics), "top_topic": topics[0].topic if topics else ""},
                )

            if tool_name == "decode_competitor_outliers":
                entity_id = str(tool_input.get("entity_id") or "humble_solutions")
                handles = list(tool_input.get("handles") or [])
                raw_samples = list(tool_input.get("samples") or [])
                if raw_samples:
                    samples = [CompetitorVideoSample(**s) for s in raw_samples]
                    outliers = CompetitorDecoder(self.db, force_llm_mode=llm_mode).scan_outliers(
                        handles=handles,
                        samples=samples,
                        entity_id=entity_id,
                    )
                    summary = _clean_text(f"Decoded {len(outliers)} competitor outliers from supplied video samples.")
                    return AgentStepExecution(tool=tool_name, status="ok", summary=summary), {"outliers": len(outliers)}

                existing_outliers = list(
                    self.db.scalars(
                        select(ContentOutlier)
                        .where(ContentOutlier.entity_id == entity_id)
                        .order_by(ContentOutlier.created_at.desc())
                        .limit(5)
                    ).all()
                )
                if existing_outliers:
                    summary = _clean_text(
                        f"Found {len(existing_outliers)} previously pulled competitor outlier(s) in database."
                    )
                    return AgentStepExecution(tool=tool_name, status="ok", summary=summary), {"outliers": len(existing_outliers)}

                summary = _clean_text(
                    "Skipped competitor decode: no real video samples pulled yet. Pull YouTube RSS in Competitor Watcher first."
                )
                return AgentStepExecution(tool=tool_name, status="skipped", summary=summary), {"outliers": 0}

            if tool_name == "generate_content_script_and_hooks":
                entity_id = str(tool_input.get("entity_id") or "humble_solutions")
                channel = str(tool_input.get("channel") or "youtube")
                if channel not in ("youtube", "tiktok", "instagram", "linkedin", "x"):
                    channel = "youtube"
                topic_text = str(tool_input.get("topic") or "").strip()
                if not topic_text:
                    latest_trend = self.db.scalar(
                        select(ContentTrend)
                        .where(ContentTrend.entity_id == entity_id)
                        .order_by(ContentTrend.id.desc())
                        .limit(1)
                    )
                    topic_text = latest_trend.topic if latest_trend else (
                        self._last_topic or "How B2B Agencies Automate High-Intent Lead Capture in 7 Days"
                    )
                fmt_override = str(tool_input.get("format_override") or "").strip() or None
                style_notes = str(tool_input.get("style_notes") or "").strip()
                trend_topic = TrendTopic(
                    channel=channel,  # type: ignore[arg-type]
                    topic=topic_text,
                    keyword_cluster=["automation", "conversion", "gtm"],
                    demand_score=9,
                )
                spec = ScriptStudio(self.db, force_llm_mode=llm_mode).generate_script(
                    entity_id=entity_id,
                    topic=trend_topic,
                    queue_for_approval=True,
                    format_override=fmt_override,
                    style_notes=style_notes,
                )
                self._last_draft = spec
                self._last_topic = topic_text
                summary = _clean_text(
                    f"Generated {channel} {spec.format_type} script with {len(spec.hooks)} hooks and queued for approval."
                )
                return (
                    AgentStepExecution(tool=tool_name, status="ok", summary=summary),
                    {"channel": channel, "format_type": spec.format_type, "hooks_count": len(spec.hooks), "topic": topic_text},
                )

            if tool_name == "build_video_render_plan":
                entity_id = str(tool_input.get("entity_id") or "humble_solutions")
                channel = str(tool_input.get("channel") or "youtube")
                if channel not in ("youtube", "tiktok", "instagram", "linkedin", "x"):
                    channel = "youtube"
                mode = str(tool_input.get("mode") or "local_ffmpeg")
                if mode not in ("local_ffmpeg", "api_avatar"):
                    mode = "local_ffmpeg"
                captions_enabled = bool(tool_input.get("captions_enabled", True))
                title = str(tool_input.get("title") or self._last_topic or f"{channel.title()} AI Video Cut").strip()

                draft = self._last_draft
                if draft is None:
                    latest_p2 = self.db.scalar(
                        select(InboxItemRecord)
                        .where(InboxItemRecord.pillar == "content", InboxItemRecord.client_id == entity_id)
                        .order_by(InboxItemRecord.id.desc())
                        .limit(1)
                    )
                    script_body = (
                        latest_p2.draft_text
                        if latest_p2 is not None
                        else "Most agencies lose high-intent leads because replies take 18 hours. Here is the 3-step AI routing loop."
                    )
                    draft = ContentDraftSpec(
                        entity_id=entity_id,
                        channel=channel,  # type: ignore[arg-type]
                        format_type="short_video",
                        hooks=[title],
                        script_body=script_body,
                    )

                cfg = VideoRenderConfig(mode=mode, captions_enabled=captions_enabled)  # type: ignore[arg-type]
                producer = VideoProducer()
                manifest_path = producer.render(draft, cfg)
                plan = producer.build_render_plan(draft, cfg, f"{draft.channel}_output.mp4")

                job = ContentRenderJob(
                    entity_id=entity_id,
                    channel=draft.channel,
                    title=title[:250],
                    render_mode=cfg.mode,
                    manifest_path=manifest_path,
                    plan_json=plan,
                    status="ready_manifest",
                )
                self.db.add(job)
                self.db.commit()
                self.db.refresh(job)
                summary = _clean_text(
                    f"Built {cfg.mode} render job #{job.id} with Whisper captions={'on' if captions_enabled else 'off'}."
                )
                return (
                    AgentStepExecution(tool=tool_name, status="ok", summary=summary),
                    {"job_id": job.id, "manifest_path": manifest_path, "render_mode": cfg.mode},
                )

            if tool_name == "schedule_content_slot":
                entity_id = str(tool_input.get("entity_id") or "humble_solutions")
                channel = str(tool_input.get("channel") or "youtube")
                format_type = str(tool_input.get("format_type") or ("text_post" if channel in ("linkedin", "x") else "short_video"))
                scheduled_for = str(tool_input.get("scheduled_for") or "2026-12-30T10:00")

                latest_p2 = self.db.scalar(
                    select(InboxItemRecord)
                    .where(InboxItemRecord.pillar == "content", InboxItemRecord.client_id == entity_id)
                    .order_by(InboxItemRecord.id.desc())
                    .limit(1)
                )
                title = str(
                    tool_input.get("title")
                    or self._last_topic
                    or (latest_p2.title if latest_p2 is not None else f"{channel.title()} GTM Launch Slot")
                )
                script_body = (
                    self._last_draft.script_body
                    if self._last_draft is not None
                    else (latest_p2.draft_text if latest_p2 is not None else title)
                )
                hook = (
                    self._last_draft.hooks[0]
                    if (self._last_draft is not None and self._last_draft.hooks)
                    else title
                )
                postiz_payload = {
                    "channel": channel,
                    "format_type": format_type,
                    "content": script_body,
                    "hook": hook,
                    "schedule_at": scheduled_for,
                }
                row = ContentScheduleItem(
                    entity_id=entity_id,
                    approval_id=latest_p2.id if latest_p2 is not None else None,
                    channel=channel,
                    format_type=format_type,
                    title=title[:250],
                    scheduled_for=scheduled_for,
                    status="scheduled",
                    postiz_payload_json=postiz_payload,
                )
                self.db.add(row)
                self.db.commit()
                self.db.refresh(row)
                summary = _clean_text(
                    f"Scheduled {channel} slot #{row.id} for {scheduled_for} in Content Calendar."
                )
                return (
                    AgentStepExecution(tool=tool_name, status="ok", summary=summary),
                    {"schedule_id": row.id, "channel": channel, "scheduled_for": scheduled_for},
                )

            if tool_name == "enrich_outbound_and_gem":
                entity_id = str(tool_input.get("entity_id") or "assignxperts")
                raw_prospects = list(tool_input.get("prospects") or [])
                raw_tenders = list(tool_input.get("tenders") or [])

                if not raw_prospects and not raw_tenders:
                    existing_leads = list(
                        self.db.scalars(
                            select(OutboundLead)
                            .where(OutboundLead.entity_id == entity_id, OutboundLead.status == "qualified")
                            .order_by(OutboundLead.created_at.desc())
                            .limit(3)
                        ).all()
                    )
                    if not existing_leads:
                        summary = _clean_text(
                            f"Skipped outbound draft for {entity_id}: no real prospects or tenders supplied yet. Import CSV or crawl a domain first."
                        )
                        return (
                            AgentStepExecution(tool=tool_name, status="skipped", summary=summary),
                            {"qualified_prospects": 0, "sequences": 0, "gem_alerts": 0},
                        )

                    studio = OutboundSequenceStudio(self.db, force_llm_mode=llm_mode)
                    seq_count = 0
                    for lead in existing_leads[:2]:
                        prof = ProspectProfile(
                            entity_id=entity_id,
                            track=lead.track if lead.track in ("cold_email", "cold_call", "offline_agency") else "cold_email",
                            company_name=lead.company_name,
                            contact_name=lead.contact_name or "Team",
                            contact_email=lead.contact_email,
                            region=lead.region or "US",
                            icp_score=lead.icp_score or 8,
                            trigger_signals=[lead.audit_summary[:120]] if lead.audit_summary else [],
                        )
                        studio.build_sequence_and_brief(prof, queue_for_approval=True)
                        seq_count += 1
                    summary = _clean_text(
                        f"Drafted {seq_count} outbound sequence(s) for existing real {entity_id} lead(s)."
                    )
                    return (
                        AgentStepExecution(tool=tool_name, status="ok", summary=summary),
                        {"qualified_prospects": len(existing_leads), "sequences": seq_count, "gem_alerts": 0},
                    )

                qualified = (
                    OutboundEnricher(self.db, force_llm_mode=llm_mode).enrich_and_score(
                        raw_prospects,
                        entity_id=entity_id,
                        fetch_live_sites=False,
                    )
                    if raw_prospects
                    else []
                )
                seq_count = 0
                studio = OutboundSequenceStudio(self.db, force_llm_mode=llm_mode)
                for prof in qualified[:2]:
                    studio.build_sequence_and_brief(prof, queue_for_approval=True)
                    seq_count += 1

                alerts = (
                    GeMMonitor(self.db, force_llm_mode=llm_mode).evaluate_tenders(
                        raw_tenders,
                        entity_id=entity_id,
                    )
                    if raw_tenders
                    else []
                )
                summary = _clean_text(
                    f"Enriched {len(qualified)} supplied prospects for {entity_id}, drafted {seq_count} sequences, and scored {len(alerts)} supplied tenders."
                )
                return (
                    AgentStepExecution(tool=tool_name, status="ok", summary=summary),
                    {"qualified_prospects": len(qualified), "sequences": seq_count, "gem_alerts": len(alerts)},
                )

            if tool_name == "approve_top_pending_items":
                entity_id = str(tool_input.get("entity_id") or "") or None
                limit = max(1, min(10, int(tool_input.get("limit") or 3)))
                pillar = str(tool_input.get("pillar") or "all")
                pending = list_approvals(self.db, status="pending", entity_id=entity_id, pillar=pillar, limit=limit)
                approved_ids: list[int] = []
                for item in pending:
                    approve_item(
                        self.db,
                        item.id,
                        reviewer_notes="Approved via Claude Siri Copilot (safe copy_ready mode).",
                        publish_now=False,
                        reviewed_by="claude_copilot",
                    )
                    approved_ids.append(item.id)
                summary = _clean_text(
                    f"Marked {len(approved_ids)} top-intent pending items as copy_ready."
                )
                return (
                    AgentStepExecution(tool=tool_name, status="ok", summary=summary),
                    {"approved_count": len(approved_ids), "approved_ids": approved_ids},
                )

            if tool_name == "auto_find_live_buyers":
                entity_id = str(tool_input.get("entity_id") or "humble_solutions")
                query = str(tool_input.get("query") or "web development shopify speed seo agency").strip()
                scope = str(tool_input.get("scope") or "all")
                res = InAppLiveFinder().search_and_triage(
                    self.db,
                    query=query,
                    entity_id=entity_id,
                    scope=scope,
                    auto_draft=True,
                    limit_per_source=3,
                )
                summary = _clean_text(
                    f"Searched {res['searched_count']} live signals, qualified {res['qualified_count']} buyers, drafted {res['drafted_count']} replies."
                )
                return AgentStepExecution(tool=tool_name, status="ok", summary=summary), res

            if tool_name == "generate_daily_strategy_and_digest":
                entity_id = str(tool_input.get("entity_id") or "humble_solutions")
                plan = build_newbie_strategy_plan(self.db, entity_id=entity_id)
                kws = ", ".join(plan.recommended_keywords[:3])
                ideas = "; ".join(plan.content_ideas_from_qa[:2])
                summary = _clean_text(
                    f"{plan.headline}. Try keywords: {kws}. Content ideas: {ideas}."
                )
                return AgentStepExecution(tool=tool_name, status="ok", summary=summary), plan.model_dump()

            if tool_name == "score_freelance_job":
                entity_id = str(tool_input.get("entity_id") or "humble_solutions")
                platform = str(tool_input.get("platform") or "upwork").lower()
                title = str(tool_input.get("title") or "Need Next.js & Shopify Maintenance Retainer")
                description = str(
                    tool_input.get("description")
                    or "Looking for an agency engineering pod for ongoing website speed optimization and monthly maintenance."
                )
                draft = ListingScorer(self.db, force_llm_mode=llm_mode).score_and_draft(
                    JobListing(
                        platform=platform,  # type: ignore[arg-type]
                        external_id=f"copilot_{int(time.time())}",
                        title=title,
                        description=description,
                        budget_label="$2,500+/mo",
                        client_region="US/UK",
                    ),
                    entity_id=entity_id,
                )
                summary = _clean_text(
                    f"Scored {platform.title()} job {draft.fit_score}/10 ({draft.matched_service}) and drafted bid + AMC upsell."
                )
                return AgentStepExecution(tool=tool_name, status="ok", summary=summary), draft.model_dump()

            return (
                AgentStepExecution(tool=tool_name, status="skipped", summary=f"Unknown tool {tool_name} skipped."),
                {"error": f"Unknown tool: {tool_name}"},
            )
        except Exception as exc:  # noqa: BLE001
            self.db.rollback()
            err = _clean_text(str(exc).splitlines()[0][:180])
            return (
                AgentStepExecution(tool=tool_name, status="error", summary=f"{tool_name} failed: {err}"),
                {"error": err},
            )
