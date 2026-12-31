"""Loader for lean domain-specific markdown skills under `resources/skills/`."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from core.config import BASE_DIR

SKILLS_DIR = BASE_DIR / "resources" / "skills"


@lru_cache
def load_skill(skill_name: str) -> str:
    """Load a custom markdown skill prompt from `resources/skills/<skill_name>.md`."""
    clean = skill_name.strip().removesuffix(".md")
    path = SKILLS_DIR / f"{clean}.md"
    if not path.exists():
        return ""
    return path.read_text(encoding="utf-8").strip()
