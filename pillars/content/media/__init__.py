"""Content media toolkit: voice, captions, b-roll, auto cut, thumbnails and Remotion renders.

Every adapter has a real implementation and a practice stand-in with the same interface.
The ``select_*`` helpers pick the real one when its key or tool is available. Set
``MEDIA_FORCE_PRACTICE=1`` (or pass ``force_practice=True``) to always use stand-ins.

Main entry point: ``build_video(draft, mode="camera" | "ai_voice")``.
"""

from pillars.content.media.autocut import (
    AutoCutter,
    AutoEditorCutter,
    PracticeCutter,
    select_autocutter,
)
from pillars.content.media.broll import (
    BRollFinder,
    PexelsBRoll,
    PixabayBRoll,
    PracticeBRoll,
    keywords_from_text,
    plan_broll_timeline,
    select_broll_finder,
)
from pillars.content.media.captions import (
    CaptionEngine,
    EstimatedCaptions,
    FasterWhisperCaptions,
    WhisperXCaptions,
    captions_from_alignment,
    estimate_word_timings,
    select_caption_engine,
    words_to_srt,
)
from pillars.content.media.models import (
    AutoCutResult,
    BrandColors,
    BRollAsset,
    BRollSearchResult,
    CaptionResult,
    CaptionWord,
    MediaBuildResult,
    MediaStep,
    RenderResult,
    ThumbnailResult,
    ThumbnailSpec,
    VideoProps,
    VoiceResult,
)
from pillars.content.media.pipeline import (
    MediaAdapters,
    build_video,
    check_gate,
    select_adapters,
)
from pillars.content.media.render_client import (
    PracticeRenderClient,
    RenderClient,
    Renderer,
    composition_for,
    select_render_client,
)
from pillars.content.media.thumbnail import build_thumbnail_spec, render_thumbnail
from pillars.content.media.voice import (
    EdgeTTSVoice,
    ElevenLabsVoice,
    PiperVoice,
    PracticeVoice,
    VoiceAdapter,
    select_voice_adapter,
)

# Env vars the media toolkit reads (for the connector catalog / settings screen).
MEDIA_ENV_VARS: dict[str, str] = {
    "ELEVENLABS_API_KEY": "ElevenLabs key for the AI voice track",
    "ELEVENLABS_VOICE_ID": "ElevenLabs voice to use (founder voice clone, with consent)",
    "ELEVENLABS_MODEL_ID": "Optional ElevenLabs model, default eleven_multilingual_v2",
    "PIPER_MODEL": "Path to a Piper .onnx voice for local text to speech",
    "EDGE_TTS_VOICE": "Optional edge-tts voice name, default en-US-AriaNeural",
    "WHISPER_MODEL": "Optional faster-whisper / WhisperX model size, default base",
    "PEXELS_API_KEY": "Pexels key for stock b-roll",
    "PIXABAY_API_KEY": "Pixabay key, used when Pexels has no key or no results",
    "AUTO_EDITOR_BIN": "Optional path to the auto-editor binary",
    "VIDEO_SERVICE_URL": "Remotion render server URL, default http://127.0.0.1:3123",
    "VIDEO_SERVICE_TOKEN": "Optional shared token for the render server",
    "MEDIA_WORK_DIR": "Where build files go, default data/media (must match the server MEDIA_ROOT)",
    "MEDIA_FORCE_PRACTICE": "Set to 1 to always use practice stand-ins",
}

__all__ = [
    "MEDIA_ENV_VARS",
    "AutoCutResult",
    "AutoCutter",
    "AutoEditorCutter",
    "BRollAsset",
    "BRollFinder",
    "BRollSearchResult",
    "BrandColors",
    "CaptionEngine",
    "CaptionResult",
    "CaptionWord",
    "EdgeTTSVoice",
    "ElevenLabsVoice",
    "EstimatedCaptions",
    "FasterWhisperCaptions",
    "MediaAdapters",
    "MediaBuildResult",
    "MediaStep",
    "PexelsBRoll",
    "PiperVoice",
    "PixabayBRoll",
    "PracticeBRoll",
    "PracticeCutter",
    "PracticeRenderClient",
    "PracticeVoice",
    "RenderClient",
    "RenderResult",
    "Renderer",
    "ThumbnailResult",
    "ThumbnailSpec",
    "VideoProps",
    "VoiceAdapter",
    "VoiceResult",
    "WhisperXCaptions",
    "build_thumbnail_spec",
    "build_video",
    "captions_from_alignment",
    "check_gate",
    "composition_for",
    "estimate_word_timings",
    "keywords_from_text",
    "plan_broll_timeline",
    "render_thumbnail",
    "select_adapters",
    "select_autocutter",
    "select_broll_finder",
    "select_caption_engine",
    "select_render_client",
    "select_voice_adapter",
    "words_to_srt",
]
