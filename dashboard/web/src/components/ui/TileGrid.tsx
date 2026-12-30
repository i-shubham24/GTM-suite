"use client";

import { cx, FOCUS_RING, MOTION, OBSIDIAN_FILL } from "./utils";

export interface Tile {
  id: string;
  label: string;
}

export interface TileGridProps {
  tiles: Tile[];
  selected?: string;
  onSelect?: (id: string) => void;
  /** Accessible group name. */
  label: string;
  columns?: 2 | 3;
  className?: string;
}

/** Grid of rounded tiles; the selected tile is black. */
export default function TileGrid({ tiles, selected, onSelect, label, columns = 2, className }: TileGridProps) {
  return (
    <div
      role="group"
      data-connector-edge=""
      aria-label={label}
      className={cx(
        "grid gap-3 rounded-[28px] border border-[var(--gtm-hairline)] p-3",
        columns === 2 ? "grid-cols-2" : "grid-cols-3",
        className,
      )}
    >
      {tiles.map((tile) => {
        const isSelected = tile.id === selected;
        return (
          <button
            key={tile.id}
            type="button"
            aria-pressed={isSelected}
            data-anchor={`tile:${tile.id}`}
            onClick={() => onSelect?.(tile.id)}
            className={cx(
              "flex min-h-[88px] items-center rounded-[var(--gtm-radius-tile,22px)] px-4 py-3 text-left text-[12px] leading-[1.35]",
              isSelected ? cx(OBSIDIAN_FILL, "font-semibold shadow-lg") : "glass-card font-medium hover:-translate-y-0.5",
              MOTION,
              FOCUS_RING,
            )}
          >
            <span className="line-clamp-2">{tile.label}</span>
          </button>
        );
      })}
    </div>
  );
}
