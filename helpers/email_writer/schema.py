from __future__ import annotations
from pydantic import BaseModel, Field

class OutputSchema(BaseModel):
    subject: str = Field(min_length=3)
    body_text: str = Field(min_length=20)
    word_count: int = Field(ge=1, le=130)
    has_opt_out: bool = True
