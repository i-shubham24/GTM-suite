from __future__ import annotations
from pydantic import BaseModel, Field

class OutputSchema(BaseModel):
    reply_text: str = Field(min_length=15)
    includes_link: bool = False
    tone: str = "helpful_diagnostic"
    confidence: float = Field(ge=0.0, le=1.0, default=0.5)
    confidence_reasons: list[str] = Field(default_factory=list)
    facts_used: list[str] = Field(default_factory=list)
