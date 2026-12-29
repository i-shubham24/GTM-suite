"""Pillar 1 Live Freelance & Contract Job Feed Watcher (Upwork RSS / Remotive / HN Jobs)."""

from __future__ import annotations

import hashlib
import xml.etree.ElementTree as ET
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from core.db.models import ApprovalItem
from pillar1_listings.interfaces import JobListing
from pillar1_listings.scorer import ListingScorer


class PlatformFeedWatcher:
    """Fetches public contract listings, deduplicates per client, scores fit, and queues bids."""

    def _fetch_custom_rss(self, feed_url: str, limit: int = 4) -> list[JobListing]:
        if not feed_url.startswith("http"):
            return []
        resp = httpx.get(
            feed_url,
            timeout=10.0,
            follow_redirects=True,
            headers={"User-Agent": "GTMSuiteJobWatcher/0.1"},
        )
        resp.raise_for_status()
        root = ET.fromstring(resp.text)
        items: list[JobListing] = []
        platform = "upwork" if "upwork" in feed_url.lower() else "freelancer" if "freelancer" in feed_url.lower() else "upwork"

        # Support both RSS <item> and Atom <entry>
        nodes = root.findall(".//item") or root.findall(".//{http://www.w3.org/2005/Atom}entry")
        for node in nodes[:limit]:
            title = (node.findtext("title") or node.findtext("{http://www.w3.org/2005/Atom}title") or "").strip()
            link = (node.findtext("link") or "").strip()
            if not link:
                link_el = node.find("{http://www.w3.org/2005/Atom}link")
                if link_el is not None:
                    link = str(link_el.attrib.get("href", "")).strip()
            desc = (
                node.findtext("description")
                or node.findtext("{http://www.w3.org/2005/Atom}summary")
                or node.findtext("{http://www.w3.org/2005/Atom}content")
                or title
            ).strip()
            if not title:
                continue
            ext_id = hashlib.sha256(f"{feed_url}:{link or title}".encode("utf-8")).hexdigest()[:16]
            items.append(
                JobListing(
                    platform=platform,  # type: ignore[arg-type]
                    external_id=f"rss_{ext_id}",
                    title=title[:200],
                    description=desc[:2000],
                    budget_label="Feed Match",
                    client_region="Global",
                    url=link,
                )
            )
        return items

    def _fetch_remotive(self, query: str, limit: int = 3) -> list[JobListing]:
        resp = httpx.get(
            "https://remotive.com/api/remote-jobs",
            params={"search": query, "limit": limit},
            timeout=10.0,
            headers={"User-Agent": "GTMSuiteJobWatcher/0.1"},
        )
        resp.raise_for_status()
        jobs = resp.json().get("jobs", []) or []
        out: list[JobListing] = []
        for job in jobs[:limit]:
            title = str(job.get("title", "")).strip()
            if not title:
                continue
            out.append(
                JobListing(
                    platform="upwork",
                    external_id=f"remotive_{job.get('id', abs(hash(title)))}",
                    title=title[:200],
                    description=f"{job.get('company_name', '')}: {str(job.get('description', ''))[:1500]}",
                    budget_label=str(job.get("salary") or "Contract / Retainer"),
                    client_region=str(job.get("candidate_required_location") or "Worldwide"),
                    url=str(job.get("url") or ""),
                )
            )
        return out

    def _fetch_hn_jobs(self, query: str, limit: int = 3) -> list[JobListing]:
        resp = httpx.get(
            "https://hn.algolia.com/api/v1/search_by_date",
            params={"query": query, "tags": "job", "hitsPerPage": limit},
            timeout=10.0,
        )
        resp.raise_for_status()
        hits = resp.json().get("hits", []) or []
        out: list[JobListing] = []
        for h in hits[:limit]:
            title = str(h.get("title") or "").strip()
            if not title:
                continue
            oid = str(h.get("objectID") or abs(hash(title)))
            out.append(
                JobListing(
                    platform="toptal",
                    external_id=f"hnjob_{oid}",
                    title=title[:200],
                    description=str(h.get("story_text") or title)[:1500],
                    budget_label="YC / Startup Contract",
                    client_region="US / Remote",
                    url=str(h.get("url") or f"https://news.ycombinator.com/item?id={oid}"),
                )
            )
        return out

    def watch_and_score(
        self,
        db: Session,
        *,
        entity_id: str = "humble_solutions",
        query: str = "nextjs shopify seo automation",
        feed_url: str = "",
        limit: int = 4,
        force_llm_mode: str | None = None,
    ) -> dict[str, Any]:
        candidates: list[JobListing] = []
        warnings: list[str] = []

        if feed_url.strip():
            try:
                candidates.extend(self._fetch_custom_rss(feed_url.strip(), limit=limit))
            except Exception as exc:  # noqa: BLE001
                warnings.append(f"Custom RSS feed failed: {str(exc)[:80]}")

        if not feed_url.strip() or len(candidates) < limit:
            try:
                candidates.extend(self._fetch_remotive(query, limit=max(2, limit // 2)))
            except Exception as exc:  # noqa: BLE001
                warnings.append(f"Remotive feed notice: {str(exc)[:80]}")
            try:
                candidates.extend(self._fetch_hn_jobs(query, limit=max(2, limit // 2)))
            except Exception as exc:  # noqa: BLE001
                warnings.append(f"HN Jobs notice: {str(exc)[:80]}")

        scorer = ListingScorer(db, force_llm_mode=force_llm_mode)
        scored_items: list[dict[str, Any]] = []
        queued_count = 0
        skipped_duplicates = 0

        for job in candidates[:limit]:
            source_ref = f"{job.platform}:{job.external_id}"
            existing = db.scalar(
                select(ApprovalItem).where(
                    ApprovalItem.entity_id == entity_id,
                    ApprovalItem.source_ref == source_ref,
                )
            )
            if existing is not None:
                skipped_duplicates += 1
                continue
            try:
                draft = scorer.score_and_draft(job, entity_id=entity_id, queue_for_approval=True)
                if draft.fit_score >= 7:
                    queued_count += 1
                scored_items.append(
                    {
                        "platform": job.platform,
                        "external_id": job.external_id,
                        "title": job.title,
                        "url": job.url,
                        "fit_score": draft.fit_score,
                        "matched_service": draft.matched_service,
                        "amc_upsell_angle": draft.amc_upsell_angle,
                    }
                )
            except Exception as exc:  # noqa: BLE001
                db.rollback()
                warnings.append(f"Skipped listing ({str(exc).splitlines()[0][:70]})")

        return {
            "query": query,
            "fetched_count": len(candidates[:limit]),
            "scored_count": len(scored_items),
            "queued_count": queued_count,
            "skipped_duplicates": skipped_duplicates,
            "warnings": warnings,
            "items": scored_items,
        }
