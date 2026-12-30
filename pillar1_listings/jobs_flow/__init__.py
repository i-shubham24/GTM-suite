"""Pillar 1 Freelance platforms (Sprint 4): find jobs, score them, draft proposals, track wins, write profiles.

Find (Freelancer API, Upwork/Fiverr alert emails, job boards labelled honestly) -> Check (rule traps +
lead_checker_jobs + budget/region/client-history signals) -> Write (bid_writer with a real case study,
AMC upsell and one question) -> Inbox (L2 approve) -> a person submits on the platform (L1, always manual)
-> proposal URL recorded as a manual Send -> viewed / replied / interview / hired / lost -> win rate.

Nothing in this package ever submits a proposal or edits a platform profile.
"""

from pillar1_listings.jobs_flow.common import PILLAR, TASK_PROPOSAL, TASK_SCAN, WORKFLOW

__all__ = ["PILLAR", "TASK_PROPOSAL", "TASK_SCAN", "WORKFLOW"]
