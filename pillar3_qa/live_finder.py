"""In-app live Q/A auto-finder (no external browser needed) & AI Daily Strategy Planner."""

from __future__ import annotations

from datetime import datetime, timezone
from html import unescape
import re
import xml.etree.ElementTree as ET
from typing import Any

import httpx
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from core.db.models import ContentTrend, InboxItemRecord, QAOpportunity, QASource, QAWatchlist
from core.knowledge_base import KnowledgeBase
from core.models.scope import scoped_select
from pillar3_qa.adapters.base import IngestedPost
from pillar3_qa.adapters.reddit import RedditJSONAdapter
from pillar3_qa.pipeline import Pillar3Pipeline


class FoundThreadSummary(BaseModel):
    external_id: str
    platform: str
    channel_label: str
    title: str
    body: str
    url: str
    author: str
    intent_score: int = 0
    drafted: bool = False
    matched_service: str = ""
    rationale: str = ""


class StrategyPlanOutput(BaseModel):
    headline: str = "Today's Guided GTM Plan"
    daily_steps: list[dict[str, str]] = Field(default_factory=list)
    recommended_keywords: list[str] = Field(default_factory=list)
    content_ideas_from_qa: list[str] = Field(default_factory=list)
    competitor_focus: str = ""
    auto_reply_tip: str = ""


def _strip_html(raw: str) -> str:
    clean = re.sub(r"<[^>]+>", " ", unescape(raw or ""))
    return re.sub(r"\s{2,}", " ", clean).strip()


class InAppLiveFinder:
    """Searches live public communities directly from Python backend for zero-manual-app discovery."""

    HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}

    def _search_hn(self, query: str, limit: int = 6) -> list[IngestedPost]:
        url = "https://hn.algolia.com/api/v1/search_by_date"
        posts: list[IngestedPost] = []
        with httpx.Client(timeout=10.0, headers=self.HEADERS) as client:
            resp = client.get(url, params={"query": query, "tags": "(story,ask_hn)", "hitsPerPage": limit})
            if resp.status_code != 200:
                return posts
            for hit in resp.json().get("hits", []):
                title = str(hit.get("title") or "").strip()
                if not title:
                    continue
                obj_id = str(hit.get("objectID") or title[:40])
                story_text = _strip_html(str(hit.get("story_text") or ""))
                posts.append(
                    IngestedPost(
                        external_id=f"hn_{obj_id}",
                        platform="hackernews",
                        url=str(hit.get("url") or f"https://news.ycombinator.com/item?id={obj_id}"),
                        author=str(hit.get("author") or "founder"),
                        title=title,
                        body=story_text or title,
                        channel_label="Hacker News",
                        discovered_at=datetime.now(timezone.utc),
                        raw_payload={"source": "hn_algolia", "origin": "live"},
                    )
                )
        return posts

    def _search_stackexchange(self, query: str, limit: int = 6) -> list[IngestedPost]:
        url = "https://api.stackexchange.com/2.3/search/advanced"
        posts: list[IngestedPost] = []
        with httpx.Client(timeout=10.0, headers=self.HEADERS) as client:
            resp = client.get(
                url,
                params={
                    "order": "desc",
                    "sort": "creation",
                    "q": query,
                    "site": "stackoverflow",
                    "pagesize": limit,
                },
            )
            if resp.status_code != 200:
                return posts
            for item in resp.json().get("items", []):
                qid = str(item.get("question_id") or "")
                title = unescape(str(item.get("title") or "").strip())
                if not title or not qid:
                    continue
                tags = ", ".join(item.get("tags", [])[:4])
                owner = item.get("owner") or {}
                posts.append(
                    IngestedPost(
                        external_id=f"se_{qid}",
                        platform="stackexchange",
                        url=str(item.get("link") or f"https://stackoverflow.com/questions/{qid}"),
                        author=str(owner.get("display_name") or "developer"),
                        title=title,
                        body=f"Tags: {tags}. {title}",
                        channel_label="Stack Overflow",
                        discovered_at=datetime.now(timezone.utc),
                        raw_payload={"source": "stackexchange", "origin": "live", "tags": item.get("tags", [])},
                    )
                )
        return posts

    def _search_google_rss(self, query: str, limit: int = 6) -> list[IngestedPost]:
        url = "https://news.google.com/rss/search"
        posts: list[IngestedPost] = []
        with httpx.Client(timeout=10.0, headers=self.HEADERS, follow_redirects=True) as client:
            resp = client.get(url, params={"q": query, "hl": "en-US", "gl": "US", "ceid": "US:en"})
            if resp.status_code != 200:
                return posts
            root = ET.fromstring(resp.text)
            for item in root.findall("./channel/item")[:limit]:
                title = _strip_html(item.findtext("title", default=""))
                link = (item.findtext("link", default="") or "").strip()
                desc = _strip_html(item.findtext("description", default=""))
                if not title:
                    continue
                posts.append(
                    IngestedPost(
                        external_id=f"gweb_{abs(hash(link or title))}",
                        platform="news",
                        url=link,
                        author="web_signal",
                        title=title,
                        body=desc or title,
                        channel_label="Google News",
                        discovered_at=datetime.now(timezone.utc),
                        raw_payload={"source": "google_rss", "origin": "live"},
                    )
                )
        return posts

    def _search_reddit(self, subreddit: str, query: str, limit: int = 5) -> list[IngestedPost]:
        sub = subreddit.strip().removeprefix("r/").strip("/") or "SaaS"
        src = QASource(
            entity_id="humble_solutions",
            platform="reddit",
            source_key=sub,
            display_name=f"r/{sub}",
            ingestion_mode="json",
            publish_mode="copy_only",
            config_json={"limit": limit, "sort": "new", "keywords": [k.strip() for k in query.split() if len(k.strip()) > 3][:3]},
        )
        try:
            return RedditJSONAdapter().fetch(src)
        except Exception:  # noqa: BLE001
            return []

    def search_and_triage(
        self,
        db: Session,
        *,
        query: str,
        entity_id: str = "humble_solutions",
        scope: str = "all",
        auto_draft: bool = True,
        limit_per_source: int = 4,
    ) -> dict[str, Any]:
        """Search live public Q/A sources inside the app, score buyer intent, and draft replies."""
        raw_posts: list[IngestedPost] = []
        warnings: list[str] = []

        if scope in ("all", "hn", "linkedin", "founders"):
            try:
                raw_posts.extend(self._search_hn(query, limit=limit_per_source))
            except Exception as exc:  # noqa: BLE001
                warnings.append(f"HN Search: {str(exc)[:80]}")

        if scope in ("all", "quora", "tech", "stackoverflow"):
            try:
                raw_posts.extend(self._search_stackexchange(query, limit=limit_per_source))
            except Exception as exc:  # noqa: BLE001
                warnings.append(f"StackExchange: {str(exc)[:80]}")

        if scope in ("all", "web", "substack"):
            try:
                raw_posts.extend(self._search_google_rss(query, limit=limit_per_source))
            except Exception as exc:  # noqa: BLE001
                warnings.append(f"Web Signals: {str(exc)[:80]}")

        if scope in ("all", "reddit"):
            warnings.append("Reddit RSS/JSON disabled (Nov 2026 RSS shutdown); replaced in Phase 2 by Web Search API.")

        pipeline = Pillar3Pipeline()
        from core.ai.runner import HelperRunner
        from core.workflow.engine import WorkflowEngine

        runner = HelperRunner(db, entity_id)
        engine = WorkflowEngine(db, entity_id)
        min_score = pipeline._min_intent_score(db, entity_id)

        found_items: list[FoundThreadSummary] = []
        drafted_count = 0
        qualified_count = 0

        for post in raw_posts[:8]:
            existing = db.scalar(
                select(QAOpportunity).where(
                    QAOpportunity.entity_id == entity_id,
                    QAOpportunity.platform == post.platform,
                    QAOpportunity.external_id == post.external_id,
                )
            )
            if existing is not None:
                found_items.append(
                    FoundThreadSummary(
                        external_id=existing.external_id,
                        platform=existing.platform,
                        channel_label=post.channel_label or existing.platform,
                        title=existing.title,
                        body=existing.body[:260],
                        url=existing.url,
                        author=existing.author,
                        intent_score=existing.intent_score,
                        drafted=existing.status == "drafted",
                        matched_service=existing.matched_service,
                        rationale=existing.triage_rationale,
                    )
                )
                continue

            try:
                _triaged, qualified, drafted = pipeline._process_post(
                    db=db,
                    runner=runner,
                    engine=engine,
                    entity_id=entity_id,
                    source_id=None,
                    post=post,
                    min_score=min_score,
                    remaining_draft_budget=5 if auto_draft else 0,
                )
            except Exception as exc:  # noqa: BLE001
                db.rollback()
                warnings.append(f"Skipped one thread ({str(exc).splitlines()[0][:80]})")
                continue
            saved = db.scalar(
                select(QAOpportunity).where(
                    QAOpportunity.entity_id == entity_id,
                    QAOpportunity.platform == post.platform,
                    QAOpportunity.external_id == post.external_id,
                )
            )
            if saved is not None:
                if qualified:
                    qualified_count += 1
                if drafted:
                    drafted_count += 1
                found_items.append(
                    FoundThreadSummary(
                        external_id=saved.external_id,
                        platform=saved.platform,
                        channel_label=post.channel_label or saved.platform,
                        title=saved.title,
                        body=saved.body[:260],
                        url=saved.url,
                        author=saved.author,
                        intent_score=saved.intent_score,
                        drafted=drafted,
                        matched_service=saved.matched_service,
                        rationale=saved.triage_rationale,
                    )
                )

        return {
            "query": query,
            "scope": scope,
            "searched_count": len(raw_posts),
            "qualified_count": qualified_count,
            "drafted_count": drafted_count,
            "warnings": warnings,
            "items": [it.model_dump() for it in found_items],
        }


def build_newbie_strategy_plan(db: Session, entity_id: str = "humble_solutions") -> StrategyPlanOutput:
    """Build a plain-English daily GTM plan & AI suggestions from live DB queues."""
    pending_count = len(
        db.scalars(
            scoped_select(InboxItemRecord, entity_id, InboxItemRecord.decision == "pending")
        ).all()
    )
    opps = db.scalars(
        select(QAOpportunity)
        .where(QAOpportunity.entity_id == entity_id)
        .order_by(QAOpportunity.id.desc())
        .limit(12)
    ).all()
    watchlists = db.scalars(
        select(QAWatchlist).where(QAWatchlist.entity_id == entity_id, QAWatchlist.is_negative.is_(False))
    ).all()
    trends = db.scalars(
        select(ContentTrend).where(ContentTrend.entity_id == entity_id).order_by(ContentTrend.created_at.desc()).limit(5)
    ).all()

    kb = KnowledgeBase()
    ent = kb.get_entity(entity_id)
    top_questions = [o.title for o in opps if o.intent_score >= 7][:3]

    recommended_kws = [
        "white label web developer",
        "shopify speed optimization",
        "website maintenance retainer",
        "need marketing agency seo",
        "looking for assignx workflow",
    ]
    existing_kws = {w.keyword.lower() for w in watchlists}
    fresh_kws = [kw for kw in recommended_kws if kw.lower() not in existing_kws][:4] or recommended_kws[:4]

    daily_steps = [
        {
            "step": "Step 1",
            "title": "Auto-Find Real Buyers Inside App",
            "description": "Click Auto-Find Buyers below or in Step 2 to pull live discussions across founders, tech forums, and web news without leaving this window.",
            "action_label": "Go to Auto-Find",
            "target_sub": "capture",
        },
        {
            "step": "Step 2",
            "title": f"Polish & Approve {pending_count} Ready Replies",
            "description": "AI already wrote helpful 90/10 replies with zero spam. Review them, adjust tone in 1 click, and copy or auto-post safely.",
            "action_label": "Open Reply Studio",
            "target_sub": "scripting",
        },
        {
            "step": "Step 3",
            "title": "Turn Buyer Questions Into Content",
            "description": f"Reuse real buyer pain points in YouTube Shorts, Instagram Reels, LinkedIn, and Twitter ({len(trends)} trending ideas ready).",
            "action_label": "Open Content Strategy",
            "target_sub": "dispatch",
        },
    ]

    content_ideas = top_questions if top_questions else [
        f"How {ent.name} cuts Shopify checkout load delays under 2s",
        "Why marketing agencies switch from freelancers to a white-label Tech AMC pod",
        "3 technical checks before paying for performance ads",
    ]

    return StrategyPlanOutput(
        headline=f"Simple 3-Step Daily Plan for {ent.name}",
        daily_steps=daily_steps,
        recommended_keywords=fresh_kws,
        content_ideas_from_qa=content_ideas,
        competitor_focus="Track 3 competitor agencies in 2. Content -> Competitor Spy to copy proven 2.5x viral hooks cleanly in your own words.",
        auto_reply_tip="Reddit OAuth & Discord allow safe auto-posting (max 5/day, 30 min gap). For LinkedIn, Quora, and FB Groups, use 1-Click Approve & Copy so your accounts stay 100% ban-free.",
    )
