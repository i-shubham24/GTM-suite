from __future__ import annotations

from pydantic import BaseModel, Field


class PlanDayItem(BaseModel):
    day: str = ""
    platform: str = ""
    format: str = ""
    topic: str = ""
    hook: str = ""
    caption: str = ""
    image_prompt: str = ""
    video_prompt: str = ""


class OutputSchema(BaseModel):
    helper: str = "weekly_planner"
    theme: str = ""
    items: list[PlanDayItem] = Field(default_factory=list)
    summary: str = ""
    confidence: float = Field(ge=0.0, le=1.0, default=0.5)
    confidence_reasons: list[str] = Field(default_factory=list)
