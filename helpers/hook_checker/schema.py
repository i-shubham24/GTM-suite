from __future__ import annotations
from typing import Any
from pydantic import BaseModel, Field

class OutputSchema(BaseModel):
    hook_scores: list[dict[str, Any]] = Field(default_factory=list)
    best_hook: str = ""
    confidence: float = Field(ge=0.0, le=1.0, default=0.5)
    confidence_reasons: list[str] = Field(default_factory=list)
