"""Per-channel YouTube reads for the competitor watch (real only when a key or RSS is used).

* ``fetch_channel_videos_api``: YouTube Data API v3. Handle -> uploads playlist -> last 20 videos with
  real view counts. Costs about 3 quota units per channel.
* ``fetch_channel_videos_rss``: the public channel feed (last 15 videos, views from media:statistics).
  Needs the channel id (UC...). No key.

Both return newest first: ``[{video_id, title, url, views, published_at}]``. Errors raise
``YouTubeReadError`` with a plain message; callers fall back and say so.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from typing import Any

import httpx

API = "https://www.googleapis.com/youtube/v3"
RSS = "https://www.youtube.com/feeds/videos.xml"
HttpClient = httpx.Client  # patched in tests


class YouTubeReadError(RuntimeError):
    pass


_CHANNEL_ID_RE = re.compile(r"(UC[0-9A-Za-z_-]{22})")


def channel_id_from(value: str) -> str:
    m = _CHANNEL_ID_RE.search(value or "")
    return m.group(1) if m else ""


def handle_from(value: str) -> str:
    v = (value or "").strip()
    m = re.search(r"youtube\.com/(@[\w.\-]+)", v)
    if m:
        return m.group(1)
    if v.startswith("@"):
        return v
    return ""


def fetch_channel_videos_api(api_key: str, handle_or_url: str, *, limit: int = 20, timeout: float = 12.0) -> list[dict[str, Any]]:
    if not api_key:
        raise YouTubeReadError("YOUTUBE_API_KEY is missing.")
    cid = channel_id_from(handle_or_url)
    handle = handle_from(handle_or_url)
    try:
        with HttpClient(timeout=timeout) as client:
            params: dict[str, Any] = {"part": "contentDetails", "key": api_key}
            if cid:
                params["id"] = cid
            elif handle:
                params["forHandle"] = handle
            else:
                raise YouTubeReadError("Add the channel as @handle or a channel link.")
            ch = client.get(f"{API}/channels", params=params)
            ch.raise_for_status()
            items = ch.json().get("items") or []
            if not items:
                raise YouTubeReadError(f"YouTube has no channel for {handle_or_url}.")
            uploads = ((items[0].get("contentDetails") or {}).get("relatedPlaylists") or {}).get("uploads", "")
            if not uploads:
                raise YouTubeReadError("This channel has no public uploads list.")
            pl = client.get(f"{API}/playlistItems", params={"part": "contentDetails", "playlistId": uploads, "maxResults": min(50, limit), "key": api_key})
            pl.raise_for_status()
            ids = [str((i.get("contentDetails") or {}).get("videoId", "")) for i in pl.json().get("items") or []]
            ids = [i for i in ids if i][:limit]
            if not ids:
                return []
            vids = client.get(f"{API}/videos", params={"part": "snippet,statistics", "id": ",".join(ids), "key": api_key})
            vids.raise_for_status()
            by_id = {v["id"]: v for v in vids.json().get("items") or [] if v.get("id")}
    except YouTubeReadError:
        raise
    except Exception as exc:
        raise YouTubeReadError(f"YouTube API error: {exc}") from exc
    out: list[dict[str, Any]] = []
    for vid in ids:  # keep upload order (newest first)
        v = by_id.get(vid)
        if not v:
            continue
        sn = v.get("snippet") or {}
        out.append({
            "video_id": vid,
            "title": str(sn.get("title", "")),
            "url": f"https://www.youtube.com/watch?v={vid}",
            "views": int((v.get("statistics") or {}).get("viewCount", 0) or 0),
            "published_at": str(sn.get("publishedAt", "")),
        })
    return out


_NS = {"atom": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015", "media": "http://search.yahoo.com/mrss/"}


def parse_rss(xml_text: str) -> list[dict[str, Any]]:
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        raise YouTubeReadError(f"Could not read the channel feed: {exc}") from exc
    out: list[dict[str, Any]] = []
    for entry in root.findall("atom:entry", _NS):
        vid = (entry.findtext("yt:videoId", default="", namespaces=_NS) or "").strip()
        stats = entry.find("media:group/media:community/media:statistics", _NS)
        views = int(stats.get("views", "0")) if stats is not None else 0
        out.append({
            "video_id": vid,
            "title": (entry.findtext("atom:title", default="", namespaces=_NS) or "").strip(),
            "url": f"https://www.youtube.com/watch?v={vid}",
            "views": views,
            "published_at": (entry.findtext("atom:published", default="", namespaces=_NS) or "").strip(),
        })
    return out


def resolve_channel_id(handle_or_url: str, *, timeout: float = 10.0) -> str:
    """Return UC... channel id directly from URL/id or by resolving a YouTube @handle page."""
    cid = channel_id_from(handle_or_url)
    if cid:
        return cid
    handle = handle_from(handle_or_url)
    target_url = handle_or_url if (handle_or_url or "").startswith("http") else (f"https://www.youtube.com/{handle}" if handle else "")
    if not target_url:
        return ""
    try:
        with HttpClient(timeout=timeout, follow_redirects=True) as client:
            resp = client.get(target_url, headers={"User-Agent": "Mozilla/5.0"})
            resp.raise_for_status()
            html = resp.text
    except Exception:
        return ""
    for pat in (
        r'"externalId"\s*:\s*"(UC[0-9A-Za-z_-]{22})"',
        r'itemprop="channelId"\s+content="(UC[0-9A-Za-z_-]{22})"',
        r'channel/(UC[0-9A-Za-z_-]{22})',
    ):
        m = re.search(pat, html)
        if m:
            return m.group(1)
    return ""


def fetch_channel_videos_rss(channel_url_or_id: str, *, timeout: float = 10.0) -> list[dict[str, Any]]:
    cid = resolve_channel_id(channel_url_or_id, timeout=timeout)
    if not cid:
        raise YouTubeReadError("Could not find a YouTube channel id (UC...) for this handle or link.")
    try:
        with HttpClient(timeout=timeout) as client:
            resp = client.get(RSS, params={"channel_id": cid})
            resp.raise_for_status()
            text = resp.text
    except Exception as exc:
        raise YouTubeReadError(f"Channel feed error: {exc}") from exc
    return parse_rss(text)


def fetch_video_stats_api(api_key: str, video_ids: list[str], *, timeout: float = 10.0) -> dict[str, dict[str, int]]:
    """Real view/like/comment counts for our own posted YouTube videos (results reader)."""
    ids = [v for v in video_ids if v][:50]
    if not ids or not api_key:
        return {}
    try:
        with HttpClient(timeout=timeout) as client:
            resp = client.get(f"{API}/videos", params={"part": "statistics", "id": ",".join(ids), "key": api_key})
            resp.raise_for_status()
            items = resp.json().get("items") or []
    except Exception as exc:
        raise YouTubeReadError(f"YouTube API error: {exc}") from exc
    out: dict[str, dict[str, int]] = {}
    for v in items:
        st = v.get("statistics") or {}
        out[str(v.get("id"))] = {
            "views": int(st.get("viewCount", 0) or 0),
            "likes": int(st.get("likeCount", 0) or 0),
            "comments": int(st.get("commentCount", 0) or 0),
        }
    return out


def video_id_from_url(url: str) -> str:
    m = re.search(r"(?:v=|youtu\.be/|shorts/)([\w-]{6,})", url or "")
    return m.group(1) if m else ""


TRANSCRIPT_TIMEOUT_S = 12.0
_TRANSCRIPT_POOL = None


def _transcript_entries(vid: str) -> list[Any]:
    from youtube_transcript_api import YouTubeTranscriptApi  # type: ignore[import-not-found]

    prefer = ["en", "en-US", "en-GB"]
    if hasattr(YouTubeTranscriptApi, "get_transcript"):  # 0.6.x API
        try:
            return list(YouTubeTranscriptApi.get_transcript(vid, languages=prefer))
        except Exception:  # noqa: BLE001 - try any language the video has
            listing = YouTubeTranscriptApi.list_transcripts(vid)
            return list(next(iter(listing)).fetch())
    api = YouTubeTranscriptApi()  # 1.x API
    try:
        fetched = api.fetch(vid, languages=prefer)
    except Exception:  # noqa: BLE001
        fetched = next(iter(api.list(vid))).fetch()
    return [{"text": getattr(s, "text", "")} for s in fetched]


def fetch_video_transcript_with_reason(video_id_or_url: str, *, max_chars: int = 1600) -> tuple[str, str]:
    """Free YouTube transcript (no API key). Returns (text, reason); reason is set when text is empty.

    Runs with a hard deadline: the library makes HTTP calls without a timeout, and YouTube often
    blocks cloud IPs, so a hang must never hold up the request.
    """
    import concurrent.futures

    global _TRANSCRIPT_POOL
    vid = video_id_from_url(video_id_or_url) or (video_id_or_url or "").strip()
    if not vid or len(vid) < 6:
        return "", "no video id"
    if _TRANSCRIPT_POOL is None:
        _TRANSCRIPT_POOL = concurrent.futures.ThreadPoolExecutor(max_workers=2, thread_name_prefix="yt-transcript")
    future = _TRANSCRIPT_POOL.submit(_transcript_entries, vid)
    try:
        entries = future.result(timeout=TRANSCRIPT_TIMEOUT_S)
    except concurrent.futures.TimeoutError:
        return "", f"timed out after {int(TRANSCRIPT_TIMEOUT_S)}s"
    except ImportError:
        return "", "youtube-transcript-api is not installed"
    except Exception as exc:  # noqa: BLE001
        name = type(exc).__name__
        blocked = "Blocked" in name or "IpBlocked" in name or "TooManyRequests" in name
        return "", ("YouTube is blocking this server's IP" if blocked else f"{name}")
    joined = " ".join(str(e.get("text", "") if isinstance(e, dict) else getattr(e, "text", "")).strip() for e in entries)
    text = re.sub(r"\s+", " ", joined).strip()[:max_chars]
    return text, ("" if text else "empty transcript")


def fetch_video_transcript(video_id_or_url: str, *, max_chars: int = 1600) -> str:
    """Best-effort transcript text only ('' if unavailable). See fetch_video_transcript_with_reason."""
    return fetch_video_transcript_with_reason(video_id_or_url, max_chars=max_chars)[0]
