from __future__ import annotations
from typing import Any
from pydantic import BaseModel, Field

class OutputSchema(BaseModel):
    helper: str = ""
    summary: str = ""
    score: int = Field(ge=0, le=10, default=5)
    items: list[dict[str, Any]] = Field(default_factory=list)
    raw_input_echo: str = ""
    confidence: float = Field(ge=0.0, le=1.0, default=0.5)
    confidence_reasons: list[str] = Field(default_factory=list)
