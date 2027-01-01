from __future__ import annotations

from pydantic import BaseModel, Field


class HookScoreItem(BaseModel):
    hook: str
    score: int = Field(ge=1, le=10)
    reason: str = ""


class OutputSchema(BaseModel):
    hook_scores: list[HookScoreItem] = Field(default_factory=list)
    best_hook: str = ""
    confidence: float = Field(ge=0.0, le=1.0, default=0.5)
    confidence_reasons: list[str] = Field(default_factory=list)
