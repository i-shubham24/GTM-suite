"""Design guard rails for the dashboard UI kit.

1. Dark mode colours are frozen: the ``html.dark { ... }`` block in globals.css must match
   the saved snapshot in ``dashboard/web/src/styles/dark-tokens.snapshot.css``.
2. ``theme-light.css`` may only ADD light helper variables under ``:root``.
3. Shared UI kit components never hard-code colours inside ``dark:`` variants.
4. No borrowed brand names or em dashes in UI copy.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
WEB_SRC = ROOT / "dashboard" / "web" / "src"
GLOBALS = WEB_SRC / "app" / "globals.css"
SNAPSHOT = WEB_SRC / "styles" / "dark-tokens.snapshot.css"
THEME_LIGHT = WEB_SRC / "styles" / "theme-light.css"
UI_DIR = WEB_SRC / "components" / "ui"
UI_KIT_PAGE = WEB_SRC / "app" / "ui-kit" / "page.tsx"

# Matches the token block only ("html.dark {"), not rules like "html.dark .glass-shell {".
DARK_BLOCK_RE = re.compile(r"html\.dark\s*\{[^{}]*\}", re.MULTILINE)
COMMENT_RE = re.compile(r"/\*.*?\*/", re.DOTALL)


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _strip_comments(css: str) -> str:
    return COMMENT_RE.sub("", css)


def _normalise(block: str) -> str:
    return re.sub(r"\s+", " ", block).strip()


def _dark_block(css: str, source: Path) -> str:
    blocks = DARK_BLOCK_RE.findall(_strip_comments(css))
    assert len(blocks) == 1, f"expected exactly one 'html.dark {{ ... }}' token block in {source}, found {len(blocks)}"
    return _normalise(blocks[0])


def _ui_sources() -> list[Path]:
    files = sorted(UI_DIR.glob("*.ts")) + sorted(UI_DIR.glob("*.tsx"))
    assert files, f"no UI kit sources found in {UI_DIR}"
    return files


def test_dark_tokens_match_snapshot() -> None:
    current = _dark_block(_read(GLOBALS), GLOBALS)
    frozen = _dark_block(_read(SNAPSHOT), SNAPSHOT)
    assert current == frozen, (
        "Dark mode colours are frozen. The html.dark block in globals.css changed.\n"
        f"snapshot: {frozen}\ncurrent:  {current}"
    )


@pytest.mark.parametrize(
    "token",
    [
        "--gtm-glass: rgba(20, 20, 22, 0.94);",
        "--gtm-glass-strong: rgba(28, 28, 31, 0.96);",
        "--gtm-border: rgba(255, 255, 255, 0.085);",
        "--gtm-hairline: rgba(255, 255, 255, 0.07);",
        "--gtm-ink: #f4f4f5;",
        "--gtm-muted: #9a9aa2;",
        "--gtm-obsidian: #fafafa;",
        "--color-slate-950: #0c0c0e;",
        "--color-slate-50: #fafafa;",
    ],
)
def test_snapshot_holds_documented_dark_values(token: str) -> None:
    assert token in _normalise(_read(SNAPSHOT))


def test_theme_light_only_adds_root_helpers() -> None:
    css = _strip_comments(_read(THEME_LIGHT))
    assert "dark" not in css.lower(), "theme-light.css must not touch dark mode"

    selectors = [s.strip() for s in re.findall(r"([^{}]+)\{", css)]
    assert selectors == [":root"], f"theme-light.css may only contain a :root block, found {selectors}"

    globals_root = re.search(r":root\s*\{([^}]*)\}", _strip_comments(_read(GLOBALS)))
    assert globals_root, "globals.css :root block not found"
    existing = set(re.findall(r"(--[\w-]+)\s*:", globals_root.group(1)))
    declared = re.findall(r"(--[\w-]+)\s*:", css)
    assert declared, "theme-light.css declares no helper variables"
    redefined = sorted(existing.intersection(declared))
    assert not redefined, f"theme-light.css must not redefine existing tokens: {redefined}"
    assert all(name.startswith("--gtm-") for name in declared)


def test_ui_kit_never_hardcodes_dark_colours() -> None:
    bad = re.compile(r"dark:[^\s\"'`]*(#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(|oklch\()")
    offenders = []
    for path in _ui_sources() + [UI_KIT_PAGE]:
        for lineno, line in enumerate(_read(path).splitlines(), start=1):
            if bad.search(line):
                offenders.append(f"{path.relative_to(ROOT)}:{lineno}: {line.strip()}")
    assert not offenders, "Use existing tokens in dark mode, not new colours:\n" + "\n".join(offenders)


def test_ui_kit_uses_tokens_not_hex_colours() -> None:
    hex_re = re.compile(r"#[0-9a-fA-F]{6}\b|#[0-9a-fA-F]{3}\b")
    offenders = []
    for path in _ui_sources():
        for lineno, line in enumerate(_read(path).splitlines(), start=1):
            if hex_re.search(line):
                offenders.append(f"{path.relative_to(ROOT)}:{lineno}: {line.strip()}")
    assert not offenders, "UI kit should read colours from var(--gtm-...) tokens:\n" + "\n".join(offenders)


def test_ui_copy_has_no_borrowed_brands_or_em_dashes() -> None:
    files = _ui_sources() + [UI_KIT_PAGE, THEME_LIGHT, UI_DIR / "ui-kit.css"]
    for path in files:
        text = _read(path)
        assert not re.search(r"sugar\s*crm|pastis", text, re.IGNORECASE), f"brand name found in {path}"
        assert "\u2014" not in text, f"em dash found in {path}"


def test_ui_kit_motion_respects_reduced_motion() -> None:
    css = _read(UI_DIR / "ui-kit.css")
    assert "prefers-reduced-motion: reduce" in css
    for ms in re.findall(r"(\d+)ms", css):
        assert int(ms) <= 300, f"motion longer than 300ms in ui-kit.css: {ms}ms"
    light = _read(THEME_LIGHT)
    for ms in re.findall(r"(\d+)ms", light):
        assert int(ms) <= 300, f"motion token longer than 300ms: {ms}ms"
