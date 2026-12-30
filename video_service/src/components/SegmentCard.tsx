import React from "react";
import { AbsoluteFill, interpolate, useCurrentFrame, useVideoConfig } from "remotion";
import { activeSegment, SafeArea } from "../layout";
import { BrandColors, ScriptSegment } from "../types";

type Props = {
  segments: ScriptSegment[];
  brand: BrandColors;
  safe: SafeArea;
  fontSize: number;
  hookEndSec: number;
};

// Used when there is no camera or b-roll footage: the current script line on a rounded card.
export const SegmentCard: React.FC<Props> = ({ segments, brand, safe, fontSize, hookEndSec }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const t = frame / fps;
  if (t < hookEndSec) return null;
  const seg = activeSegment(segments, t);
  if (!seg) return null;
  const local = (t - seg.start) * fps;
  const opacity = interpolate(local, [0, 6], [0, 1], { extrapolateRight: "clamp" });
  const lift = interpolate(local, [0, 8], [24, 0], { extrapolateRight: "clamp" });
  const index = segments.indexOf(seg) + 1;

  return (
    <AbsoluteFill
      style={{
        justifyContent: "center",
        alignItems: "center",
        paddingLeft: safe.left,
        paddingRight: safe.right,
        paddingTop: safe.top,
        paddingBottom: safe.bottom + fontSize * 2.4,
      }}
    >
      <div
        style={{
          opacity,
          transform: `translateY(${lift}px)`,
          backgroundColor: "rgba(255,255,255,0.92)",
          borderRadius: 32,
          padding: `${fontSize * 0.8}px ${fontSize * 0.9}px`,
          boxShadow: "0 24px 60px rgba(17,24,39,0.10)",
          color: brand.ink,
          maxWidth: "100%",
        }}
      >
        <div
          style={{
            width: fontSize * 1.3,
            height: fontSize * 1.3,
            borderRadius: 999,
            backgroundColor: brand.black,
            color: "#ffffff",
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            fontFamily: "'Plus Jakarta Sans', Inter, Arial, sans-serif",
            fontWeight: 800,
            fontSize: fontSize * 0.6,
            marginBottom: fontSize * 0.5,
          }}
        >
          {index}
        </div>
        <div
          style={{
            fontFamily: "'Plus Jakarta Sans', Inter, Arial, sans-serif",
            fontWeight: 700,
            fontSize,
            lineHeight: 1.2,
          }}
        >
          {seg.text}
        </div>
      </div>
    </AbsoluteFill>
  );
};
