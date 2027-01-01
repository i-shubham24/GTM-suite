from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class ScriptBeatItem(BaseModel):
    model_config = ConfigDict(extra="allow")
    t: str = ""
    beat: str = ""
    on_screen: str = ""


class OutputSchema(BaseModel):
    helper: str = "script_writer"
    summary: str = ""
    score: int = Field(ge=0, le=10, default=7)
    hooks: list[str] = Field(default_factory=list)
    items: list[ScriptBeatItem] = Field(default_factory=list)
    raw_input_echo: str = ""
    confidence: float = Field(ge=0.0, le=1.0, default=0.5)
    confidence_reasons: list[str] = Field(default_factory=list)
