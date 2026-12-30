import React, { useMemo } from "react";
import { AbsoluteFill, useCurrentFrame, useVideoConfig } from "remotion";
import { paginateCaptions, SafeArea } from "../layout";
import { BrandColors, CaptionWord } from "../types";

type Props = {
  words: CaptionWord[];
  brand: BrandColors;
  safe: SafeArea;
  maxWords: number;
  fontSize: number;
};

// Burned-in captions, a few words at a time. The word being spoken gets a periwinkle pill.
export const Captions: React.FC<Props> = ({ words, brand, safe, maxWords, fontSize }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const t = frame / fps;
  const pages = useMemo(() => paginateCaptions(words, maxWords), [words, maxWords]);
  const page = pages.find((p) => t >= p.start && t < p.end + 0.15);
  if (!page) return null;

  return (
    <AbsoluteFill
      style={{
        justifyContent: "flex-end",
        alignItems: "center",
        paddingLeft: safe.left,
        paddingRight: safe.right,
        paddingBottom: safe.bottom,
      }}
    >
      <div
        style={{
          display: "flex",
          flexWrap: "wrap",
          justifyContent: "center",
          gap: fontSize * 0.18,
          padding: `${fontSize * 0.28}px ${fontSize * 0.42}px`,
          borderRadius: fontSize * 0.7,
          backgroundColor: hexWithAlpha(brand.black, 0.82),
          maxWidth: "100%",
        }}
      >
        {page.words.map((w, i) => {
          const active = t >= w.start && t < w.end;
          return (
            <span
              key={`${w.start}-${i}`}
              style={{
                fontFamily: "'Plus Jakarta Sans', Inter, Arial, sans-serif",
                fontWeight: 800,
                fontSize,
                lineHeight: 1.15,
                padding: `0 ${fontSize * 0.22}px`,
                borderRadius: fontSize * 0.45,
                color: active ? brand.black : "#ffffff",
                backgroundColor: active ? brand.accent : "transparent",
                transform: active ? "scale(1.06)" : "scale(1)",
              }}
            >
              {w.word}
            </span>
          );
        })}
      </div>
    </AbsoluteFill>
  );
};

export function hexWithAlpha(hex: string, alpha: number): string {
  const clean = hex.replace("#", "");
  if (!/^[0-9a-fA-F]{6}$/.test(clean)) return hex;
  const r = parseInt(clean.slice(0, 2), 16);
  const g = parseInt(clean.slice(2, 4), 16);
  const b = parseInt(clean.slice(4, 6), 16);
  return `rgba(${r}, ${g}, ${b}, ${alpha})`;
}
