from __future__ import annotations
from typing import Literal
from pydantic import BaseModel, Field

class OutputSchema(BaseModel):
    category: Literal["interested", "later", "not_interested", "unsubscribe", "out_of_office"]
    suppress_immediately: bool = False
    confidence: float = Field(ge=0.0, le=1.0, default=0.9)
    confidence_reasons: list[str] = Field(default_factory=list)
