"""Real connectors for the Jobs pillar's no-scraping sources: public job boards and the approved Upwork API.

Both only READ job posts. Nothing here bids, applies or edits a profile: proposals are always submitted
by a person on the platform. The job-fetching and normalising code lives in
``pillars.jobs.jobs_flow.feeds``; these classes hold the credentials and the live health checks that the
Connections screen runs.
"""

from __future__ import annotations

from typing import Any

from core.connectors.base import BaseConnector, ConnectorFetchResult, ConnectorHealth, ConnectorSendResult
from core.connectors.live_health import not_configured, probe

REMOTIVE_URL = "https://remotive.com/api/remote-jobs"
HN_SEARCH_URL = "https://hn.algolia.com/api/v1/search_by_date"
UPWORK_GRAPHQL_URL = "https://api.upwork.com/graphql"


class JobBoardsRealConnector(BaseConnector):
    """Remotive + Hacker News "Who is hiring": free public feeds, no account or key."""

    service = "job_boards"
    display_name = "Public job boards (Remotive, HN)"
    category = "discovery"

    def health(self) -> ConnectorHealth:
        remotive = probe(
            service=self.service, display_name="Remotive", category=self.category, env_vars=[],
            method="GET", url=REMOTIVE_URL, params={"limit": 1},
            success_detail="Remotive answered.",
        )
        hn = probe(
            service=self.service, display_name="HN Who is hiring", category=self.category, env_vars=[],
            method="GET", url=HN_SEARCH_URL, params={"tags": "story,author_whoishiring", "hitsPerPage": 1},
            success_detail="HN answered.",
        )
        ok = [name for name, h in (("Remotive", remotive), ("HN Who is hiring", hn)) if h.healthy]
        bad = [h.detail for h in (remotive, hn) if not h.healthy]
        if ok:
            detail = f"Live test passed for {', '.join(ok)} (no key needed)."
            if bad:
                detail += " Not reachable: " + " ".join(bad)
            return ConnectorHealth(service=self.service, display_name=self.display_name, category=self.category, mode="real",
                                   healthy=True, status="healthy", detail=detail, requires_env_vars=[])
        return ConnectorHealth(service=self.service, display_name=self.display_name, category=self.category, mode="real",
                               healthy=False, status="error", detail=" ".join(bad) or "Job boards not reachable.", requires_env_vars=[])

    def fetch(self, *, client_id: str, params: dict[str, Any] | None = None) -> ConnectorFetchResult:  # noqa: ARG002
        from pillars.jobs.jobs_flow.feeds import fetch_hn_live, fetch_remotive_live

        p = params or {}
        warnings: list[str] = []
        items: list[dict[str, Any]] = []
        for name, fn in (("Remotive", fetch_remotive_live), ("HN", fetch_hn_live)):
            try:
                items += fn(list(p.get("queries") or []), int(p.get("limit", 30)))
            except Exception as exc:  # noqa: BLE001
                warnings.append(f"{name} failed: {str(exc)[:120]}")
        return ConnectorFetchResult(service=self.service, origin="live", items=items, warnings=warnings, raw_count=len(items))

    def send(self, *, client_id: str, payload: dict[str, Any]) -> ConnectorSendResult:  # noqa: ARG002
        return ConnectorSendResult(service=self.service, send_mode="manual", confirmed=False,
                                   detail="Job boards are read-only here; apply on the board yourself.")


class UpworkApiRealConnector(BaseConnector):
    """Upwork's official GraphQL API. Needs an approved API key and an OAuth2 access token.

    Job search only. Upwork's API terms do not allow automated proposals, and this app never sends one.
    """

    service = "upwork_api"
    display_name = "Upwork API (GraphQL, approved key)"
    category = "discovery"
    env_vars = ["UPWORK_API_ACCESS_TOKEN"]

    def __init__(self, access_token: str = "") -> None:
        self.token = (access_token or "").strip()

    def headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"}

    def health(self) -> ConnectorHealth:
        if not self.token:
            return not_configured(
                self.service, self.display_name, self.category, self.env_vars,
                "No Upwork API token yet. Apply for API access on Upwork, then paste the OAuth2 access token. "
                "Until then Upwork jobs come from saved-search alert emails.",
            )

        def _ok(resp: Any) -> bool:
            if resp.status_code >= 300:
                return False
            try:
                body = resp.json()
            except ValueError:
                return False
            return not body.get("errors") and bool((body.get("data") or {}).get("user"))

        return probe(
            service=self.service, display_name=self.display_name, category=self.category, env_vars=self.env_vars,
            method="POST", url=UPWORK_GRAPHQL_URL, headers=self.headers(), json_body={"query": "query { user { id } }"},
            ok=_ok, success_detail="Upwork API token verified with a live call (job search only; bids stay manual).",
        )

    def fetch(self, *, client_id: str, params: dict[str, Any] | None = None) -> ConnectorFetchResult:  # noqa: ARG002
        from pillars.jobs.jobs_flow.feeds import fetch_upwork_api_live

        p = params or {}
        warnings: list[str] = []
        items: list[dict[str, Any]] = []
        for q in list(p.get("queries") or []):
            try:
                items += fetch_upwork_api_live(self.token, q, int(p.get("limit", 20)))
            except Exception as exc:  # noqa: BLE001
                warnings.append(f"Upwork API search failed for '{q}': {str(exc)[:120]}")
        return ConnectorFetchResult(service=self.service, origin="live", items=items, warnings=warnings, raw_count=len(items))

    def send(self, *, client_id: str, payload: dict[str, Any]) -> ConnectorSendResult:  # noqa: ARG002
        return ConnectorSendResult(service=self.service, send_mode="manual", confirmed=False,
                                   detail="Copy the proposal from the Inbox and submit it on Upwork yourself.")
