"""Standard Connector interface shared by real integrations and practice stand-ins."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Literal

from pydantic import BaseModel, Field

ConnectorMode = Literal["real", "practice"]


class ConnectorHealth(BaseModel):
    service: str
    display_name: str
    category: str
    mode: ConnectorMode = "practice"
    healthy: bool = True
    status: str = "practice"  # healthy | practice | missing_key | error
    detail: str = ""
    requires_env_vars: list[str] = Field(default_factory=list)


class ConnectorFetchResult(BaseModel):
    service: str
    origin: Literal["live", "sample", "manual", "import"] = "sample"
    items: list[dict[str, Any]] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    raw_count: int = 0


class ConnectorSendResult(BaseModel):
    service: str
    send_mode: Literal["api", "manual", "practice", "not_sent"] = "practice"
    confirmed: bool = False
    external_id: str = ""
    live_url: str = ""
    detail: str = ""
    error: str = ""


class BaseConnector(ABC):
    """Contract that every real and practice connector implements."""

    service: str = "base"
    display_name: str = "Base Connector"
    category: str = "connector"

    @abstractmethod
    def health(self) -> ConnectorHealth:
        """Check availability and configuration health."""

    @abstractmethod
    def fetch(self, *, client_id: str, params: dict[str, Any] | None = None) -> ConnectorFetchResult:
        """Fetch raw items from source or recorded fixture."""

    @abstractmethod
    def send(self, *, client_id: str, payload: dict[str, Any]) -> ConnectorSendResult:
        """Dispatch an approved item or record a practice send."""
