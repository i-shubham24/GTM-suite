// Safe margins and timing helpers shared by all compositions.
import {
  CaptionWord,
  FormatId,
  MIN_DURATION_SEC,
  Platform,
  ScriptSegment,
  TAIL_SEC,
  VideoProps,
} from "./types";

export type SafeArea = { top: number; right: number; bottom: number; left: number };

export const FORMATS: Record<FormatId, { width: number; height: number }> = {
  Vertical916: { width: 1080, height: 1920 },
  Square11: { width: 1080, height: 1080 },
  Landscape169: { width: 1920, height: 1080 },
};

// Vertical feeds cover the bottom (caption, buttons) and right edge (like/share rail).
// Values are pixels on a 1080x1920 canvas, kept a little generous on purpose.
const VERTICAL_SAFE: Record<Platform, SafeArea> = {
  tiktok: { top: 160, right: 140, bottom: 420, left: 64 },
  instagram: { top: 220, right: 120, bottom: 380, left: 64 },
  youtube: { top: 200, right: 120, bottom: 380, left: 64 },
  facebook: { top: 220, right: 120, bottom: 400, left: 64 },
  linkedin: { top: 160, right: 96, bottom: 320, left: 64 },
  x: { top: 160, right: 96, bottom: 320, left: 64 },
};

export function safeAreaFor(format: FormatId, platform: Platform = "tiktok"): SafeArea {
  if (format === "Vertical916") {
    return VERTICAL_SAFE[platform] ?? VERTICAL_SAFE.tiktok;
  }
  if (format === "Square11") {
    // Feed posts: keep text off the outer 7.5% so crops and overlays never cut it.
    return { top: 80, right: 80, bottom: 120, left: 80 };
  }
  // 16:9: broadcast title-safe (about 5%) plus room for the player bar at the bottom.
  return { top: 72, right: 96, bottom: 140, left: 96 };
}

export function wordsPerLine(format: FormatId): number {
  if (format === "Landscape169") return 6;
  if (format === "Square11") return 4;
  return 3;
}

function lastEnd(items: Array<{ end: number }>): number {
  return items.reduce((max, item) => (Number.isFinite(item.end) && item.end > max ? item.end : max), 0);
}

export function computeDurationSec(props: VideoProps): number {
  if (props.durationSec && props.durationSec > 0) {
    return Math.max(MIN_DURATION_SEC, props.durationSec);
  }
  const content = Math.max(
    lastEnd(props.captions ?? []),
    lastEnd(props.segments ?? []),
    lastEnd(props.broll ?? []),
  );
  return Math.max(MIN_DURATION_SEC, content + TAIL_SEC);
}

export type CaptionPage = { words: CaptionWord[]; start: number; end: number };

// Groups words into short pages so only a few words show at once.
// A page breaks on the word limit or on a pause longer than 0.6 s.
export function paginateCaptions(words: CaptionWord[], maxWords: number): CaptionPage[] {
  const pages: CaptionPage[] = [];
  let current: CaptionWord[] = [];
  const flush = () => {
    if (current.length === 0) return;
    pages.push({ words: current, start: current[0].start, end: current[current.length - 1].end });
    current = [];
  };
  for (const word of words) {
    const prev = current[current.length - 1];
    if (current.length >= maxWords || (prev && word.start - prev.end > 0.6)) {
      flush();
    }
    current.push(word);
  }
  flush();
  return pages;
}

export function activeSegment(segments: ScriptSegment[], t: number): ScriptSegment | null {
  return segments.find((s) => t >= s.start && t < s.end) ?? null;
}
