from __future__ import annotations
from pydantic import BaseModel, Field

class OutputSchema(BaseModel):
    proposal_text: str = Field(min_length=20)
    word_count: int = Field(ge=1, le=200)
    includes_amc_upsell: bool = True
