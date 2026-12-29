# 03 — Pillar 2: Content & Social Media Engine Blueprint (Priority 2)

> **Goal**: Free organic authority engine inspired by a modular 30-agent social media pipeline, split into **Camera** (`YouTube`, `TikTok`, `Instagram`) and **Non-Camera** (`LinkedIn`, `Twitter/X`).

---

## 1. Pipeline Stages & Agent Roles

### Stage A — Shared Context & Knowledge Base
- Pulls directly from `core/knowledge_base.py` (`humble_solutions.yaml`), Pillar 3 winning Q&A threads, and past post performance metrics.

### Stage B — Researcher (`trends.db` + `questions.db` Parity)
- **Trend Spotter** (Gemini): Tracks breakout topics across YouTube, TikTok, X, and search trends.
- **Question Miner** (Gemini): Imports top unanswered/high-engagement buyer questions directly from Pillar 3 (`qa_opportunities`) into `content_questions`.
- **Keyword & Topic Ranker** (Gemini): Scores topics by search intent, ICP relevance (US/CA/UK/EU/AU), and revenue-line fit (Tech AMC, Outsourcing, SEO/Performance).

### Stage C — Competitor Researcher
- **Profile Tracker**: Monitors 5–15 benchmark agencies, tech founders, and marketing creators.
- **24h Video Analyzer & Outlier Picker** (Gemini): Flags videos exceeding `2.5x` channel median views within 24–72h.
- **Format Decoder** (Claude): Extracts hook pattern, pacing structure, CTA style, and visual framing.

### Stage D — Script & Hook Studio
- **Style Learner** (Claude): Learns cadence and vocabulary from approved founder posts.
- **Hook Generator & Scorer** (Claude + Gemini): Generates 5–10 hook variations per topic; scores scroll-stop strength and curiosity gap.
- **Script Writer & Fact Checker** (Claude): Writes short-form (`30–60s` Reels/TikTok/Shorts), long-form (`YouTube`), and text posts (`LinkedIn`/`X` threads), cross-checking claims against KB proof points.

### Stage E — Dual-Mode Video Production & Editing
1. **Local / Low-Cost Mode** (default MVP):
   - Local/lightweight TTS (Edge TTS / Kokoro / Piper)
   - Whisper word-level timestamps & burned-in captions
   - FFmpeg programmatic assembly + stock/screen-recording B-roll + loudness normalization
2. **Optional API Mode**:
   - ElevenLabs voice cloning + HeyGen / AI Avatar API rendering

### Stage F — Unified Approval Desk & Auto-Scheduler
- Every script, caption, and rendered video enters the **same `approval_queue`** used by Pillar 3.
- 1-click Approve/Edit -> schedules across YouTube, TikTok, Instagram, LinkedIn, and X, then feeds 48h/7d engagement back into `trends` / `style` memory.

---

## 2. Interface Contract (Prepared in `pillar2_content/interfaces.py`)

In Phase 1, `pillar2_content/interfaces.py` established typed Pydantic schemas and abstract interfaces (`ResearcherInterface`, `CompetitorDecoderInterface`, `ScriptStudioInterface`, `VideoRendererInterface`) alongside DB models (`ContentTrend`, `ContentQuestion`, `ContentDraft`), now implemented in `pillar2_content/researcher.py`, `competitor_decoder.py`, `script_studio.py`, and `video_producer.py` on top of `core.llm.LLMRouter` and `dashboard`.
