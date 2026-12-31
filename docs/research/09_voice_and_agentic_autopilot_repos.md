# 09: Voice Dictation & Agentic Autopilot Open-Source Stack (Windows 11)

This research evaluates free, open-source alternatives for Windows 11 across two operational layers: (1) local voice dictation and verbal AI commands replacing Wispr Flow, and (2) desktop, browser, and frontend agentic execution tools replacing Skydive and Muse. Every tool is mapped to a practical founder workflow alongside a local Next.js and FastAPI web dashboard.

## Part 1: Voice Dictation & Verbal AI Command Tools (Replacing Wispr Flow)

### 1.1 Feature, Architecture & Engine Comparison

| Dimension | Handy (`cjpais/Handy`) | OpenWhispr (`OpenWhispr/openwhispr`) | SpeakoFlow (`AbhishekBarali/SpeakoFlow`) | faster-whisper Web API (`SYSTRAN/faster-whisper` + `speaches-ai/speaches`) |
| :--- | :--- | :--- | :--- | :--- |
| **GitHub URL** | `https://github.com/cjpais/Handy` | `https://github.com/OpenWhispr/openwhispr` | `https://github.com/AbhishekBarali/SpeakoFlow` | `https://github.com/SYSTRAN/faster-whisper` & `https://github.com/speaches-ai/speaches` |
| **License** | MIT | MIT | MIT | MIT (both repositories) |
| **Desktop Stack** | Tauri (Rust backend + React frontend) | Electron + React + Tailwind + Vercel AI SDK | Tauri 2 (Rust backend + React/TS frontend) | Headless Python (FastAPI + Uvicorn + CTranslate2) |
| **Windows 11 Support** | Native (`winget`, `.exe`, `.msi`), system tray | Native (64-bit `.exe` & portable build), system tray | Native (64-bit `_x64-setup.exe`, `.msi`), system tray | Docker Desktop (WSL 2) or native Python (`uv`) |
| **Audio Capture & VAD** | `cpal` (WASAPI on Windows) + local Silero VAD | Native system audio hooks + `sherpa-onnx` / ONNX Runtime | `cpal` mic capture + `rodio` audio pipeline + pause-splitting | None built-in (client/browser streams audio via HTTP) |
| **Speech Models & Acceleration** | `transcribe-rs` / `whisper.cpp` (Whisper, Parakeet V3, Moonshine); Vulkan GPU | `whisper.cpp`, ONNX Runtime (Parakeet, Cohere Transcribe, Ribbon 1) | `whisper.cpp` (`.bin`), Parakeet, custom Hugging Face models | CTranslate2 Whisper models (`INT8` CPU, `FP16` NVIDIA CUDA) + Piper/Kokoro TTS |
| **AI Cleanup & Voice Commands** | Experimental LLM post-processing (secondary hotkey; local or OpenAI) | Built-in `llama.cpp` or BYOK cloud; Voice Assistant edits highlighted text; Meeting Mode diarization | **SpeakoFlow Mini** (`Qwen3.5-0.8B` Q8_0 on `llama.cpp`) + deterministic rules; "Hey Flow" text generation; screen reading | Raw STT transcription + SSE streaming; downstream LLM formatting handled by your own app |
| **Hotkey Model** | Hold-to-talk or tap-to-toggle (`Ctrl + Space` default) + post-process hotkey (`Ctrl + Shift + Space`) | Native Windows modifier-only listener (`Ctrl + Win` dictation, plus Assistant, Translation, Meeting hotkeys) | Hold-to-talk or tap-to-toggle + mouse button bindings; modifier combos (e.g. `+ Shift`) for AI cleanup | No OS hotkey (triggered by web UI button, JS shortcut, or SDK call) |
| **Text Injection** | Auto-pastes at active Windows cursor | Auto-pastes at active cursor (no special accessibility permissions needed) | Writes to clipboard and sends programmatic paste at active cursor | Returns JSON / SSE stream to caller (`http://localhost:8000/v1/audio/transcriptions`) |

### 1.2 Detailed Breakdown & Windows 11 Setup Workflows

#### A. Handy (`cjpais/Handy`)
* **Strengths:** Minimalist, ultra-lightweight Rust/Tauri footprint with low memory overhead. Silero VAD strips dead air before transcription, and Vulkan acceleration lets AMD, Intel, or NVIDIA GPUs accelerate Whisper models on Windows 11.
* **Limitations:** Focused primarily on clean dictation rather than deep meeting transcription or multi-turn voice assistant workflows. LLM post-processing is experimental.
* **Windows 11 Setup Workflow:**
  1. Install via Winget in PowerShell: `winget install cjpais.Handy`
  2. Launch Handy from the system tray and download **Parakeet V3** for fast CPU inference or **Whisper Small / Medium / Turbo** if using GPU acceleration.
  3. Set your preferred Push-to-Talk or Toggle hotkey (default `Ctrl + Space`) and optional post-processing hotkey (`Ctrl + Shift + Space`).

#### B. OpenWhispr (`OpenWhispr/openwhispr`)
* **Strengths:** Closest feature parity to Wispr Flow plus Granola-style meeting notes. Native Windows keyboard listener captures modifier-only shortcuts like `Ctrl + Win` without triggering the Start menu. Separates **Dictation**, **Voice Assistant**, **Translation**, and **Meeting Mode**.
* **Limitations:** Electron runtime uses more RAM than Tauri-based alternatives (`Handy` or `SpeakoFlow`).
* **Windows 11 Setup Workflow:**
  1. Download the 64-bit Windows `.exe` installer or portable archive from `https://github.com/OpenWhispr/openwhispr/releases`.
  2. Open **Settings**, choose offline local STT (`whisper.cpp` or ONNX Parakeet / Ribbon 1) plus optional `llama.cpp` or BYOK API keys for Claude/GPT/Groq.
  3. Customize shortcuts under **Settings -> Hotkeys** (`Ctrl + Win` default for hold-to-talk dictation).

#### C. SpeakoFlow (`AbhishekBarali/SpeakoFlow`)
* **Strengths:** Combines Tauri 2 speed with Wispr-like polish via **SpeakoFlow Mini** (`Qwen3.5-0.8B` Q8_0 on `llama.cpp`). Applies restrained self-corrections cleanly, supports "Hey Flow" generation, background audio muting, pause-splitting, and mouse bindings.
* **Windows 11 Setup Workflow:**
  1. Download the 64-bit `_x64-setup.exe` or `.msi` installer from `https://github.com/AbhishekBarali/SpeakoFlow/releases`.
  2. Choose a Whisper `.bin` or Parakeet model and enable **SpeakoFlow Mini** for restrained local CPU cleanup.
  3. Bind a hold-to-talk trigger for raw dictation and secondary modifier combo (`+ Shift`) for styled AI cleanup.

#### D. faster-whisper Local Web API (`SYSTRAN/faster-whisper` + `speaches-ai/speaches`)
* **Strengths:** OpenAI-compatible HTTP/SSE speech server running CTranslate2 (`INT8`/`FP16`) + built-in Piper/Kokoro TTS, plus integrated directly in GTM Suite via `POST /api/agent/transcribe` (alongside native browser Web Speech API fallback inside Chrome/Edge).

## Part 2: Desktop & Browser AI Execution Agents (Replacing Skydive / Muse)

| Tool / Repository | GitHub URL | License | Primary Domain | Windows 11 Runtime & Architecture | Safety & Human-in-the-Loop Model |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Open-Skydive** | `https://github.com/Valen-Team/open-skydive` | Apache-2.0 | OS-wide desktop steering & annotation (Skydive alternative) | Electron (Node 22.12+), local Whisper/Qwen3-ASR, Tesseract OCR, Ollama/LM Studio or cloud, MCP | Click-through **Blue Virtual Pointer** preview; approval tiers; per-app OCR privacy masking; `Esc` x2 emergency stop |
| **Skyvern** | `https://github.com/Skyvern-AI/skyvern` | AGPL-3.0 | Vision-driven browser workflow automation | Python 3.11 + FastAPI + PostgreSQL + Playwright/CDP; Docker Desktop (WSL 2); MCP server | Deterministic workflow steps, JSON extraction, 2FA/TOTP hooks |
| **Helicon** | `https://github.com/HarjjotSinghh/helicon` | MIT | Desktop GUI & VS Code extension for Meta Muse Code CLI | Tauri 2 (Rust + React), bundled runtime with native Windows & WSL 2 path translation | Multi-thread management, inline code diffs, explicit action approval UI |
| **Muse Desktop** | `https://github.com/EtienneLescot/muse-desktop` | MIT | Desktop companion for Muse Code with computer use | Tauri desktop app for Windows, macOS, Linux | Git worktree isolation, subagent tracking, opt-in screen viewing & Windows app control |
| **Muse4AI** | `https://github.com/andrew-babo/muse4ai` | MIT | Local bridge giving Muse accounts persistent identity, memory & skills | Windows-first local app (`%APPDATA%\MuseStudio`), REST + MCP interfaces | Local-first credential/state storage; exposes scoped MCP tools |
| **CopilotKit** | `https://github.com/CopilotKit/CopilotKit` | MIT | React Shared State + Generative UI agentic runtime | `@copilotkit/react-core` + Python `copilotkit` SDK over FastAPI / LangGraph | Human-in-the-loop tool-call UI approvals |
| **assistant-ui** | `https://github.com/assistant-ui/assistant-ui` | MIT | Headless ChatGPT-grade UI primitives | `@assistant-ui/react` + Tailwind + custom SSE/REST adapters | Composable thread & tool-call rendering |
