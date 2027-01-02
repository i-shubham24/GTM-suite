"""Route tests: a FastAPI app with ONLY the jobs router, on the isolated test database."""

from __future__ import annotations

from collections.abc import Generator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from jobs_helpers import CID, UPWORK_FIVERR, alert_messages
from sqlalchemy.orm import Session

from core.db.connection import get_db
from dashboard.api.routes.jobs_v2 import router


@pytest.fixture()
def client(db: Session) -> Generator[TestClient, None, None]:
    app = FastAPI()
    app.include_router(router)

    def _db() -> Generator[Session, None, None]:
        yield db

    app.dependency_overrides[get_db] = _db
    with TestClient(app) as c:
        yield c


def q(cid: str = CID) -> str:
    return f"?client_id={cid}"


def test_client_required(client: TestClient) -> None:
    assert client.get("/api/jobs/overview").status_code == 400
    assert client.get("/api/jobs/overview?client_id=nope").status_code == 404
    body = client.get(f"/api/jobs/overview{q()}").json()
    assert body["controls"]["submitting"] == "manual" and body["sources"]["freelancer"]["mode"] == "practice"


def test_full_flow_over_http(client: TestClient) -> None:
    run = client.post(f"/api/jobs/scan{q()}", json={}).json()
    assert run["status"] == "completed" and run["counts"]["qualified"] >= 1
    assert client.post(f"/api/jobs/alerts/ingest{q()}", json={"messages": alert_messages(UPWORK_FIVERR)}).json()["counts"]["new_finds"] == 4
    jobs = client.get(f"/api/jobs/list{q()}&min_score=7").json()["jobs"]
    assert jobs and all(j["score"] >= 7 for j in jobs)
    assert any(j["platform_label"] == "Upwork" and j["origin"] == "live" for j in jobs)
    props = client.get(f"/api/jobs/proposals{q()}").json()["proposals"]
    p = props[0]
    assert p["word_count"] <= 180 and p["send_mode"] == "not_sent"
    assert client.post(f"/api/jobs/proposals/{p['inbox_id']}/approve{q()}").status_code == 200
    copy = client.get(f"/api/jobs/proposals/{p['inbox_id']}/copy{q()}").json()
    assert copy["send_mode"] == "manual"
    bad = client.post(f"/api/jobs/proposals/{p['inbox_id']}/submitted{q()}", json={"proposal_url": "nope"})
    assert bad.status_code == 400
    ok = client.post(f"/api/jobs/proposals/{p['inbox_id']}/submitted{q()}", json={"proposal_url": "https://www.upwork.com/ab/proposals/1"}).json()
    assert ok["send_mode"] == "manual"
    st = client.post(f"/api/jobs/tracking/{p['opportunity_id']}/status{q()}", json={"status": "hired", "won_value": 500}).json()
    assert st["workflow_status"] == "won" and st["review_task_id"]
    tr = client.get(f"/api/jobs/tracking{q()}").json()
    assert tr["win_rates"]["total"]["hired"] == 1
    met = client.get(f"/api/jobs/metrics{q()}").json()
    assert met["win_rates"]["total"]["hired"] == 1 and met["funnel"]["found"] >= 1
    assert client.post(f"/api/jobs/alerts/practice{q()}").json()["status"] == "completed"
    prof = client.post(f"/api/jobs/profiles/linkedin_page/draft{q()}", json={}).json()
    assert prof["counts"]["tagline"] <= 120
    assert client.post(f"/api/jobs/profiles/linkedin_page/approve{q()}").json()["status"] == "approved"
    from pillars.jobs.jobs_flow.profiles import PLATFORM_SPECS

    assert client.post(f"/api/jobs/profiles/health-tasks{q()}").json()["created"] == len(PLATFORM_SPECS)
    assert len(client.get(f"/api/jobs/tasks{q()}").json()["tasks"]) >= len(PLATFORM_SPECS) + 1
    assert client.get(f"/api/jobs/proposals{q('assignxperts')}").json()["proposals"] == []


def test_ingest_raw_eml_and_pull_gmail_routes(client: TestClient) -> None:
    from pathlib import Path

    eml_path = Path(__file__).resolve().parents[1] / "integrations" / "fixtures" / "emails" / "fiverr_brief.eml"
    res = client.post(f"/api/jobs/alerts/ingest{q()}", json={"raw_emls": [eml_path.read_text(encoding="utf-8")]}).json()
    assert res["status"] == "completed" and res["counts"]["new_finds"] == 1
    pulled = client.post(f"/api/jobs/alerts/pull-gmail{q()}").json()
    assert pulled["status"] == "completed" and pulled["counts"]["parsed_jobs"] == 0
