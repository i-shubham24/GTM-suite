"""Thumbnail spec and PNG render.

``build_thumbnail_spec`` always works (plain data). ``render_thumbnail`` draws a PNG with Pillow
when it is installed; without Pillow it returns the spec only with ``rendered=False``.
"""

from __future__ import annotations

import importlib
import importlib.util
from pathlib import Path
from typing import Any

from pillar2_content.media._util import plain_text, words_of
from pillar2_content.media.models import (
    BrandColors,
    FaceCropHint,
    ThumbnailResult,
    ThumbnailSpec,
)

MAX_TITLE_WORDS = 7

_FONT_CANDIDATES = (
    "PlusJakartaSans-ExtraBold.ttf",
    "PlusJakartaSans-Bold.ttf",
    "arialbd.ttf",
    "Arial Bold.ttf",
    "DejaVuSans-Bold.ttf",
    "LiberationSans-Bold.ttf",
)


def thumbnail_title(hook: str, fallback: str = "") -> str:
    """Short, plain title from the hook: at most 7 words, no trailing punctuation, no em dashes."""
    source = plain_text(hook) or plain_text(fallback) or "Watch this"
    words = words_of(source)
    if len(words) > MAX_TITLE_WORDS + 2:
        words = words[:MAX_TITLE_WORDS]
    return " ".join(words).rstrip(",.;:!?") or "Watch this"


def thumbnail_size(channel: str, format_type: str) -> tuple[int, int]:
    if format_type == "long_video" or channel in {"linkedin", "x"}:
        return 1280, 720
    return 1080, 1920


def build_thumbnail_spec(
    *,
    hook: str,
    channel: str,
    format_type: str,
    brand: BrandColors | None = None,
    subtitle: str = "",
    source_frame_path: str | None = None,
    logo_path: str | None = None,
    script_fallback: str = "",
) -> ThumbnailSpec:
    b = brand or BrandColors()
    width, height = thumbnail_size(channel, format_type)
    vertical = height > width
    face = (
        FaceCropHint(anchor="center", box=(0.12, 0.44, 0.76, 0.48))
        if vertical
        else FaceCropHint(anchor="right", box=(0.56, 0.08, 0.40, 0.84))
    )
    return ThumbnailSpec(
        title=thumbnail_title(hook, script_fallback),
        subtitle=plain_text(subtitle),
        width=width,
        height=height,
        canvas=b.canvas,
        ink=b.ink,
        accent=b.accent,
        coral=b.coral,
        black=b.black,
        layout="text_center" if vertical else "text_left_face_right",
        face_crop=face,
        source_frame_path=source_frame_path,
        logo_path=logo_path,
    )


def pillow_available() -> bool:
    try:
        return importlib.util.find_spec("PIL") is not None
    except (ImportError, ValueError):
        return False


def _hex(color: str) -> tuple[int, int, int]:
    c = color.lstrip("#")
    return (int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)) if len(c) == 6 else (17, 24, 39)


def _load_font(image_font: Any, size: int) -> Any:
    for name in _FONT_CANDIDATES:
        try:
            return image_font.truetype(name, size)
        except OSError:
            continue
    try:
        return image_font.load_default(size=size)
    except TypeError:  # Pillow < 10.1
        return image_font.load_default()


def _wrap(draw: Any, text: str, font: Any, max_width: int) -> list[str]:
    lines: list[str] = []
    current = ""
    for word in text.split():
        trial = f"{current} {word}".strip()
        if draw.textlength(trial, font=font) <= max_width or not current:
            current = trial
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines


def render_thumbnail(spec: ThumbnailSpec, out_path: Path) -> ThumbnailResult:
    if not pillow_available():
        return ThumbnailResult(
            spec=spec, rendered=False, mode="skipped", provider="none",
            detail="Pillow is not installed, so only the thumbnail spec was made. pip install Pillow to draw a PNG.",
        )
    image_mod: Any = importlib.import_module("PIL.Image")
    draw_mod: Any = importlib.import_module("PIL.ImageDraw")
    font_mod: Any = importlib.import_module("PIL.ImageFont")

    w, h = spec.width, spec.height
    top, bottom = _hex(spec.canvas), _hex("#e7ecf7")
    img = image_mod.new("RGB", (w, h), top)
    draw = draw_mod.Draw(img)
    for y in range(h):
        t = y / max(1, h - 1)
        draw.line([(0, y), (w, y)], fill=tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(3)))

    fx, fy, fw, fh = spec.face_crop.box
    face_box = (int(fx * w), int(fy * h), int((fx + fw) * w), int((fy + fh) * h))
    radius = max(20, int(min(w, h) * 0.04))
    frame_used = False
    if spec.source_frame_path and Path(spec.source_frame_path).exists():
        try:
            src = image_mod.open(spec.source_frame_path).convert("RGB")
            bw, bh = face_box[2] - face_box[0], face_box[3] - face_box[1]
            scale = max(bw / src.width, bh / src.height)
            src = src.resize((int(src.width * scale) + 1, int(src.height * scale) + 1))
            left, upper = (src.width - bw) // 2, (src.height - bh) // 2
            src = src.crop((left, upper, left + bw, upper + bh))
            mask = image_mod.new("L", (bw, bh), 0)
            draw_mod.Draw(mask).rounded_rectangle([0, 0, bw, bh], radius=radius, fill=255)
            img.paste(src, face_box[:2], mask)
            frame_used = True
        except OSError:
            frame_used = False
    if not frame_used:
        draw.rounded_rectangle(face_box, radius=radius, outline=_hex(spec.accent), width=6)

    # Title card: rounded white panel with a coral marker, kept clear of the face area.
    pad = int(min(w, h) * 0.06)
    if spec.layout == "text_left_face_right":
        card = (pad, int(h * 0.18), int(fx * w) - pad // 2, int(h * 0.82))
    else:
        card = (pad, int(h * 0.12), w - pad, int(fy * h) - pad // 2)
    draw.rounded_rectangle(card, radius=radius, fill=(255, 255, 255))
    bar_w = max(10, int(min(w, h) * 0.014))
    inner_left = card[0] + pad // 2
    draw.rounded_rectangle(
        [inner_left, card[1] + pad // 2, inner_left + bar_w, card[3] - pad // 2], radius=bar_w // 2, fill=_hex(spec.coral)
    )
    text_left = inner_left + bar_w + pad // 2
    max_text_w = card[2] - text_left - pad // 2
    max_text_h = card[3] - card[1] - pad
    size = int(min(w, h) * 0.12)
    font = _load_font(font_mod, size)
    lines = _wrap(draw, spec.title, font, max_text_w)
    while size > 18 and (len(lines) * size * 1.15 > max_text_h or any(draw.textlength(l, font=font) > max_text_w for l in lines)):
        size -= 4
        font = _load_font(font_mod, size)
        lines = _wrap(draw, spec.title, font, max_text_w)
    block_h = len(lines) * size * 1.15
    y = card[1] + (card[3] - card[1] - block_h) / 2
    for line in lines:
        draw.text((text_left, y), line, font=font, fill=_hex(spec.ink))
        y += size * 1.15

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, "PNG")
    return ThumbnailResult(
        spec=spec, png_path=str(out_path), rendered=True, mode="local", provider="pillow",
        detail="Drawn with Pillow" + (" using the camera frame." if frame_used else ". Face area left as an outline."),
    )
