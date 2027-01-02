"""Finder: practice search, dedupe, freshness, honest labels, daily budget cap, real mode with mocked HTTP."""

from __future__ import annotations

from typing import Any

import pytest
from cq_helpers import CID, OTHER, make_watchlist
from sqlalchemy.orm import Session

from core.db.models import AlertRecord, FindRecord, InboxItemRecord, OpportunityRecord
from pillars.communities.communities import search as search_mod
from pillars.communities.communities.finder import budget_status, run_finder
from pillars.communities.communities.watchlists import create_target, update_settings


def _finds(db: Session, cid: str = CID) -> list[FindRecord]:
    return db.query(FindRecord).filter_by(client_id=cid, pillar="communities").all()


def test_no_watchlists_says_what_to_set_up(db: Session) -> None:
    res = run_finder(db, CID, prefer_real_ai=False)
    assert res["status"] == "skipped"
    assert "watchlist" in res["warnings"][0].lower()


def test_practice_run_dedupes_labels_and_drafts(db: Session) -> None:
    make_watchlist(db, keywords=["shopify checkout"], phrase_variants=False)
    create_target(db, CID, {"platform": "reddit", "name": "shopify"})
    res = run_finder(db, CID, prefer_real_ai=False)
    assert res["mode"] == "practice"
    assert any("Practice mode" in w for w in res["warnings"])
    finds = _finds(db)
    keys = [f.external_id for f in finds]
    assert keys.count("reddit:1h8x2k") == 1  # www + old.reddit copies collapsed
    assert res["counts"]["duplicates"] >= 1
    f = next(f for f in finds if f.external_id == "reddit:1h8x2k")
    assert f.platform == "reddit" and f.origin == "sample" and f.url == "https://reddit.com/r/shopify/comments/1h8x2k/"
    assert f.raw_json["community"] == "r/shopify"
    opp = db.query(OpportunityRecord).filter_by(find_id=f.id).one()
    assert opp.score >= 8 and opp.status == "in_inbox"
    item = db.query(InboxItemRecord).filter_by(opportunity_id=opp.id).one()
    assert item.automation_level == "L1" and item.decision == "pending" and item.send_mode == "not_sent"
    # Second run: nothing new (dedupe against stored finds).
    res2 = run_finder(db, CID, prefer_real_ai=False)
    assert res2["counts"]["new_finds"] == 0


def test_freshness_window_skips_old_threads(db: Session) -> None:
    make_watchlist(db, keywords=["rebuild website"], phrase_variants=False)
    create_target(db, CID, {"platform": "reddit", "name": "Entrepreneur"})
    res = run_finder(db, CID, prefer_real_ai=False)
    assert res["counts"]["too_old"] == 1
    assert not [f for f in _finds(db) if f.external_id == "reddit:1ff6a6"]


def test_hn_and_news_keep_honest_labels(db: Session) -> None:
    make_watchlist(db, keywords=["website maintenance", "shopify"], phrase_variants=False)
    create_target(db, CID, {"platform": "hackernews", "name": "HN"})
    create_target(db, CID, {"platform": "forum", "name": "techcrunch.com", "url": "https://techcrunch.com"})
    run_finder(db, CID, prefer_real_ai=False)
    by_key = {f.external_id: f for f in _finds(db)}
    assert by_key["hackernews:42000002"].platform == "hackernews"
    news = [f for f in by_key.values() if "techcrunch" in f.url]
    assert news and news[0].platform == "news"
    show_hn = by_key.get("hackernews:42000001")
    if show_hn is not None:  # filtered by negative keyword "show hn" or scored as a trap
        assert db.query(OpportunityRecord).filter_by(find_id=show_hn.id).one().score <= 3


def test_daily_budget_cap_stops_and_warns_once(db: Session) -> None:
    update_settings(db, CID, {"daily_query_budget": 3})
    make_watchlist(db, keywords=["shopify checkout", "wordpress hacked", "site keeps crashing"], phrase_variants=True)
    res = run_finder(db, CID, prefer_real_ai=False)
    assert res["counts"]["queries"] == 3
    assert any("budget reached" in w for w in res["warnings"])
    assert budget_status(db, CID)["remaining"] == 0
    res2 = run_finder(db, CID, prefer_real_ai=False)
    assert res2["status"] == "skipped" and res2["counts"]["queries"] == 0
    alerts = db.query(AlertRecord).filter(AlertRecord.client_id == CID, AlertRecord.message.like("Communities search budget%")).all()
    assert len(alerts) == 1
    # Budget is per client: the other client is untouched.
    assert budget_status(db, OTHER)["used"] == 0


def test_max_queries_override(db: Session) -> None:
    make_watchlist(db, keywords=["shopify checkout", "wordpress hacked"], phrase_variants=True)
    res = run_finder(db, CID, prefer_real_ai=False, max_queries=1)
    assert res["counts"]["queries"] == 1


class _Resp:
    def __init__(self, data: dict[str, Any], status: int = 200) -> None:
        self._d, self.status_code = data, status

    def json(self) -> dict[str, Any]:
        return self._d

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


class _FakeBrave:
    calls: list[dict[str, Any]] = []

    def __init__(self, *a: Any, **k: Any) -> None: ...

    def __enter__(self) -> _FakeBrave:
        return self

    def __exit__(self, *a: object) -> None: ...

    def get(self, url: str, params: dict[str, Any] | None = None, headers: dict[str, Any] | None = None) -> _Resp:
        _FakeBrave.calls.append({"url": url, "params": params, "headers": headers})
        return _Resp({"web": {"results": [
            {"url": "https://www.reddit.com/r/shopify/comments/9zz9zz/need_shopify_help/?utm_source=x", "title": "Need a Shopify developer to fix checkout, budget ready", "description": "Paying for a quick fix this week.", "age": "2 hours ago"},
            {"url": "https://www.reddit.com/r/shopify/comments/8yy8yy/old_post/", "title": "Need a Shopify developer for checkout", "description": "old", "page_age": "2025-01-01T00:00:00"},
        ]}})


def test_real_mode_uses_brave_with_site_query_and_dates(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    make_watchlist(db, keywords=["shopify checkout"], phrase_variants=False)
    create_target(db, CID, {"platform": "reddit", "name": "shopify"})
    monkeypatch.setattr("pillars.communities.communities.finder.resolve_backend", lambda _db, _cid: search_mod.SearchBackend(mode="real", brave_key="test-key"))
    monkeypatch.setattr(search_mod, "HttpClient", _FakeBrave)
    _FakeBrave.calls = []
    res = run_finder(db, CID, prefer_real_ai=False)
    assert res["mode"] == "real"
    assert _FakeBrave.calls[0]["params"]["q"].startswith("site:reddit.com/r/shopify")
    assert _FakeBrave.calls[0]["params"]["freshness"] == "pw"
    finds = _finds(db)
    assert [f.external_id for f in finds] == ["reddit:9zz9zz"]  # the 2025 post is outside the window
    assert finds[0].origin == "live" and res["counts"]["too_old"] == 1


def test_brave_failure_falls_back_to_tavily(monkeypatch: pytest.MonkeyPatch) -> None:
    from pillars.communities.communities.watchlists import SearchQuery

    class _Client(_FakeBrave):
        def get(self, *a: Any, **k: Any) -> _Resp:
            return _Resp({}, status=429)

        def post(self, url: str, json: dict[str, Any] | None = None) -> _Resp:
            return _Resp({"results": [{"url": "https://www.quora.com/Q/answer/A", "title": "Q", "content": "c", "published_date": "2026-12-29"}]})

    monkeypatch.setattr(search_mod, "HttpClient", _Client)
    hits, warnings = search_mod.search_real(search_mod.SearchBackend(mode="real", brave_key="b", tavily_key="t"), SearchQuery(q="x", keyword="x", sites=[]))
    assert hits and hits[0].engine == "tavily"
    assert any("Brave search failed" in w for w in warnings)


def test_reddit_rss_appends_live_atom_hits(monkeypatch: pytest.MonkeyPatch) -> None:
    from pillars.communities.communities.watchlists import SearchQuery

    atom = """<?xml version="1.0" encoding="UTF-8"?>
    <feed xmlns="http://www.w3.org/2005/Atom">
      <entry>
        <title>Looking for a React agency to rescue our web app</title>
        <link href="https://www.reddit.com/r/freelance/comments/abc999/react_agency/"/>
        <updated>2027-01-01T12:00:00+00:00</updated>
        <content type="html">&lt;p&gt;Need a vetted React team this week.&lt;/p&gt;</content>
      </entry>
    </feed>"""

    class _RespObj:
        status_code = 200
        text = atom
        def json(self) -> dict[str, Any]:
            return {"results": []}
        def raise_for_status(self) -> None:
            pass

    class _Client:
        def __init__(self, *a: Any, **k: Any) -> None:
            pass
        def __enter__(self) -> "_Client":
            return self
        def __exit__(self, *a: Any) -> None:
            pass
        def post(self, *a: Any, **k: Any) -> _RespObj:
            return _RespObj()
        def get(self, *a: Any, **k: Any) -> _RespObj:
            return _RespObj()

    monkeypatch.setattr(search_mod, "HttpClient", _Client)
    hits, warnings = search_mod.search_real(
        search_mod.SearchBackend(mode="real", tavily_key="t"),
        SearchQuery(q="react agency", keyword="react agency", sites=["site:reddit.com/r/freelance"]),
    )
    assert warnings == []
    assert len(hits) == 1
    assert hits[0].engine == "reddit_rss"
    assert hits[0].published_at is not None
    assert "vetted React team" in hits[0].snippet
