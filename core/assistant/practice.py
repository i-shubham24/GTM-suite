"""Practice agent: maps plain-language requests to one tool with clear keyword rules.

Used when the Claude connector is not real and healthy. Rules are checked top to bottom;
the first match wins, so the more specific (and the safety) rules come first.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Callable

from core.assistant.tools import resolve_role, resolve_workflow


@dataclass
class Intent:
    tool: str
    args: dict[str, Any]
    rule: str


def _has(text: str, *words: str) -> bool:
    return any(w in text for w in words)


def _item_id(text: str) -> int | None:
    m = re.search(r"(?:#|item\s*#?|number\s*|no\.?\s*|id\s*)(\d+)", text) or re.search(r"\b(\d+)\b", text)
    return int(m.group(1)) if m else None


def _after(text: str, *verbs: str) -> str:
    for v in verbs:
        idx = text.find(v)
        if idx >= 0:
            return text[idx + len(v):]
    return text


def _person(text: str, names: list[str]) -> str | None:
    for n in names:
        first = n.lower().split(" ")[0] if n else ""
        if first and re.search(rf"\b{re.escape(first)}\b", text):
            return first
    return None


Rule = tuple[str, Callable[[str, list[str]], Intent | None]]


def _rule_stop_all(t: str, _n: list[str]) -> Intent | None:
    if _has(t, "stop all", "stop sending", "kill switch on", "halt all", "stop everything", "emergency stop", "stopall"):
        return Intent("stop_all_sending", {}, "stop_all")
    return None


def _rule_resume_all(t: str, _n: list[str]) -> Intent | None:
    if _has(t, "resume sending", "resume all sending", "start sending again", "turn sending back on", "kill switch off", "resume all", "unstop"):
        return Intent("resume_sending", {}, "resume_all")
    return None


def _rule_pause(t: str, _n: list[str]) -> Intent | None:
    if re.search(r"\bpause\b", t) and not _has(t, "paused?", "what is paused", "which"):
        return Intent("pause_workflow", {"workflow": resolve_workflow(_after(t, "pause")) or ""}, "pause")
    return None


def _rule_resume(t: str, _n: list[str]) -> Intent | None:
    if re.search(r"\b(resume|unpause|restart)\b", t):
        return Intent("resume_workflow", {"workflow": resolve_workflow(_after(t, "unpause", "resume", "restart")) or ""}, "resume")
    return None


def _rule_approve(t: str, _n: list[str]) -> Intent | None:
    if re.search(r"\bapprove\b", t):
        args: dict[str, Any] = {"inbox_id": _item_id(t)}
        if _has(t, "send", "publish", "post it"):
            args["send_now"] = True
        return Intent("inbox_approve", args, "approve")
    return None


def _rule_reject(t: str, _n: list[str]) -> Intent | None:
    if re.search(r"\b(reject|decline|discard)\b", t):
        return Intent("inbox_reject", {"inbox_id": _item_id(t)}, "reject")
    return None


def _rule_run(t: str, _n: list[str]) -> Intent | None:
    if re.search(r"\brun\b", t) and _has(t, " now", "workflow", "run the", "run "):
        wf = resolve_workflow(_after(t, "run"))
        if wf:
            return Intent("run_workflow_now", {"workflow": wf}, "run_workflow")
    return None


def _rule_money(t: str, _n: list[str]) -> Intent | None:
    if _has(t, "money", "mrr", "revenue", "cash", "renewal", "payout", "commission", "how much", "earning", "spend"):
        return Intent("money_overview", {}, "money")
    return None


def _rule_controls(t: str, _n: list[str]) -> Intent | None:
    if _has(t, "is sending stopped", "what is paused", "which workflows are paused", "kill switch status", "safety switch", "paused?", "is anything paused"):
        return Intent("controls_status", {}, "controls")
    return None


def _rule_today(t: str, names: list[str]) -> Intent | None:
    if _has(t, "task", "to do", "todo", "what should i do", "what do i do", "my day", "today's list", "my list", "plan for today"):
        args: dict[str, Any] = {}
        person = _person(t, names)
        if person:
            args["person"] = person
        else:
            role = resolve_role(t)
            if role:
                args["role"] = role
        return Intent("today_tasks", args, "today")
    return None


def _rule_inbound(t: str, _n: list[str]) -> Intent | None:
    if _has(t, "inbound", "form lead", "website lead", "breach", "sla", "reply window", "late repl", "came in", "new enquir", "new inquir"):
        return Intent("inbound_list_leads", {}, "inbound")
    return None


def _rule_inbox(t: str, _n: list[str]) -> Intent | None:
    if _has(t, "inbox", "pending", "approval", "waiting for me", "to approve", "needs review", "review queue"):
        return Intent("inbox_summary", {}, "inbox")
    return None


def _rule_communities(t: str, _n: list[str]) -> Intent | None:
    community = _has(t, "communit", "reddit", "quora", "forum", "thread", "q&a")
    if not community:
        return None
    if _has(t, "repl", "draft", "answer"):
        state = "posted" if _has(t, "posted") else ("skipped" if _has(t, "skipped") else "open")
        return Intent("communities_list_replies", {"state": state}, "community_replies")
    if _has(t, "find", "search", "scan", "look for", "hunt", "new"):
        return Intent("communities_find_threads", {}, "community_find")
    return Intent("communities_list_threads", {"status": "all" if _has(t, " all") else "open"}, "community_list")


def _rule_jobs(t: str, _n: list[str]) -> Intent | None:
    if _has(t, "proposal", "bid"):
        state = "submitted" if _has(t, "submitted") else ("skipped" if _has(t, "skipped") else "open")
        return Intent("jobs_list_proposals", {"state": state}, "proposals")
    if _has(t, "job", "upwork", "freelancer", "fiverr", "gig"):
        return Intent("jobs_scan", {}, "jobs_scan")
    return None


def _rule_outbound(t: str, _n: list[str]) -> Intent | None:
    if _has(t, "campaign", "sequence"):
        return Intent("outbound_campaign_status", {}, "campaigns")
    if _has(t, "outbound repl", "email repl", "who replied", "replies to our email", "cold email repl", "prospect repl"):
        return Intent("outbound_list_replies", {}, "outbound_replies")
    if _has(t, "lead", "prospect", "outbound"):
        return Intent("outbound_list_leads", {"verified_only": _has(t, "verified")}, "outbound_leads")
    return None


def _rule_content(t: str, _n: list[str]) -> Intent | None:
    if _has(t, "topic", "what should we post", "content idea", "video idea", "post idea"):
        return Intent("content_rank_topics", {}, "topics")
    if _has(t, "scheduled", "calendar", "upcoming post", "posts going out", "schedule"):
        return Intent("content_list_scheduled", {}, "scheduled_posts")
    return None


def _rule_automation(t: str, _n: list[str]) -> Intent | None:
    if _has(t, "automation level", "accuracy", "spot check", "spot-check", " l1 ", " l2 ", " l3 ", "autopilot level", "how automated"):
        return Intent("automation_levels", {}, "automation")
    return None


def _rule_followups(t: str, _n: list[str]) -> Intent | None:
    if _has(t, "follow-up", "follow up", "followup", "stale deal", "renewal", "deals waiting", "chase"):
        return Intent("deals_followups", {}, "followups")
    return None


def _rule_tenders(t: str, _n: list[str]) -> Intent | None:
    if _has(t, "tender", "gem ", "gem bid", "cppp", "government", "govt"):
        view = "decide" if _has(t, "decide", "bid or skip", "waiting") else ("preparing" if _has(t, "deadline", "due", "prepar", "pack") else ("submitted" if _has(t, "submitted", "won", "lost") else "open"))
        return Intent("tenders_list_bids", {"view": view}, "tenders")
    return None


def _rule_offline(t: str, _n: list[str]) -> Intent | None:
    if _has(t, "shop", "visit", "offline", " qr", "agency", "agencies", "walk-in", "local business"):
        return Intent("offline_overview", {}, "offline")
    return None


RULES: list[Rule] = [
    ("stop_all", _rule_stop_all),
    ("resume_all", _rule_resume_all),
    ("controls", _rule_controls),
    ("pause", _rule_pause),
    ("resume", _rule_resume),
    ("approve", _rule_approve),
    ("reject", _rule_reject),
    ("run_workflow", _rule_run),
    ("automation", _rule_automation),
    ("followups", _rule_followups),
    ("tenders", _rule_tenders),
    ("offline", _rule_offline),
    ("money", _rule_money),
    ("today", _rule_today),
    ("inbound", _rule_inbound),
    ("communities", _rule_communities),
    ("jobs", _rule_jobs),
    ("outbound", _rule_outbound),
    ("content", _rule_content),
    ("inbox", _rule_inbox),
]


def match_intent(message: str, teammate_names: list[str] | None = None) -> Intent | None:
    text = " " + " ".join((message or "").lower().split()) + " "
    names = teammate_names or []
    for _name, fn in RULES:
        hit = fn(text, names)
        if hit is not None:
            return hit
    return None


HELP_TEXT = (
    "I can: find community threads, list threads or replies; scan jobs, list proposals; list outbound leads, "
    "campaigns and replies; rank content topics, list scheduled posts; list inbound leads and late replies; "
    "show today's tasks for a person or role; summarise the Inbox; approve or reject an item by number; "
    "pause or resume a workflow; stop or resume all sending; show the money overview and deal follow-ups; "
    "list tender bids and deadlines; show offline shops, visits and agencies; show automation levels and spot-checks; "
    "run a workflow now."
)
