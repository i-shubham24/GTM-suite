from __future__ import annotations
from pydantic import BaseModel, Field

class OutputSchema(BaseModel):
    reply_text: str = Field(min_length=15)
    includes_link: bool = False
    tone: str = "helpful_diagnostic"
