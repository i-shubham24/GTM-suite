"""Tests for weekly content planner, trending topic discovery, and competitor suggestions."""

from __future__ import annotations

from collections.abc import Generator

import pytest
from ct_helpers import CID
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from core.db.connection import get_db
from dashboard.api.routes.content_v2 import router
from pillars.communities.communities.search import SearchBackend, SearchHit
from pillars.content.studio import topics as top


@pytest.fixture()
def client(db: Session) -> Generator[TestClient, None, None]:
    app = FastAPI()
    app.include_router(router)

    def _db() -> Generator[Session, None, None]:
        yield db

    app.dependency_overrides[get_db] = _db
    with TestClient(app) as c:
        yield c


def test_weekly_plan_generate_and_fetch_routes(client: TestClient) -> None:
    q = f"?client_id={CID}"

    empty = client.get(f"/api/content/weekly-plan{q}")
    assert empty.status_code == 200
    assert empty.json()["items"] == []

    created = client.post(
        f"/api/content/weekly-plan{q}",
        json={"focus": "Shopify checkout speed sprints", "platforms": ["x", "linkedin", "instagram", "facebook", "youtube"]},
    )
    assert created.status_code == 200
    body = created.json()
    assert len(body["items"]) == 7
    assert body["items"][0]["day"] == "Monday"
    assert all(it["caption"] and it["image_prompt"] and it["video_prompt"] for it in body["items"])

    fetched = client.get(f"/api/content/weekly-plan{q}")
    assert fetched.status_code == 200
    assert fetched.json()["id"] == body["id"]
    assert len(fetched.json()["items"]) == 7


def test_trending_topics_discovery_route_practice_and_mocked_real(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    q = f"?client_id={CID}"

    # Practice fallback
    res = client.post(f"/api/content/topics/trending{q}", json={"niche": "shopify speed", "limit": 3})
    assert res.status_code == 200
    data = res.json()
    assert data["mode"] == "practice"
    assert data["added_count"] >= 1
    assert len(data["topics"]) >= data["added_count"]

    # Mocked real Tavily search
    monkeypatch.setattr(
        "pillars.communities.communities.search.resolve_backend",
        lambda db, cid: SearchBackend(mode="real", tavily_key="tvly-test", detail="Tavily"),
    )
    monkeypatch.setattr(
        "pillars.communities.communities.search.search_real",
        lambda backend, query, limit=10, now=None: (
            [
                SearchHit(
                    url="https://www.linkedin.com/posts/example-founder-freelance",
                    title="Why startups struggle scaling freelance engineering teams in 2026 - Blog",
                    snippet="Managing five unvetted contractors takes more time than shipping.",
                    published_at=None,
                    origin="live",
                    engine="tavily",
                )
            ],
            [],
        ),
    )
    res_real = client.post(f"/api/content/topics/trending{q}", json={"niche": "freelance engineering", "limit": 4})
    assert res_real.status_code == 200
    real_data = res_real.json()
    assert real_data["mode"] == "real"
    assert real_data["added_count"] == 1
    assert real_data["added"][0]["origin"] == "live"
    assert "freelance engineering" in real_data["added"][0]["topic"].lower()


def test_suggest_competitors_route_practice_and_mocked_real(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    q = f"?client_id={CID}"

    # Practice fallback returns sample YouTube channels
    res = client.post(f"/api/content/competitors/suggest{q}", json={"platform": "youtube", "topic": "shopify", "limit": 3})
    assert res.status_code == 200
    assert res.json()["mode"] == "practice"
    assert len(res.json()["suggestions"]) >= 1

    # Mocked real discovery extracts @handle cleanly
    monkeypatch.setattr(
        "pillars.communities.communities.search.resolve_backend",
        lambda db, cid: SearchBackend(mode="real", tavily_key="tvly-test", detail="Tavily"),
    )
    monkeypatch.setattr(
        "pillars.communities.communities.search.search_real",
        lambda backend, query, limit=10, now=None: (
            [
                SearchHit(
                    url="https://www.youtube.com/@GrowthOperator",
                    title="GrowthOperator - YouTube",
                    snippet="Weekly agency breakdowns",
                    published_at=None,
                    origin="live",
                    engine="tavily",
                )
            ],
            [],
        ),
    )
    res_real = client.post(f"/api/content/competitors/suggest{q}", json={"platform": "youtube", "topic": "agency growth", "limit": 3})
    assert res_real.status_code == 200
    assert res_real.json()["mode"] == "real"
    assert res_real.json()["suggestions"][0]["profile_handle"] == "@GrowthOperator"
