"""Substack & RSS feed ingestion adapter using Python stdlib XML parser."""

from __future__ import annotations

import hashlib
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

import httpx

from core.db.models import QASource
from pillars.communities.adapters.base import BaseQAAdapter, IngestedPost


def _strip_html(raw: str) -> str:
    return re.sub(r"<[^>]+>", " ", raw).strip()


class SubstackRSSAdapter(BaseQAAdapter):
    """Ingests Substack or industry RSS/Atom entries safely."""

    def fetch(self, source: QASource) -> list[IngestedPost]:
        feed_url = source.source_key.strip()
        if not feed_url.startswith("http"):
            return []
        cfg = source.config_json or {}
        limit = min(int(cfg.get("limit", 10)), 30)

        with httpx.Client(timeout=12.0, follow_redirects=True) as client:
            resp = client.get(feed_url, headers={"User-Agent": "HumbleSolutionsGTM/0.1"})
            resp.raise_for_status()
            root = ET.fromstring(resp.text)

        items = root.findall(".//item") or root.findall(".//{http://www.w3.org/2005/Atom}entry")
        posts: list[IngestedPost] = []
        for entry in items[:limit]:
            title = (
                entry.findtext("title")
                or entry.findtext("{http://www.w3.org/2005/Atom}title")
                or ""
            ).strip()
            link = (entry.findtext("link") or "").strip()
            if not link:
                link_el = entry.find("{http://www.w3.org/2005/Atom}link")
                if link_el is not None:
                    link = str(link_el.attrib.get("href", "")).strip()
            desc = (
                entry.findtext("description")
                or entry.findtext("{http://www.w3.org/2005/Atom}summary")
                or ""
            )
            guid = (
                entry.findtext("guid")
                or entry.findtext("{http://www.w3.org/2005/Atom}id")
                or link
                or title
            )
            ext_hash = hashlib.sha256(guid.encode("utf-8")).hexdigest()[:20]
            posts.append(
                IngestedPost(
                    external_id=f"rss_{ext_hash}",
                    platform="substack" if "substack" in feed_url.lower() else source.platform,
                    url=link,
                    author=source.display_name,
                    title=title[:500],
                    body=_strip_html(desc)[:4000] or title,
                    channel_label=source.display_name,
                    discovered_at=datetime.now(timezone.utc),
                    raw_payload={"feed_url": feed_url},
                )
            )
        return posts
