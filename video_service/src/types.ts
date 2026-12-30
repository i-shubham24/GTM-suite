// Shared prop contract for every composition.
// The Python side (pillar2_content/media/render_client.py) builds exactly this shape.
// Keep both sides in sync: field names are camelCase here and in the JSON payload.

export type CaptionWord = {
  word: string;
  start: number; // seconds
  end: number; // seconds
};

export type ScriptSegment = {
  text: string;
  start: number; // seconds
  end: number; // seconds
};

export type BRollClip = {
  src: string; // http(s) URL, or a path the render server can map to its media folder
  start: number; // seconds on the video timeline
  end: number; // seconds on the video timeline
  origin?: string; // "live" | "sample" | "manual"
};

export type CameraClip = {
  src: string;
  trimStartSec?: number;
  trimEndSec?: number;
};

export type MusicTrack = {
  src: string;
  volume: number; // 0..1
};

export type BrandColors = {
  canvas: string;
  ink: string;
  accent: string;
  coral: string;
  black: string;
};

export type Platform = "tiktok" | "instagram" | "youtube" | "linkedin" | "x" | "facebook";

// `type` (not `interface`) so it satisfies Remotion's Record<string, unknown> constraint.
export type VideoProps = {
  hookText: string;
  segments: ScriptSegment[];
  captions: CaptionWord[];
  voiceoverSrc?: string | null;
  broll: BRollClip[];
  cameraClip?: CameraClip | null;
  music?: MusicTrack | null;
  brand: BrandColors;
  logoSrc?: string | null;
  platform?: Platform;
  durationSec?: number | null;
  hookDurationSec?: number;
};

export type FormatId = "Vertical916" | "Square11" | "Landscape169";

export const DEFAULT_BRAND: BrandColors = {
  canvas: "#eef2ff",
  ink: "#111827",
  accent: "#8ea9f8", // periwinkle
  coral: "#e17066",
  black: "#0d0e12",
};

export const DEFAULT_PROPS: VideoProps = {
  hookText: "Three checks before you hire a dev agency",
  segments: [
    { text: "Ask for a live project you can click.", start: 0, end: 3.2 },
    { text: "Ask who writes the code day to day.", start: 3.2, end: 6.2 },
    { text: "Ask how changes are priced after launch.", start: 6.2, end: 9.4 },
  ],
  captions: [],
  voiceoverSrc: null,
  broll: [],
  cameraClip: null,
  music: null,
  brand: DEFAULT_BRAND,
  logoSrc: null,
  platform: "tiktok",
  durationSec: null,
  hookDurationSec: 3,
};

export const FPS = 30;
export const MIN_DURATION_SEC = 3;
export const TAIL_SEC = 0.5;
