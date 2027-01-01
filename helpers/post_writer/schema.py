from __future__ import annotations

from pydantic import BaseModel, Field


class OutputSchema(BaseModel):
    helper: str = "post_writer"
    blocks: list[str] = Field(default_factory=list)
    summary: str = ""
    confidence: float = Field(ge=0.0, le=1.0, default=0.5)
    confidence_reasons: list[str] = Field(default_factory=list)
