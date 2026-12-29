"""Practice stand-in connectors enforcing client fixture isolation and zero false sent statuses."""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any

from core.connectors.base import (
    BaseConnector,
    ConnectorFetchResult,
    ConnectorHealth,
    ConnectorSendResult,
)

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"

SERVICE_TO_FIXTURE: dict[str, str] = {
    "upwork": "jobs.jsonl",
    "freelancer": "jobs.jsonl",
    "job_board": "jobs.jsonl",
    "search_api": "threads.jsonl",
    "youtube": "youtube_channels.json",
    "apollo": "apollo_leads.jsonl",
    "email_verifier": "apollo_leads.jsonl",
    "gem_apify": "gem_tenders.jsonl",
    "places": "local_shops.jsonl",
    "inbound": "inbound_messages.jsonl",
}


def load_fixture_records(filename: str) -> list[dict[str, Any]]:
    path = FIXTURES_DIR / filename
    if not path.exists():
        return []
    if path.suffix == ".json":
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else data.get("items", [])
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        clean = line.strip()
        if clean:
            rows.append(json.loads(clean))
    return rows


class PracticeConnector(BaseConnector):
    """Generic Practice stand-in for any catalog service with strict client fixture isolation."""

    def __init__(self, service: str, display_name: str = "", category: str = "connector") -> None:
        self.service = service
        self.display_name = display_name or service
        self.category = category

    def health(self) -> ConnectorHealth:
        fixture = SERVICE_TO_FIXTURE.get(self.service, "")
        has_fixture = bool(fixture and (FIXTURES_DIR / fixture).exists())
        return ConnectorHealth(
            service=self.service,
            display_name=self.display_name,
            category=self.category,
            mode="practice",
            healthy=True,
            status="practice",
            detail=f"Practice stand-in active ({fixture})." if has_fixture else "Practice stand-in active (log mode).",
            requires_env_vars=[],
        )

    def fetch(self, *, client_id: str, params: dict[str, Any] | None = None) -> ConnectorFetchResult:
        fixture = SERVICE_TO_FIXTURE.get(self.service)
        if not fixture:
            return ConnectorFetchResult(
                service=self.service,
                origin="sample",
                items=[],
                warnings=[f"No recorded fixture mapped for {self.service}"],
                raw_count=0,
            )

        all_rows = load_fixture_records(fixture)
        # Rule 9: Strictly isolate fixtures per client (never send AssignX items to Humble Solutions or vice versa)
        rows = [
            r
            for r in all_rows
            if r.get("target_client") in (client_id, "both", None)
        ]

        p = params or {}
        if self.service in ("upwork", "freelancer", "job_board"):
            matched = [r for r in rows if r.get("platform", self.service) == self.service]
            if matched:
                rows = matched

        query = str(p.get("query", "")).strip().lower()
        if query:
            matched_q = [
                r
                for r in rows
                if query in str(r.get("title", "")).lower()
                or query in str(r.get("body", "")).lower()
                or query in str(r.get("company_name", "")).lower()
                or query in str(r.get("department", "")).lower()
            ]
            if matched_q:
                rows = matched_q

        limit = int(p.get("limit", 25))
        sliced = rows[:limit]
        return ConnectorFetchResult(
            service=self.service,
            origin="sample",
            items=sliced,
            warnings=[f"Practice mode: returning {len(sliced)} sample item(s) scoped to {client_id}."],
            raw_count=len(rows),
        )

    def send(self, *, client_id: str, payload: dict[str, Any]) -> ConnectorSendResult:
        sim_id = f"practice-{self.service}-{uuid.uuid4().hex[:10]}"
        return ConnectorSendResult(
            service=self.service,
            send_mode="practice",
            confirmed=False,
            external_id=sim_id,
            live_url="",
            detail=f"Practice send logged for {client_id}; not sent to live {self.service}.",
            error="",
        )
