from __future__ import annotations
from typing import Any, Literal
from pydantic import BaseModel, Field

class OutputSchema(BaseModel):
    bid_number: str
    score: int = Field(ge=1, le=10)
    decision: Literal["bid", "skip"]
    checks: list[dict[str, Any]] = Field(default_factory=list)
    deadline: str = ""
