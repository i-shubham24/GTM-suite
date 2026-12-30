import React from "react";
import { AbsoluteFill } from "remotion";
import { Captions } from "./components/Captions";
import { HookOverlay } from "./components/HookOverlay";
import {
  BRollLayer,
  CameraLayer,
  CanvasBackground,
  LogoBadge,
  ReadabilityShade,
  SoundLayer,
} from "./components/MediaLayers";
import { SegmentCard } from "./components/SegmentCard";
import { safeAreaFor, wordsPerLine } from "./layout";
import { DEFAULT_BRAND, FormatId, VideoProps } from "./types";

const TYPE_SCALE: Record<FormatId, { caption: number; hook: number; segment: number; logo: number }> = {
  Vertical916: { caption: 76, hook: 68, segment: 60, logo: 96 },
  Square11: { caption: 60, hook: 56, segment: 50, logo: 80 },
  Landscape169: { caption: 58, hook: 60, segment: 54, logo: 84 },
};

export const MainVideo: React.FC<VideoProps & { format: FormatId }> = (props) => {
  const { format } = props;
  const brand = { ...DEFAULT_BRAND, ...(props.brand ?? {}) };
  const safe = safeAreaFor(format, props.platform ?? "tiktok");
  const scale = TYPE_SCALE[format];
  const broll = props.broll ?? [];
  const hasFootage = Boolean(props.cameraClip?.src) || broll.length > 0;
  const hookSec = props.hookDurationSec ?? 3;

  return (
    <AbsoluteFill style={{ backgroundColor: brand.black }}>
      <CanvasBackground brand={brand} />
      {props.cameraClip?.src ? <CameraLayer clip={props.cameraClip} /> : null}
      <BRollLayer clips={broll} />
      {hasFootage ? <ReadabilityShade /> : null}
      {!hasFootage ? (
        <SegmentCard
          segments={props.segments ?? []}
          brand={brand}
          safe={safe}
          fontSize={scale.segment}
          hookEndSec={hookSec}
        />
      ) : null}
      <HookOverlay
        text={props.hookText ?? ""}
        brand={brand}
        safe={safe}
        durationSec={hookSec}
        fontSize={scale.hook}
      />
      <Captions
        words={props.captions ?? []}
        brand={brand}
        safe={safe}
        maxWords={wordsPerLine(format)}
        fontSize={scale.caption}
      />
      {props.logoSrc ? <LogoBadge src={props.logoSrc} safe={safe} size={scale.logo} /> : null}
      <SoundLayer voiceoverSrc={props.voiceoverSrc} music={props.music} />
    </AbsoluteFill>
  );
};
