"""Govt Tenders (Sprint 10): GeM / CPPP bids, Tender Reader on the bid PDF, vault pass/fail, Bid / Skip, reminders.

Find (GeM via Apify when connected, else practice; CPPP practice) -> Read (regex reader with page quotes, AI only
for missed fields and only when quoted) -> Check (client_documents vault, pass / fail / unknown per rule) ->
Decide (Ops: Bid or Skip with a reason, L2) -> Prepare (bid pack) -> Submit (always by hand on GeM, L1, logged
as a manual Send with the bid reference) -> Track (L1 price, winner, our rank, gap vs L1 by category).

Nothing in this package ever submits a bid.
"""

from pillar4_outbound.tenders_flow.common import PILLAR, TASK, WORKFLOW

__all__ = ["PILLAR", "TASK", "WORKFLOW"]
