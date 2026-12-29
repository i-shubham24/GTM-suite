from __future__ import annotations
from typing import Any
from pydantic import BaseModel, Field

class OutputSchema(BaseModel):
    hook_scores: list[dict[str, Any]] = Field(default_factory=list)
    best_hook: str = ""
