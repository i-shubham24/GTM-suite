import React from "react";
import { AbsoluteFill, interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { SafeArea } from "../layout";
import { BrandColors } from "../types";

type Props = {
  text: string;
  brand: BrandColors;
  safe: SafeArea;
  durationSec: number;
  fontSize: number;
};

// Hook card shown for the first few seconds: rounded white card, coral marker, scale-in.
export const HookOverlay: React.FC<Props> = ({ text, brand, safe, durationSec, fontSize }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const total = Math.round(durationSec * fps);
  if (!text.trim() || frame >= total) return null;

  const enter = spring({ frame, fps, config: { damping: 18, stiffness: 160 } });
  const exit = interpolate(frame, [total - 8, total], [1, 0], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const scale = interpolate(enter, [0, 1], [0.92, 1]);

  return (
    <AbsoluteFill
      style={{
        justifyContent: "flex-start",
        alignItems: "center",
        paddingTop: safe.top + 40,
        paddingLeft: safe.left,
        paddingRight: safe.right,
      }}
    >
      <div
        style={{
          opacity: Math.min(enter, exit),
          transform: `scale(${scale})`,
          backgroundColor: "rgba(255, 255, 255, 0.94)",
          color: brand.ink,
          borderRadius: 32,
          padding: `${fontSize * 0.5}px ${fontSize * 0.65}px`,
          boxShadow: "0 18px 50px rgba(13, 14, 18, 0.18)",
          display: "flex",
          alignItems: "center",
          gap: fontSize * 0.4,
          maxWidth: "100%",
        }}
      >
        <div
          style={{
            width: fontSize * 0.32,
            alignSelf: "stretch",
            minHeight: fontSize,
            borderRadius: 999,
            backgroundColor: brand.coral,
            flexShrink: 0,
          }}
        />
        <div
          style={{
            fontFamily: "'Plus Jakarta Sans', Inter, Arial, sans-serif",
            fontWeight: 800,
            fontSize,
            lineHeight: 1.12,
            letterSpacing: -0.5,
          }}
        >
          {text}
        </div>
      </div>
    </AbsoluteFill>
  );
};
