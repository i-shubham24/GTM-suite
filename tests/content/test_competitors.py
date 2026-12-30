"""Competitor watch: real per-channel median of the last 20 videos, outliers at 2.5x or more."""

from __future__ import annotations

from typing import Any, Self

import pytest
from ct_helpers import CID, OTHER
from sqlalchemy.orm import Session

from core.db.models import ContentOutlier
from pillar2_content.studio import competitors as comp
from pillar2_content.studio.common import channel_median


def _vids(views: list[int]) -> list[dict[str, Any]]:
    return [{"video_id": f"v{i}", "title": f"Video {i}", "url": f"https://youtube.com/watch?v=v{i}", "views": v} for i, v in enumerate(views)]


def test_median_uses_only_last_20_newest_first() -> None:
    views = [100] * 20 + [100000] * 10  # older huge videos beyond the window are ignored
    assert channel_median(views) == 100.0
    assert channel_median([]) == 0.0


def test_similar_videos_are_not_flagged_8_of_8() -> None:
    med, hits, note = comp.find_outliers(_vids([1000, 1100, 950, 1200, 1050, 980, 1010, 1150]))
    assert med == pytest.approx(1030.0)
    assert hits == [] and note == ""


def test_only_genuine_spikes_flagged() -> None:
    med, hits, _ = comp.find_outliers(_vids([1000, 1000, 2400, 2600, 1000, 5000, 1000, 1000]))
    assert med == 1000.0
    assert [h["views"] for h in hits] == [2600, 5000]  # 2.4x is below the bar, 2.6x and 5x pass
    assert hits[0]["multiplier"] == 2.6


def test_too_few_videos_not_judged() -> None:
    _med, hits, note = comp.find_outliers(_vids([10, 10000, 10]))
    assert hits == [] and "at least 5" in note


def test_practice_watch_uses_recorded_channel_median(db: Session) -> None:
    added = comp.add_practice_competitors(db, CID)
    assert len(added) == 3
    out = comp.run_competitor_watch(db, CID, prefer_real=False)
    ch = out["channels"][0]
    assert ch["origin"] == "sample" and ch["videos_checked"] == 20
    assert ch["median_views"] == 4242  # real median of the recorded 20, not the 5000 default
    assert 0 < len(ch["outliers"]) < 20
    assert all(o["multiplier"] >= 2.5 for o in ch["outliers"])
    assert all(o["hook_pattern"] for o in ch["outliers"])
    # rerun does not duplicate outliers
    n = db.query(ContentOutlier).filter_by(entity_id=CID).count()
    comp.run_competitor_watch(db, CID, prefer_real=False)
    assert db.query(ContentOutlier).filter_by(entity_id=CID).count() == n
    # client isolation
    assert comp.list_outliers(db, OTHER) == []


def test_real_youtube_api_path_mocked(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    from core.connectors.real.delivery_media import YouTubeRealConnector
    from pillar2_content.studio import youtube_client as yt

    views = [900, 1000, 1100, 1000, 950, 4000, 1000]

    class Resp:
        def __init__(self, body: dict[str, Any]) -> None:
            self.body = body

        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict[str, Any]:
            return self.body

    class FakeClient:
        def __init__(self, *a: Any, **k: Any) -> None:
            pass

        def __enter__(self) -> Self:
            return self

        def __exit__(self, *a: object) -> None:
            return None

        def get(self, url: str, params: dict[str, Any]) -> Resp:
            if url.endswith("/channels"):
                assert params["forHandle"] == "@realchan"
                return Resp({"items": [{"contentDetails": {"relatedPlaylists": {"uploads": "UUx"}}}]})
            if url.endswith("/playlistItems"):
                return Resp({"items": [{"contentDetails": {"videoId": f"id{i}"}} for i in range(len(views))]})
            return Resp({"items": [{"id": f"id{i}", "snippet": {"title": f"How to fix thing {i}?", "publishedAt": ""}, "statistics": {"viewCount": str(v)}} for i, v in enumerate(views)]})

    monkeypatch.setattr(yt, "HttpClient", FakeClient)
    monkeypatch.setattr(comp, "resolve_connector", lambda db, cid, svc: YouTubeRealConnector("test-key"))
    c = comp.add_competitor(db, CID, {"platform": "youtube", "profile_handle": "@realchan"})
    res = comp.watch_competitor(db, CID, c, prefer_real=False)
    assert res["origin"] == "live" and res["median_views"] == 1000
    assert [o["views"] for o in res["outliers"]] == [4000]
    assert res["outliers"][0]["origin"] == "live"


def test_manual_paste_for_instagram(db: Session) -> None:
    c = comp.add_competitor(db, CID, {"platform": "instagram", "profile_handle": "@igshop"})
    rows = comp.parse_pasted_videos("\n".join([f"https://instagram.com/p/{i}, {v}, Reel {i}" for i, v in enumerate([1200, 1300, 1100, 1250, 9.5e3, 1000])]))
    assert len(rows) == 6 and rows[4]["views"] == 9500
    comp.add_manual_videos(db, CID, c.id, rows)
    res = comp.watch_competitor(db, CID, c, prefer_real=False)
    assert res["origin"] == "manual"
    assert [o["views"] for o in res["outliers"]] == [9500]
    with pytest.raises(KeyError):
        comp.add_manual_videos(db, OTHER, c.id, rows)
