from __future__ import annotations

import httpx
import pytest
from media_fakes import FakeResponse, Recorder

from pillar2_content.media.broll import (
    BRollFinder,
    PexelsBRoll,
    PixabayBRoll,
    PracticeBRoll,
    keywords_from_text,
    plan_broll_timeline,
    select_broll_finder,
)
from pillar2_content.media.models import BRollAsset, ScriptSegmentProps

PEXELS_PAYLOAD = {
    "videos": [
        {
            "id": 11,
            "url": "https://www.pexels.com/video/11/",
            "image": "https://images.pexels.com/11.jpg",
            "duration": 9,
            "user": {"name": "Ana"},
            "video_files": [
                {"link": "https://v.pexels.com/11-4k.mp4", "file_type": "video/mp4", "width": 2160, "height": 3840},
                {"link": "https://v.pexels.com/11-hd.mp4", "file_type": "video/mp4", "width": 1080, "height": 1920},
                {"link": "https://v.pexels.com/11-sd.mp4", "file_type": "video/mp4", "width": 540, "height": 960},
            ],
        },
        {"id": 12, "video_files": [{"link": "https://v.pexels.com/12.webm", "file_type": "video/webm"}]},
    ]
}

PIXABAY_PAYLOAD = {
    "hits": [
        {"id": 1, "pageURL": "https://pixabay.com/1", "duration": 5, "user": "lee",
         "videos": {"large": {"url": "https://cdn.pixabay.com/1.mp4", "width": 1920, "height": 1080}}},
        {"id": 2, "pageURL": "https://pixabay.com/2", "duration": 7, "user": "kim",
         "videos": {"large": {"url": ""}, "medium": {"url": "https://cdn.pixabay.com/2.mp4", "width": 720, "height": 1280}}},
    ]
}


def test_keywords_are_deterministic_and_skip_stopwords() -> None:
    text = "Three checks before you hire a dev agency for your website"
    assert keywords_from_text(text) == ["website", "checks", "agency"]
    assert keywords_from_text(text) == keywords_from_text(text)
    assert keywords_from_text("") == []


def test_pexels_search_picks_hd_mp4_and_marks_live(monkeypatch: pytest.MonkeyPatch) -> None:
    rec = Recorder(FakeResponse(200, PEXELS_PAYLOAD))
    monkeypatch.setattr(httpx, "get", rec)
    res = PexelsBRoll(api_key="pk").search("office", 3, "portrait")
    assert res.mode == "real"
    assert len(res.assets) == 1
    asset = res.assets[0]
    assert asset.src == "https://v.pexels.com/11-hd.mp4"
    assert asset.origin == "live" and asset.attribution == "Video by Ana on Pexels"
    call = rec.calls[0]
    assert call["headers"]["Authorization"] == "pk"
    assert call["params"]["orientation"] == "portrait"
    assert call["timeout"].read <= 10


def test_pixabay_search_sorts_matching_orientation_first(monkeypatch: pytest.MonkeyPatch) -> None:
    rec = Recorder(FakeResponse(200, PIXABAY_PAYLOAD))
    monkeypatch.setattr(httpx, "get", rec)
    res = PixabayBRoll(api_key="xk").search("office", 1, "portrait")
    assert rec.calls[0]["params"]["per_page"] >= 3
    assert [a.src for a in res.assets] == ["https://cdn.pixabay.com/2.mp4"]
    assert res.assets[0].origin == "live"


def test_practice_broll_is_marked_sample() -> None:
    res = PracticeBRoll().search("Dev Agency", 2, "portrait")
    assert res.mode == "practice"
    assert [a.origin for a in res.assets] == ["sample", "sample"]
    assert all(a.src.startswith("sample://") for a in res.assets)


def test_finder_falls_back_to_pixabay_when_pexels_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_get(url, **kwargs):
        if "pexels" in url:
            raise httpx.ConnectTimeout("slow")
        return FakeResponse(200, PIXABAY_PAYLOAD)

    monkeypatch.setattr(httpx, "get", fake_get)
    res = BRollFinder([PexelsBRoll("pk"), PixabayBRoll("xk")]).search("office", 2, "landscape")
    assert res.provider == "pixabay" and res.mode == "real"
    assert any("pexels failed" in w for w in res.warnings)


def test_finder_reports_failed_when_every_source_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(httpx, "get", Recorder(httpx.ConnectError("down")))
    res = BRollFinder([PexelsBRoll("pk")]).search("office")
    assert res.mode == "failed" and res.assets == []


def test_finder_moves_on_when_first_source_has_no_results(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_get(url, **kwargs):
        return FakeResponse(200, {"videos": []}) if "pexels" in url else FakeResponse(200, PIXABAY_PAYLOAD)

    monkeypatch.setattr(httpx, "get", fake_get)
    res = BRollFinder([PexelsBRoll("pk"), PixabayBRoll("xk")]).search("office", 2)
    assert res.provider == "pixabay"
    assert any("found no clips" in w for w in res.warnings)


def test_select_broll_finder(monkeypatch: pytest.MonkeyPatch) -> None:
    assert [a.service for a in select_broll_finder().adapters] == ["practice_broll"]
    monkeypatch.setenv("PIXABAY_API_KEY", "x")
    assert [a.service for a in select_broll_finder().adapters] == ["pixabay"]
    monkeypatch.setenv("PEXELS_API_KEY", "p")
    assert [a.service for a in select_broll_finder().adapters] == ["pexels", "pixabay"]
    assert [a.service for a in select_broll_finder(force_practice=True).adapters] == ["practice_broll"]


def test_timeline_uses_only_live_assets() -> None:
    segs = [ScriptSegmentProps(text="a", start=0, end=2), ScriptSegmentProps(text="b", start=2, end=5),
            ScriptSegmentProps(text="c", start=5, end=7)]
    live = BRollAsset(src="https://x/1.mp4", provider="pexels", origin="live")
    sample = BRollAsset(src="sample://broll/x.mp4", provider="practice_broll", origin="sample")
    clips = plan_broll_timeline([sample, live], segs)
    assert [(c.src, c.start, c.end) for c in clips] == [("https://x/1.mp4", 0, 2), ("https://x/1.mp4", 2, 5), ("https://x/1.mp4", 5, 7)]
    assert plan_broll_timeline([sample], segs) == []


def test_connector_fetch_and_send_contract(monkeypatch: pytest.MonkeyPatch) -> None:
    fetched = PracticeBRoll().fetch(client_id="c1", params={"query": "x", "count": 1})
    assert fetched.origin == "sample" and fetched.raw_count == 1
    monkeypatch.setattr(httpx, "get", Recorder(FakeResponse(200, PEXELS_PAYLOAD)))
    live = PexelsBRoll("pk").fetch(client_id="c1", params={"query": "office"})
    assert live.origin == "live" and live.items[0]["src"].endswith("11-hd.mp4")
    sent = PexelsBRoll("pk").send(client_id="c1", payload={})
    assert sent.send_mode == "not_sent" and sent.confirmed is False
    assert PexelsBRoll().health().status == "missing_key"
