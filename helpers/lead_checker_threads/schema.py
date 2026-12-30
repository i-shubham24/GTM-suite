from __future__ import annotations
from pydantic import BaseModel, Field

class OutputSchema(BaseModel):
    score: int = Field(ge=1, le=10)
    category: str
    matched_service: str = "none"
    region: str = "global"
    reasons: list[str] = Field(default_factory=list)
    tier_signals: list[str] = Field(default_factory=list)
    red_flags: list[str] = Field(default_factory=list)
    confidence: float = Field(ge=0.0, le=1.0, default=0.5)
    confidence_reasons: list[str] = Field(default_factory=list)
