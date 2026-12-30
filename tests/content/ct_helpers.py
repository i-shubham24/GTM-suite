"""Helpers shared by Content tests (unique module name; imported as `from ct_helpers import ...`)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session

from core.connectors.base import ConnectorHealth, ConnectorSendResult

CID = "humble_solutions"
OTHER = "assignxperts"


def future(hours: int = 24) -> str:
    return (datetime.now(UTC) + timedelta(hours=hours)).isoformat()


class FakePostiz:
    """Records every send; returns a scripted result per call (default: confirmed with URL)."""

    service = "postiz"

    def __init__(self, results: list[ConnectorSendResult] | None = None) -> None:
        self.calls: list[dict[str, Any]] = []
        self.results = list(results or [])

    def health(self) -> ConnectorHealth:
        return ConnectorHealth(service="postiz", display_name="Postiz", category="delivery", mode="real", healthy=True, status="healthy")

    def send(self, *, client_id: str, payload: dict[str, Any]) -> ConnectorSendResult:
        self.calls.append(payload)
        if self.results:
            return self.results.pop(0)
        n = len(self.calls)
        return ConnectorSendResult(service="postiz", send_mode="api", confirmed=True, external_id=f"pz{n}", live_url=f"https://www.linkedin.com/feed/update/urn:li:share:{n}")


def use_postiz(monkeypatch: Any, fake: FakePostiz) -> None:
    from pillar2_content.studio import composer

    monkeypatch.setattr(composer, "resolve_connector", lambda db, cid, service: fake)


def account(db: Session, platform: str = "linkedin", cid: str = CID, handle: str = "@humble") -> int:
    from pillar2_content.studio.composer import add_account

    return add_account(db, cid, {"platform": platform, "handle": handle, "label": f"{platform} main"}).id


def topic(db: Session, cid: str = CID) -> Any:
    from pillar2_content.studio.topics import list_topics, rank_topics

    rank_topics(db, cid, prefer_real=False)
    return list_topics(db, cid)[0]


def draft_for(db: Session, account_ids: list[int], text: str = "Root cause first, then a checklist so the fix stays fixed.", cid: str = CID, **extra: Any) -> Any:
    from pillar2_content.studio.composer import save_draft

    return save_draft(db, cid, {"account_ids": account_ids, "text": text, "scheduled_for": future(), **extra})
