"""Deterministic multi-platform fixture feed for testing Pillar 3 end-to-end offline."""

from __future__ import annotations

from datetime import datetime, timezone

from core.db.models import QASource
from pillars.communities.adapters.base import BaseQAAdapter, IngestedPost

SEED_POSTS: list[dict[str, str]] = [
    {
        "external_id": "demo_reddit_agency_1",
        "platform": "reddit",
        "channel_label": "r/agency",
        "url": "https://www.reddit.com/r/agency/comments/demo_agency_1",
        "author": "marcus_growth_uk",
        "title": "Looking for a reliable white-label dev partner for client website & landing builds",
        "body": (
            "We run an 8-person SEO and paid media agency in London. Freelancers keep dropping the ball "
            "on client WordPress/Next.js builds and ongoing maintenance. Looking for an outsourcing tech partner "
            "who can handle overflow development and post-launch AMC reliably."
        ),
    },
    {
        "external_id": "demo_reddit_amc_2",
        "platform": "reddit",
        "channel_label": "r/smallbusiness",
        "url": "https://www.reddit.com/r/smallbusiness/comments/demo_amc_2",
        "author": "sarah_dtc_ca",
        "title": "Our Shopify & landing site keeps slowing down after our contractor disappeared",
        "body": (
            "Toronto-based skincare brand here. Page speed tanked (Core Web Vitals failing on mobile) and "
            "checkout plugins conflict whenever anything updates. Need ongoing website maintenance on a monthly retainer."
        ),
    },
    {
        "external_id": "demo_linkedin_roas_3",
        "platform": "linkedin",
        "channel_label": "LinkedIn Founder Group",
        "url": "https://www.linkedin.com/feed/update/demo_roas_3",
        "author": "david_b2b_us",
        "title": "Meta & Google Ads clicks are up, why did our qualified demo rate drop below 1%?",
        "body": (
            "We are spending $12k/month on performance marketing in Austin, US, but leads bounce off our main site. "
            "Not sure whether we need a website redesign, technical SEO cleanup, or better ad-to-landing conversion alignment."
        ),
    },
    {
        "external_id": "demo_quora_mvp_4",
        "platform": "quora",
        "channel_label": "Quora SaaS & Startups",
        "url": "https://www.quora.com/demo-how-to-rebuild-legacy-b2b-site",
        "author": "melbourne_ops",
        "title": "How should an Australian SMB rebuild an outdated website without losing existing SEO rankings?",
        "body": (
            "Our 6-year-old B2B service website brings organic leads in Melbourne, but looks dated and converts poorly. "
            "Looking for a dev + SEO approach that keeps traffic intact while upgrading portfolio and conversion pages."
        ),
    },
    {
        "external_id": "demo_discord_tech_5",
        "platform": "discord",
        "channel_label": "Discord #founders-help",
        "url": "https://discord.com/channels/demo/help/5",
        "author": "liam_eu",
        "title": "Anyone know how to stop WordPress sites getting hacked after launch?",
        "body": (
            "Two client sites in Berlin got hit with redirect malware this month because nobody maintained backups "
            "or security patches after launch. Should we set up a monthly tech AMC retainer?"
        ),
    },
    {
        "external_id": "demo_reddit_noise_6",
        "platform": "reddit",
        "channel_label": "r/SaaS",
        "url": "https://www.reddit.com/r/SaaS/comments/demo_noise_6",
        "author": "spam_bot_99",
        "title": "Self-Promotion Sunday: upvote if you agree coffee is fuel for startups meme!",
        "body": "Check out my free course giveaway and meme dump! Upvote if you agree.",
    },
]


class FixtureAdapter(BaseQAAdapter):
    """Supplies realistic multi-platform Q/A posts for deterministic E2E runs."""

    def fetch(self, source: QASource) -> list[IngestedPost]:  # noqa: ARG002
        now = datetime.now(timezone.utc)
        return [
            IngestedPost(
                external_id=row["external_id"],
                platform=row["platform"],
                url=row["url"],
                author=row["author"],
                title=row["title"],
                body=row["body"],
                channel_label=row["channel_label"],
                discovered_at=now,
                raw_payload={"fixture": True},
            )
            for row in SEED_POSTS
        ]
