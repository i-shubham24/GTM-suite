"""Section C manual-work inventory: the 18 GTM tasks the tool automates, with levels and time saved.

Hours are the plan's estimates; the Sprint 0 time audit (``time_logs``) replaces them with real numbers.
``minutes_saved_per_action`` feeds the "hours saved this week" figure on the AI Accuracy view.
"""

from __future__ import annotations

from typing import Any

# Each entry: key, label, owner (Section B role number), est hrs/week before + after, target level,
# default level (L2 for sends, L1 where a human must act on the platform), minutes saved per action,
# default confidence threshold, and the accuracy bar to reach L3.
# Section B role numbers used in TASKS["owner"]; 0 means the whole team.
OWNER_ROLE_LABELS: dict[int, str] = {
    0: "Whole team",
    1: "Founder",
    2: "Sales",
    3: "Freelance",
    4: "Content & Communities",
    5: "Ops & Inbound",
}


def owner_label(owner: Any) -> str:
    """Readable role name for a task owner number (falls back to the raw value as text)."""
    try:
        return OWNER_ROLE_LABELS.get(int(owner), str(owner))
    except (TypeError, ValueError):
        return str(owner or "")


TASKS: list[dict[str, Any]] = [
    {"key": "job_scanning", "label": "Scanning Upwork / Fiverr / Freelancer for jobs", "owner": 3, "hours_before": 7.0, "hours_after": 1.0, "target_level": "L3", "default_level": "L2", "minutes_saved_per_action": 2, "threshold": 0.8, "bar": "fit score within 1 of human label on 85%; bad-fit rejection 95%"},
    {"key": "proposal_writing", "label": "Writing proposals", "owner": 3, "hours_before": 6.0, "hours_after": 2.5, "target_level": "L2", "default_level": "L1", "minutes_saved_per_action": 15, "threshold": 0.8, "bar": "60% approved with light edits"},
    {"key": "inbound_reply", "label": "Replying to inbound leads", "owner": 5, "hours_before": 4.0, "hours_after": 1.0, "target_level": "L3", "default_level": "L2", "minutes_saved_per_action": 10, "threshold": 0.85, "bar": "0 guardrail breaks in 50 test messages"},
    {"key": "lead_list_building", "label": "Building lead lists (research, finding emails)", "owner": 2, "hours_before": 6.0, "hours_after": 0.5, "target_level": "L3", "default_level": "L2", "minutes_saved_per_action": 5, "threshold": 0.8, "bar": "ICP score within 1 on 85%; 0 unverified emails"},
    {"key": "cold_sequences", "label": "Writing and sending cold sequences", "owner": 2, "hours_before": 5.0, "hours_after": 1.5, "target_level": "L3", "default_level": "L2", "minutes_saved_per_action": 8, "threshold": 0.85, "bar": "70% first emails approved without edit"},
    {"key": "reply_sorting", "label": "Reading and sorting email replies", "owner": 2, "hours_before": 3.0, "hours_after": 0.5, "target_level": "L3", "default_level": "L2", "minutes_saved_per_action": 2, "threshold": 0.9, "bar": "95% correct; unsubscribe 100%"},
    {"key": "crm_logging", "label": "Updating CRM / logging activity", "owner": 0, "hours_before": 3.0, "hours_after": 0.3, "target_level": "L3", "default_level": "L2", "minutes_saved_per_action": 2, "threshold": 0.9, "bar": "98% correct deal matching"},
    {"key": "pre_call_research", "label": "Pre-call research", "owner": 2, "hours_before": 2.0, "hours_after": 0.2, "target_level": "L3", "default_level": "L2", "minutes_saved_per_action": 20, "threshold": 0.8, "bar": "facts only from sources, with links"},
    {"key": "call_followups", "label": "Call notes + follow-up emails", "owner": 2, "hours_before": 2.0, "hours_after": 0.5, "target_level": "L2", "default_level": "L2", "minutes_saved_per_action": 15, "threshold": 0.8, "bar": "80% approved with light edits"},
    {"key": "community_scanning", "label": "Scanning communities for buyer questions", "owner": 4, "hours_before": 5.0, "hours_after": 1.5, "target_level": "L3", "default_level": "L1", "minutes_saved_per_action": 3, "threshold": 0.8, "bar": "trap rejection 95%"},
    {"key": "content_scripts", "label": "Content ideas + scripts", "owner": 4, "hours_before": 4.0, "hours_after": 1.5, "target_level": "L2", "default_level": "L2", "minutes_saved_per_action": 30, "threshold": 0.8, "bar": "70% approved with light edits"},
    {"key": "video_editing", "label": "Video editing, captions, thumbnails", "owner": 4, "hours_before": 6.0, "hours_after": 1.5, "target_level": "L2", "default_level": "L2", "minutes_saved_per_action": 60, "threshold": 0.8, "bar": "80% approved first time"},
    {"key": "social_posting", "label": "Posting to 6 social platforms", "owner": 4, "hours_before": 2.0, "hours_after": 0.1, "target_level": "L3", "default_level": "L2", "minutes_saved_per_action": 10, "threshold": 0.9, "bar": "100% posted = confirmed"},
    {"key": "tender_scanning", "label": "Searching tenders + reading tender PDFs", "owner": 5, "hours_before": 4.0, "hours_after": 1.0, "target_level": "L3", "default_level": "L1", "minutes_saved_per_action": 20, "threshold": 0.85, "bar": "field accuracy 90% on 25 checked bids"},
    {"key": "weekly_reporting", "label": "Weekly numbers / reporting", "owner": 1, "hours_before": 2.0, "hours_after": 0.0, "target_level": "L3", "default_level": "L2", "minutes_saved_per_action": 60, "threshold": 0.95, "bar": "numbers match DB 100%"},
    {"key": "stale_deal_chasing", "label": "Chasing stale deals, AMC renewals", "owner": 1, "hours_before": 1.5, "hours_after": 0.3, "target_level": "L3", "default_level": "L2", "minutes_saved_per_action": 10, "threshold": 0.85, "bar": "100% of due items flagged"},
    {"key": "partner_commissions", "label": "Partner commission tracking", "owner": 5, "hours_before": 1.0, "hours_after": 0.1, "target_level": "L3", "default_level": "L2", "minutes_saved_per_action": 10, "threshold": 0.95, "bar": "100% match to deals"},
    {"key": "case_studies", "label": "Case studies / portfolio updates", "owner": 1, "hours_before": 1.0, "hours_after": 0.3, "target_level": "L2", "default_level": "L2", "minutes_saved_per_action": 45, "threshold": 0.8, "bar": "0 invented numbers"},
]

TASK_KEYS: tuple[str, ...] = tuple(t["key"] for t in TASKS)
TASKS_BY_KEY: dict[str, dict[str, Any]] = {t["key"]: t for t in TASKS}
VALID_LEVELS: tuple[str, ...] = ("L1", "L2", "L3")

# Workflow -> task for the draft/send step, and helper -> task for the accuracy view.
WORKFLOW_TASK: dict[str, str] = {
    "jobs_find_check": "proposal_writing",
    "communities_find_check": "community_scanning",
    "outbound_lead_find": "cold_sequences",
    "outbound_reply_sorter": "reply_sorting",
    "inbound_desk": "inbound_reply",
    "tenders_find_read": "tender_scanning",
    "content_competitor_watch": "content_scripts",
    "content_results_reader": "weekly_reporting",
    "offline_shop_scan": "lead_list_building",
    "daily_planner": "crm_logging",
    "money_weekly_report": "weekly_reporting",
    "money_followups": "stale_deal_chasing",
    "money_commissions": "partner_commissions",
    "money_case_studies": "case_studies",
}

HELPER_TASK: dict[str, str] = {
    "lead_checker_jobs": "job_scanning",
    "bid_writer": "proposal_writing",
    "inbound_replier": "inbound_reply",
    "lead_checker_companies": "lead_list_building",
    "email_writer": "cold_sequences",
    "reply_sorter": "reply_sorting",
    "call_prep": "pre_call_research",
    "call_summary": "call_followups",
    "lead_checker_threads": "community_scanning",
    "reply_writer": "community_scanning",
    "script_writer": "content_scripts",
    "hook_checker": "content_scripts",
    "fact_checker": "content_scripts",
    "tender_reader": "tender_scanning",
    "weekly_report": "weekly_reporting",
    "stuck_deal_watcher": "stale_deal_chasing",
    "case_study_writer": "case_studies",
    "profile_writer": "proposal_writing",
}

# Scanning tasks count Finds checked (not Inbox approvals) when estimating time saved.
SCAN_TASK_PILLAR: dict[str, str] = {
    "job_scanning": "jobs",
    "community_scanning": "communities",
    "lead_list_building": "outbound",
    "tender_scanning": "tenders",
}


def task_for_workflow(workflow: str) -> str:
    return WORKFLOW_TASK.get(workflow or "", "")


def default_level(task_key: str) -> str:
    return str(TASKS_BY_KEY.get(task_key, {}).get("default_level", "L2"))


def default_threshold(task_key: str) -> float:
    return float(TASKS_BY_KEY.get(task_key, {}).get("threshold", 0.8))
