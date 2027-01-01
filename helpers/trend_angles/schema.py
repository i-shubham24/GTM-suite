from __future__ import annotations

from pydantic import BaseModel, Field


class TrendAngleItem(BaseModel):
    topic: str = ""
    why_now: str = ""
    source_index: int = Field(default=0, ge=0)
    platform: str = "linkedin"


class OutputSchema(BaseModel):
    helper: str = "trend_angles"
    items: list[TrendAngleItem] = Field(default_factory=list)
    summary: str = ""
    confidence: float = Field(ge=0.0, le=1.0, default=0.5)
    confidence_reasons: list[str] = Field(default_factory=list)
