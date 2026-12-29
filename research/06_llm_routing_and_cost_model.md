# 06 — Collaborative LLM Routing & Unit Economics (Gemini + Claude)

> **Core Principle**: Use **Gemini Flash** for high-volume filtering, extraction, and classification, and **Claude Sonnet** strictly for high-nuance, revenue-facing writing.

---

## 1. Model Assignment & Configuration (`config/routing.yaml`)

| Task Tier | Default Model ID | SDK | Responsible For |
|---|---|---|---|
| `triage_fast` | `gemini-3.5-flash` (fallbacks: `gemini-3.5-flash-lite`, `gemini-2.5-flash`, `gemini-2.5-flash-lite`) | `google-genai` | Q/A noise filtering, intent scoring (`1–10`, `>= 7` qualifies), keyword extraction, trend clustering, lead scraping enrichment, tender parsing |
| `craft_nuance` | `claude-sonnet-5-6` (overrideable via `.env`) | `anthropic` | Brand-voice community replies, case-study matching, anti-spam polish, viral hooks/scripts, cold email & cold call briefs |
| `mock` | Local deterministic rules | Built-in | Offline CI testing, local E2E verification, zero-cost sandbox runs |

---

## 2. Why Two-Stage Routing Cuts Cost by ~70–85%

Suppose Pillar 3 ingests **5,000 community posts/month** across Reddit, Discord, Quora, LinkedIn, FB, and Substack:
1. **Stage 1 (Gemini Flash — 5,000 calls)**: Filters out ~80% noise/off-topic/low-intent posts (`score < 7`).
2. **Stage 2 (Claude Sonnet — ~1,000 calls)**: Drafts high-craft replies *only* for qualified buyer-intent threads (`score >= 7`).
3. **Result**: Claude tokens are spent solely on qualified revenue opportunities, while every token and USD cent is logged to `llm_runs` by `pillar`, `entity_id`, and `task_tier` so ROI can be audited live on the dashboard.

---

## 3. Reliability & Failure Policy
- **Strict Pydantic output parsing** on both Gemini (`response_schema`) and Claude (JSON/tool schema extraction).
- **Exponential backoff** on transient rate limits (`429` / `503`).
- **Explicit error recording**: Failed LLM calls record status without silently losing discovered opportunities, allowing 1-click retry from the Approval Desk.
