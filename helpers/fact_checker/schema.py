from __future__ import annotations
from pydantic import BaseModel, Field

class OutputSchema(BaseModel):
    passed: bool
    unverified_claims: list[str] = Field(default_factory=list)
