"""Pillar 3 Communities / Q&A (Sprint 6): search, don't scrape.

Find (web search API with watchlists) -> Check (rule traps + lead_checker_threads) -> Write
(reply_writer + community validators) -> Inbox -> human posts (L1, always manual) -> live URL
recorded as a manual Send -> reply tracker at 24 h / 72 h -> Deals, digest and content topics.

Nothing in this package ever posts to a community.
"""

from pillars.communities.communities.common import PILLAR, TASK_KEY, WORKFLOW

__all__ = ["PILLAR", "TASK_KEY", "WORKFLOW"]
