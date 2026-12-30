from __future__ import annotations
from typing import Any, Literal
from pydantic import BaseModel, Field

class OutputSchema(BaseModel):
    bid_number: str
    score: int = Field(ge=1, le=10)
    decision: Literal["bid", "skip"]
    checks: list[dict[str, Any]] = Field(default_factory=list)
    deadline: str = ""
    confidence: float = Field(ge=0.0, le=1.0, default=0.5)
    confidence_reasons: list[str] = Field(default_factory=list)
