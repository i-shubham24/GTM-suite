import React from "react";
import { AbsoluteFill, Audio, Img, OffthreadVideo, Sequence, useVideoConfig } from "remotion";
import { SafeArea } from "../layout";
import { BRollClip, BrandColors, CameraClip, MusicTrack } from "../types";
import { resolveSrc } from "./resolveSrc";

export const CanvasBackground: React.FC<{ brand: BrandColors }> = ({ brand }) => (
  <AbsoluteFill
    style={{
      background: `linear-gradient(160deg, ${brand.canvas} 0%, #f3f5fa 55%, #e7ecf7 100%)`,
    }}
  />
);

export const CameraLayer: React.FC<{ clip: CameraClip }> = ({ clip }) => {
  const { fps } = useVideoConfig();
  const trimBefore = clip.trimStartSec ? Math.round(clip.trimStartSec * fps) : undefined;
  const trimAfter = clip.trimEndSec ? Math.round(clip.trimEndSec * fps) : undefined;
  return (
    <AbsoluteFill>
      <OffthreadVideo
        src={resolveSrc(clip.src)}
        trimBefore={trimBefore}
        trimAfter={trimAfter}
        style={{ width: "100%", height: "100%", objectFit: "cover" }}
      />
    </AbsoluteFill>
  );
};

export const BRollLayer: React.FC<{ clips: BRollClip[] }> = ({ clips }) => {
  const { fps } = useVideoConfig();
  return (
    <>
      {clips
        .filter((c) => c.src && c.end > c.start)
        .map((clip, i) => {
          const from = Math.max(0, Math.round(clip.start * fps));
          const duration = Math.max(1, Math.round((clip.end - clip.start) * fps));
          return (
            <Sequence key={`${clip.src}-${i}`} from={from} durationInFrames={duration} layout="none">
              <AbsoluteFill>
                <OffthreadVideo
                  src={resolveSrc(clip.src)}
                  muted
                  style={{ width: "100%", height: "100%", objectFit: "cover" }}
                />
              </AbsoluteFill>
            </Sequence>
          );
        })}
    </>
  );
};

// Light top and bottom shade so white captions stay readable over bright footage.
export const ReadabilityShade: React.FC = () => (
  <AbsoluteFill
    style={{
      background:
        "linear-gradient(180deg, rgba(13,14,18,0.35) 0%, rgba(13,14,18,0) 22%, rgba(13,14,18,0) 62%, rgba(13,14,18,0.45) 100%)",
    }}
  />
);

export const SoundLayer: React.FC<{ voiceoverSrc?: string | null; music?: MusicTrack | null }> = ({
  voiceoverSrc,
  music,
}) => (
  <>
    {voiceoverSrc ? <Audio src={resolveSrc(voiceoverSrc)} /> : null}
    {music && music.src ? (
      <Audio src={resolveSrc(music.src)} volume={Math.min(1, Math.max(0, music.volume))} />
    ) : null}
  </>
);

export const LogoBadge: React.FC<{ src: string; safe: SafeArea; size: number }> = ({ src, safe, size }) => (
  <AbsoluteFill style={{ alignItems: "flex-end", justifyContent: "flex-start" }}>
    <div
      style={{
        marginTop: safe.top - size * 0.6 > 24 ? safe.top - size * 0.6 : 24,
        marginRight: safe.right,
        width: size,
        height: size,
        borderRadius: size / 2,
        backgroundColor: "rgba(255,255,255,0.92)",
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        overflow: "hidden",
        boxShadow: "0 8px 24px rgba(13,14,18,0.16)",
      }}
    >
      <Img src={resolveSrc(src)} style={{ width: "72%", height: "72%", objectFit: "contain" }} />
    </div>
  </AbsoluteFill>
);
