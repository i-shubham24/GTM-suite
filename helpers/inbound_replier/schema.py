from __future__ import annotations
from pydantic import BaseModel, Field

class OutputSchema(BaseModel):
    reply_text: str = Field(min_length=15)
    word_count: int = Field(ge=1, le=130)
    handoff_to_human: bool = False
    quoted_price: bool = False
    booked_confirmed: bool = False
