"""Stock b-roll search: Pexels (``PEXELS_API_KEY``), Pixabay (``PIXABAY_API_KEY``), or practice.

The real adapters follow ``core.connectors.base.BaseConnector`` so they can be registered later:
``fetch(client_id=..., params={"query": ..., "count": ..., "orientation": ...})`` returns a
``ConnectorFetchResult`` with ``origin="live"``. Practice entries are always ``origin="sample"``
and have a ``sample://`` src, so they can never be rendered or posted by mistake.
"""

from __future__ import annotations

import re
from typing import Any, Literal

import httpx

from core.connectors.base import (
    BaseConnector,
    ConnectorFetchResult,
    ConnectorHealth,
    ConnectorSendResult,
)
from pillar2_content.media._util import (
    SEARCH_TIMEOUT,
    env,
    force_practice_from_env,
    make_health,
)
from pillar2_content.media.models import (
    BRollAsset,
    BRollClipProps,
    BRollSearchResult,
    ScriptSegmentProps,
    StepMode,
)

Orientation = Literal["portrait", "landscape", "square"]

PEXELS_URL = "https://api.pexels.com/videos/search"
PIXABAY_URL = "https://pixabay.com/api/videos/"

_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "before", "but", "by", "can", "do", "for", "from", "how",
    "i", "if", "in", "into", "is", "it", "its", "just", "me", "my", "no", "not", "of", "on", "or", "our",
    "so", "than", "that", "the", "their", "them", "then", "there", "these", "they", "this", "to", "up",
    "us", "was", "we", "what", "when", "which", "who", "why", "will", "with", "you", "your", "three",
    "two", "one", "ask", "get", "make", "most", "more", "very", "really", "every", "should",
}


def keywords_from_text(text: str, limit: int = 3) -> list[str]:
    """Pick search words deterministically: longest non-stopwords, first-seen order on ties."""
    seen: dict[str, int] = {}
    for idx, raw in enumerate(re.findall(r"[A-Za-z][A-Za-z\-]{2,}", text or "")):
        word = raw.lower()
        if word in _STOPWORDS or word in seen:
            continue
        seen[word] = idx
    ranked = sorted(seen.items(), key=lambda kv: (-len(kv[0]), kv[1]))
    return [w for w, _ in ranked[:limit]]


def _pick_pexels_file(files: list[dict[str, Any]], orientation: Orientation) -> dict[str, Any] | None:
    target = 1920 if orientation != "square" else 1080
    mp4s = [f for f in files if str(f.get("file_type", "")).endswith("mp4") and f.get("link")]
    if not mp4s:
        return None

    def score(f: dict[str, Any]) -> tuple[int, int]:
        long_side = max(int(f.get("width") or 0), int(f.get("height") or 0))
        over = 1 if long_side > target else 0
        return (over, abs(target - long_side))

    return min(mp4s, key=score)


class _BRollBase(BaseConnector):
    category = "video"
    mode: StepMode = "practice"

    def search(self, query: str, count: int = 4, orientation: Orientation = "portrait") -> BRollSearchResult:
        raise NotImplementedError

    def fetch(self, *, client_id: str, params: dict[str, Any] | None = None) -> ConnectorFetchResult:
        p = params or {}
        res = self.search(str(p.get("query", "")), int(p.get("count", 4)), p.get("orientation", "portrait"))
        origin = "live" if res.mode == "real" else "sample"
        return ConnectorFetchResult(
            service=self.service,
            origin=origin,
            items=[a.model_dump() for a in res.assets],
            warnings=res.warnings,
            raw_count=len(res.assets),
        )

    def send(self, *, client_id: str, payload: dict[str, Any]) -> ConnectorSendResult:
        return ConnectorSendResult(service=self.service, send_mode="not_sent", detail="B-roll search is read-only.")


class PexelsBRoll(_BRollBase):
    service = "pexels"
    display_name = "Pexels Stock B-Roll"
    mode: StepMode = "real"

    def __init__(self, api_key: str | None = None) -> None:
        self.api_key = env("PEXELS_API_KEY", api_key)

    def health(self) -> ConnectorHealth:
        ok = bool(self.api_key)
        return make_health(
            service=self.service, display_name=self.display_name, mode="real", healthy=ok,
            status="configured" if ok else "missing_key",
            detail="Key set." if ok else "Set PEXELS_API_KEY.", env_vars=["PEXELS_API_KEY"],
        )

    def search(self, query: str, count: int = 4, orientation: Orientation = "portrait") -> BRollSearchResult:
        if not self.api_key:
            raise RuntimeError("PEXELS_API_KEY is not set.")
        resp = httpx.get(
            PEXELS_URL,
            params={"query": query, "per_page": max(1, min(count, 40)), "orientation": orientation, "size": "medium"},
            headers={"Authorization": self.api_key},
            timeout=SEARCH_TIMEOUT,
        )
        resp.raise_for_status()
        assets: list[BRollAsset] = []
        for video in resp.json().get("videos", []):
            best = _pick_pexels_file(video.get("video_files") or [], orientation)
            if not best:
                continue
            user = video.get("user") or {}
            assets.append(
                BRollAsset(
                    src=str(best["link"]),
                    provider=self.service,
                    origin="live",
                    external_id=str(video.get("id", "")),
                    page_url=str(video.get("url", "")),
                    preview_image=str(video.get("image", "")),
                    width=int(best.get("width") or 0),
                    height=int(best.get("height") or 0),
                    duration_sec=float(video.get("duration") or 0),
                    attribution=f"Video by {user.get('name', 'unknown')} on Pexels",
                    query=query,
                )
            )
        return BRollSearchResult(
            provider=self.service, mode="real", query=query, assets=assets[:count],
            detail=f"Pexels returned {len(assets)} usable clips.",
        )


class PixabayBRoll(_BRollBase):
    service = "pixabay"
    display_name = "Pixabay Stock B-Roll"
    mode: StepMode = "real"

    def __init__(self, api_key: str | None = None) -> None:
        self.api_key = env("PIXABAY_API_KEY", api_key)

    def health(self) -> ConnectorHealth:
        ok = bool(self.api_key)
        return make_health(
            service=self.service, display_name=self.display_name, mode="real", healthy=ok,
            status="configured" if ok else "missing_key",
            detail="Key set." if ok else "Set PIXABAY_API_KEY.", env_vars=["PIXABAY_API_KEY"],
        )

    def search(self, query: str, count: int = 4, orientation: Orientation = "portrait") -> BRollSearchResult:
        if not self.api_key:
            raise RuntimeError("PIXABAY_API_KEY is not set.")
        resp = httpx.get(
            PIXABAY_URL,
            # Pixabay requires per_page between 3 and 200.
            params={"key": self.api_key, "q": query, "per_page": max(3, min(count * 3, 200)), "safesearch": "true"},
            timeout=SEARCH_TIMEOUT,
        )
        resp.raise_for_status()
        want_portrait = orientation == "portrait"
        assets: list[BRollAsset] = []
        for hit in resp.json().get("hits", []):
            sizes = hit.get("videos") or {}
            chosen = next((sizes[k] for k in ("large", "medium", "small") if (sizes.get(k) or {}).get("url")), None)
            if not chosen:
                continue
            w, h = int(chosen.get("width") or 0), int(chosen.get("height") or 0)
            assets.append(
                BRollAsset(
                    src=str(chosen["url"]),
                    provider=self.service,
                    origin="live",
                    external_id=str(hit.get("id", "")),
                    page_url=str(hit.get("pageURL", "")),
                    width=w,
                    height=h,
                    duration_sec=float(hit.get("duration") or 0),
                    attribution=f"Video by {hit.get('user', 'unknown')} on Pixabay",
                    query=query,
                )
            )
        # Pixabay has no orientation filter: put matching shapes first, keep order otherwise.
        assets.sort(key=lambda a: 0 if (a.height > a.width) == want_portrait else 1)
        return BRollSearchResult(
            provider=self.service, mode="real", query=query, assets=assets[:count],
            detail=f"Pixabay returned {len(assets)} usable clips.",
        )


class PracticeBRoll(_BRollBase):
    service = "practice_broll"
    display_name = "Practice b-roll (placeholders)"
    mode: StepMode = "practice"

    def health(self) -> ConnectorHealth:
        return make_health(
            service=self.service, display_name=self.display_name, mode="practice", healthy=True,
            status="practice", detail="Returns placeholder entries marked sample. Nothing is downloaded or rendered.",
        )

    def search(self, query: str, count: int = 4, orientation: Orientation = "portrait") -> BRollSearchResult:
        slug = re.sub(r"[^a-z0-9]+", "-", (query or "clip").lower()).strip("-") or "clip"
        w, h = (1080, 1920) if orientation == "portrait" else (1080, 1080) if orientation == "square" else (1920, 1080)
        assets = [
            BRollAsset(
                src=f"sample://broll/{slug}-{i + 1}.mp4",
                provider=self.service,
                origin="sample",
                external_id=f"sample-{i + 1}",
                width=w,
                height=h,
                duration_sec=6.0,
                attribution="Sample placeholder, not a real clip",
                query=query,
            )
            for i in range(max(0, count))
        ]
        return BRollSearchResult(
            provider=self.service, mode="practice", query=query, assets=assets,
            detail="Practice: placeholder clips only. Add PEXELS_API_KEY or PIXABAY_API_KEY for real footage.",
        )


class BRollFinder:
    """Pexels first, Pixabay as fallback, practice when neither has a key."""

    def __init__(self, adapters: list[_BRollBase]) -> None:
        self.adapters = adapters or [PracticeBRoll()]

    @property
    def mode(self) -> StepMode:
        return self.adapters[0].mode

    @property
    def service(self) -> str:
        return self.adapters[0].service

    def health(self) -> ConnectorHealth:
        return self.adapters[0].health()

    def search(self, query: str, count: int = 4, orientation: Orientation = "portrait") -> BRollSearchResult:
        warnings: list[str] = []
        last: BRollSearchResult | None = None
        for adapter in self.adapters:
            try:
                res = adapter.search(query, count, orientation)
            except (httpx.HTTPError, RuntimeError, ValueError) as exc:
                warnings.append(f"{adapter.service} failed: {type(exc).__name__}")
                continue
            res.warnings = warnings + res.warnings
            if res.assets or adapter is self.adapters[-1]:
                return res
            warnings.append(f"{adapter.service} found no clips for '{query}'")
            last = res
        if last is not None:
            last.warnings = warnings
            return last
        return BRollSearchResult(
            provider=self.adapters[-1].service, mode="failed", query=query, warnings=warnings,
            detail="Every b-roll source failed.",
        )


def select_broll_finder(
    *,
    force_practice: bool = False,
    pexels_key: str | None = None,
    pixabay_key: str | None = None,
) -> BRollFinder:
    if force_practice or force_practice_from_env():
        return BRollFinder([PracticeBRoll()])
    adapters: list[_BRollBase] = []
    if env("PEXELS_API_KEY", pexels_key):
        adapters.append(PexelsBRoll(pexels_key))
    if env("PIXABAY_API_KEY", pixabay_key):
        adapters.append(PixabayBRoll(pixabay_key))
    return BRollFinder(adapters or [PracticeBRoll()])


def plan_broll_timeline(
    assets: list[BRollAsset],
    segments: list[ScriptSegmentProps],
    *,
    start_after_sec: float = 0.0,
) -> list[BRollClipProps]:
    """One clip per script segment, cycling through live assets. Sample assets are never used."""
    live = [a for a in assets if a.origin == "live" and a.src]
    if not live:
        return []
    clips: list[BRollClipProps] = []
    for i, seg in enumerate(s for s in segments if s.end > max(s.start, start_after_sec)):
        start = max(seg.start, start_after_sec)
        clips.append(BRollClipProps(src=live[i % len(live)].src, start=round(start, 3), end=round(seg.end, 3), origin="live"))
    return clips
