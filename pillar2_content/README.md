# Pillar 2 — Content & Social Media Engine

Implemented modules extending `pillar2_content/interfaces.py` and sharing `core.llm.LLMRouter` + `approval_queue`:
- `researcher.py`: populates `content_trends` (`trends.db` parity) and `content_questions` (`questions.db` parity, cross-feeding top Pillar 3 buyer questions).
- `competitor_decoder.py`: 24h outlier picker (`>= 2.5x`) + hook/format decoder.
- `script_studio.py`: hook scorer + fact-checked script writer (Claude) queued to Approval Desk.
- `video_producer.py`: manifest/payload builder for local TTS + Whisper + FFmpeg AND optional ElevenLabs + HeyGen API + Postiz scheduling.
