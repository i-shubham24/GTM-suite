"""Reddit ingestion (public JSON endpoint) and OAuth reply publishing adapter."""

from __future__ import annotations

from datetime import datetime, timezone
from html import unescape
import re
from typing import Any
import xml.etree.ElementTree as ET

import httpx

from core.config import get_settings
from core.db.models import InboxItemRecord, QASource
from pillars.communities.adapters.base import BaseQAAdapter, IngestedPost


class RedditJSONAdapter(BaseQAAdapter):
    """Polls Reddit subreddit JSON feeds without scraping browsers and publishes via OAuth if configured."""

    def fetch(self, source: QASource) -> list[IngestedPost]:
        settings = get_settings()
        # Reddit shut down RSS feeds (Nov 2026) and rate-limits unauthenticated JSON polling.
        # Keep adapter disabled unless OAuth credentials are configured or allow_unauthenticated_reddit is passed.
        cfg = source.config_json or {}
        if not settings.has_reddit_publish_creds and not cfg.get("allow_legacy_json"):
            return []
        sub = source.source_key.strip().removeprefix("r/").strip("/")
        sort = str(cfg.get("sort", "new"))
        limit = min(int(cfg.get("limit", 15)), 50)
        keywords = [str(k).lower() for k in cfg.get("keywords", []) if str(k).strip()]

        headers = {
            "User-Agent": settings.reddit_user_agent or "windows:com.humblesolutions.gtm:v0.2 (by /u/humble_ops)",
            "Accept": "application/json, application/atom+xml, application/xml, text/xml",
        }
        posts: list[IngestedPost] = []
        json_urls = [
            f"https://www.reddit.com/r/{sub}/{sort}.json?limit={limit}",
            f"https://old.reddit.com/r/{sub}/{sort}.json?limit={limit}",
        ]
        rss_urls = [
            f"https://www.reddit.com/r/{sub}/{sort}.rss?limit={limit}",
            f"https://www.reddit.com/r/{sub}/.rss?limit={limit}",
        ]

        with httpx.Client(timeout=12.0, follow_redirects=True, headers=headers) as client:
            for json_url in json_urls:
                resp = client.get(json_url)
                if resp.status_code == 200:
                    payload = resp.json()
                    children = payload.get("data", {}).get("children", [])
                    for child in children:
                        data = child.get("data", {})
                        if not isinstance(data, dict) or data.get("stickied"):
                            continue
                        title = str(data.get("title", "")).strip()
                        body = str(data.get("selftext", "")).strip()
                        combined = f"{title} {body}".lower()
                        if keywords and not any(kw in combined for kw in keywords):
                            continue
                        post_id = str(data.get("name") or f"t3_{data.get('id', '')}")
                        permalink = str(data.get("permalink", ""))
                        created_utc = float(data.get("created_utc") or 0)
                        discovered = (
                            datetime.fromtimestamp(created_utc, tz=timezone.utc)
                            if created_utc
                            else datetime.now(timezone.utc)
                        )
                        posts.append(
                            IngestedPost(
                                external_id=post_id,
                                platform="reddit",
                                url=f"https://www.reddit.com{permalink}" if permalink else str(data.get("url", "")),
                                author=str(data.get("author", "redditor")),
                                title=title,
                                body=body or title,
                                channel_label=f"r/{sub}",
                                discovered_at=discovered,
                                raw_payload={"subreddit": sub, "num_comments": data.get("num_comments", 0)},
                            )
                        )
                    return posts

            # Fallback to Reddit public Atom/RSS feed when .json returns 403/429
            rss_resp = None
            for rss_url in rss_urls:
                candidate = client.get(rss_url)
                if candidate.status_code == 200:
                    rss_resp = candidate
                    break
                rss_resp = candidate
            if rss_resp is None:
                return []
            rss_resp.raise_for_status()
            root = ET.fromstring(rss_resp.text)
            ns = {"atom": "http://www.w3.org/2005/Atom"}
            for entry in root.findall("atom:entry", ns)[:limit]:
                title = (entry.findtext("atom:title", default="", namespaces=ns) or "").strip()
                link_el = entry.find("atom:link", ns)
                link = link_el.attrib.get("href", "") if link_el is not None else ""
                ext_id = (entry.findtext("atom:id", default="", namespaces=ns) or link or title).strip()
                author = (entry.findtext("atom:author/atom:name", default="redditor", namespaces=ns) or "redditor").strip()
                raw_html = entry.findtext("atom:content", default="", namespaces=ns) or ""
                body = re.sub(r"\s{2,}", " ", unescape(re.sub(r"<[^>]+>", " ", raw_html))).strip()
                combined = f"{title} {body}".lower()
                if keywords and not any(kw in combined for kw in keywords):
                    continue
                posts.append(
                    IngestedPost(
                        external_id=ext_id[:250],
                        platform="reddit",
                        url=link,
                        author=author,
                        title=title,
                        body=body or title,
                        channel_label=f"r/{sub}",
                        raw_payload={"subreddit": sub, "feed": "rss"},
                    )
                )
            return posts

    def publish(self, item: InboxItemRecord, text: str) -> dict[str, Any]:
        settings = get_settings()
        if not settings.has_reddit_publish_creds:
            return {
                "published": False,
                "copy_ready": True,
                "mode": "copy_ready",
                "detail": "Reddit OAuth credentials are not configured; draft ready to copy & post.",
            }

        thing_id = ""
        if item.source_ref.startswith("reddit:"):
            thing_id = item.source_ref.removeprefix("reddit:")
        if not thing_id:
            return {
                "published": False,
                "copy_ready": True,
                "mode": "missing_thing_id",
                "detail": "Cannot resolve Reddit thing_id; saved as copy_ready.",
            }

        headers = {"User-Agent": settings.reddit_user_agent}
        try:
            with httpx.Client(timeout=15.0) as client:
                token_resp = client.post(
                    "https://www.reddit.com/api/v1/access_token",
                    auth=(settings.reddit_client_id, settings.reddit_client_secret),
                    data={
                        "grant_type": "password",
                        "username": settings.reddit_username,
                        "password": settings.reddit_password,
                    },
                    headers=headers,
                )
                token_resp.raise_for_status()
                access_token = token_resp.json()["access_token"]

                comment_resp = client.post(
                    "https://oauth.reddit.com/api/comment",
                    headers={**headers, "Authorization": f"bearer {access_token}"},
                    data={"api_type": "json", "thing_id": thing_id, "text": text},
                )
                comment_resp.raise_for_status()
                body = comment_resp.json()
                errors = body.get("json", {}).get("errors", [])
                if errors:
                    return {
                        "published": False,
                        "copy_ready": False,
                        "mode": "reddit_api_error",
                        "detail": str(errors),
                    }
                return {
                    "published": True,
                    "copy_ready": False,
                    "mode": "reddit_oauth",
                    "detail": "Posted reply to Reddit via OAuth.",
                    "response": body.get("json", {}).get("data", {}),
                }
        except Exception as exc:  # noqa: BLE001
            return {
                "published": False,
                "copy_ready": True,
                "mode": "reddit_error_fallback",
                "detail": f"Reddit publish failed ({exc}); draft preserved as copy_ready.",
            }
