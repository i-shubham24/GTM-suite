"""Assistant tools built on the new pillar flows.

Every tool:
- has a JSON schema (used by the real Claude tool loop and by the practice agent),
- is scoped to the active client (client_id never comes from the model),
- reports only numbers it read back from the service it called.

Tools with `side_effect=True` never run directly. They first return a pending action
(summary + exact effect) and only run after the person confirms with a single-use token,
through the same service functions the dashboard buttons use.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

from sqlalchemy import desc
from sqlalchemy.orm import Session

from core.models.scope import require_client_id, scoped_select


def _clean(text: str) -> str:
    """No em dashes or double dashes in anything we show."""
    out = str(text or "").replace("\u2014", ", ").replace("\u2013", "-")
    while "--" in out:
        out = out.replace("--", "-")
    return " ".join(out.split())


@dataclass
class AssistantContext:
    db: Session
    client_id: str
    user: str = "operator"


@dataclass
class ToolResult:
    text: str
    status: str = "ok"  # ok | skipped | error
    title: str = ""
    items: list[dict[str, Any]] = field(default_factory=list)  # short rows for the result card
    data: dict[str, Any] = field(default_factory=dict)  # compact facts for the model
    nav: dict[str, str] | None = None
    chips: list[str] = field(default_factory=list)

    def for_model(self) -> dict[str, Any]:
        return {"status": self.status, "result": self.text, "data": self.data, "items": self.items[:10]}


@dataclass
class Preview:
    summary: str
    effect: str
    warnings: list[str] = field(default_factory=list)


@dataclass
class ToolDef:
    name: str
    description: str
    schema: dict[str, Any]
    handler: Callable[[AssistantContext, dict[str, Any]], ToolResult]
    side_effect: bool = False
    preview: Callable[[AssistantContext, dict[str, Any]], Preview] | None = None
    pillar: str = "shared"


class ToolInputError(ValueError):
    """Bad or missing input from the request (not a server error)."""


def _schema(props: dict[str, Any] | None = None, required: list[str] | None = None) -> dict[str, Any]:
    return {"type": "object", "properties": props or {}, "required": required or [], "additionalProperties": False}


def _int(args: dict[str, Any], key: str, default: int | None = None, lo: int | None = None, hi: int | None = None) -> int | None:
    raw = args.get(key, default)
    if raw is None or raw == "":
        return default
    try:
        val = int(raw)
    except (TypeError, ValueError) as exc:
        raise ToolInputError(f"'{key}' must be a whole number.") from exc
    if lo is not None:
        val = max(lo, val)
    if hi is not None:
        val = min(hi, val)
    return val


def _plural(n: int, word: str, many: str | None = None) -> str:
    return f"{n} {word if n == 1 else (many or word + 's')}"


# ---------------------------------------------------------------- workflow names

WORKFLOW_LABELS: dict[str, str] = {
    "jobs_find_check": "Job finder",
    "communities_find_check": "Community finder",
    "content_competitor_watch": "Competitor watch",
    "content_results_reader": "Content results reader",
    "outbound_lead_find": "Outbound lead finder",
    "outbound_reply_sorter": "Outbound reply sorter",
    "tenders_find_read": "Tender finder",
    "offline_shop_scan": "Local shop finder",
    "inbound_desk": "Inbound desk",
    "daily_planner": "Daily planner",
    "communities_finder": "Community finder (scheduled)",
    "gmail_ingest": "Gmail reader",
    "calendar_sync": "Calendar sync",
    "money_weekly_report": "Weekly money report",
    "money_followups": "Deal follow-ups",
    "money_commissions": "Partner commissions",
    "money_case_studies": "Case study writer",
}

# Plain words -> workflow key. Longer phrases are checked first.
WORKFLOW_ALIASES: list[tuple[str, str]] = [
    ("reply sorter", "outbound_reply_sorter"),
    ("sort replies", "outbound_reply_sorter"),
    ("outbound replies", "outbound_reply_sorter"),
    ("lead finder", "outbound_lead_find"),
    ("outbound", "outbound_lead_find"),
    ("cold email", "outbound_lead_find"),
    ("competitor", "content_competitor_watch"),
    ("content results", "content_results_reader"),
    ("results reader", "content_results_reader"),
    ("content", "content_competitor_watch"),
    ("communit", "communities_find_check"),
    ("reddit", "communities_find_check"),
    ("quora", "communities_find_check"),
    ("thread", "communities_find_check"),
    ("upwork", "jobs_find_check"),
    ("freelanc", "jobs_find_check"),
    ("job", "jobs_find_check"),
    ("tender", "tenders_find_read"),
    ("gem", "tenders_find_read"),
    ("shop", "offline_shop_scan"),
    ("offline", "offline_shop_scan"),
    ("inbound", "inbound_desk"),
    ("daily plan", "daily_planner"),
    ("planner", "daily_planner"),
    ("weekly report", "money_weekly_report"),
    ("money report", "money_weekly_report"),
    ("follow-up", "money_followups"),
    ("followup", "money_followups"),
    ("follow up", "money_followups"),
    ("commission", "money_commissions"),
    ("case stud", "money_case_studies"),
    ("gmail", "gmail_ingest"),
    ("calendar", "calendar_sync"),
]


def all_workflows() -> dict[str, str]:
    from core.jobs.runner import WORKFLOW_PILLARS

    return dict(WORKFLOW_PILLARS)


def resolve_workflow(text: str) -> str | None:
    """Exact workflow key, or the first plain-language alias found in the text."""
    raw = (text or "").strip().lower()
    if not raw:
        return None
    known = all_workflows()
    if raw in known:
        return raw
    for key in known:
        if key in raw:
            return key
    for alias, key in WORKFLOW_ALIASES:
        if alias in raw and key in known:
            return key
    return None


def _workflow_arg(args: dict[str, Any]) -> str:
    wf = resolve_workflow(str(args.get("workflow") or ""))
    if not wf:
        names = ", ".join(sorted(all_workflows()))
        raise ToolInputError(f"Which workflow? Known workflows: {names}.")
    return wf


def _label(wf: str) -> str:
    return WORKFLOW_LABELS.get(wf, wf.replace("_", " "))


# ---------------------------------------------------------------- communities


def t_communities_find_threads(ctx: AssistantContext, args: dict[str, Any]) -> ToolResult:
    from pillars.communities.communities.finder import run_finder

    res = run_finder(ctx.db, ctx.client_id, trigger="assistant", max_queries=_int(args, "max_queries", None, 0, 500))
    counts = res.get("counts", res) if isinstance(res, dict) else {}
    summary = str((res or {}).get("summary") or "")
    status = str((res or {}).get("status") or "completed")
    mode = str(counts.get("mode", "practice"))
    text = summary or (
        f"Community finder ran {counts.get('queries', 0)} searches: {counts.get('new_finds', 0)} new threads, "
        f"{counts.get('qualified', 0)} good fits, {counts.get('drafted', 0)} replies drafted."
    )
    return ToolResult(
        text=_clean(text),
        status="ok" if status in ("completed", "ok") else "skipped",
        title="Community finder",
        data={k: counts.get(k) for k in ("queries", "new_finds", "qualified", "skipped", "drafted", "duplicates", "budget_used", "budget_cap") if k in counts},
        chips=[f"search: {mode}"],
        nav={"domain": "qa_websites", "subOption": "threads"},
    )


def _thread_rows(ctx: AssistantContext, *, status: str, min_score: int | None, limit: int) -> tuple[list[dict[str, Any]], dict[str, int], int]:
    from core.db.models import FindRecord, OpportunityRecord

    db, cid = ctx.db, ctx.client_id
    finds = db.scalars(scoped_select(FindRecord, cid, FindRecord.pillar == "communities").order_by(FindRecord.id.desc()).limit(1000)).all()
    opps = {o.find_id: o for o in db.scalars(scoped_select(OpportunityRecord, cid, OpportunityRecord.pillar == "communities")).all()}
    counts: dict[str, int] = {}
    rows: list[dict[str, Any]] = []
    for f in finds:
        opp = opps.get(f.id)
        st = opp.status if opp else "found"
        counts[st] = counts.get(st, 0) + 1
        if min_score is not None and (opp is None or opp.score < min_score):
            continue
        if status == "open" and st not in ("qualified", "drafted", "in_inbox", "approved"):
            continue
        if status not in ("open", "all") and st != status:
            continue
        if len(rows) < limit:
            rows.append({
                "id": opp.id if opp else None,
                "title": f.title[:140],
                "sub": f"{f.platform} · score {opp.score if opp else '-'} · {st}",
                "chips": [f.origin],
                "url": f.url,
            })
    return rows, counts, len(finds)


def t_communities_list_threads(ctx: AssistantContext, args: dict[str, Any]) -> ToolResult:
    status = str(args.get("status") or "open").lower()
    limit = _int(args, "limit", 8, 1, 50) or 8
    rows, counts, total = _thread_rows(ctx, status=status, min_score=_int(args, "min_score", None, 1, 10), limit=limit)
    open_n = sum(v for k, v in counts.items() if k in ("qualified", "drafted", "in_inbox", "approved"))
    if total == 0:
        text = "No community threads found yet for this client. Ask me to find threads to run the finder."
    else:
        text = f"{_plural(total, 'thread')} found so far, {open_n} still open. Showing {len(rows)} ({status})."
    return ToolResult(text=text, title="Found threads", items=rows, data={"total": total, "by_status": counts, "shown": len(rows)}, nav={"domain": "qa_websites", "subOption": "threads"})


def t_communities_list_replies(ctx: AssistantContext, args: dict[str, Any]) -> ToolResult:
    from core.db.models import InboxItemRecord

    state = str(args.get("state") or "open").lower()
    groups = {"open": ("pending", "approved", "handed_off"), "posted": ("sent",), "skipped": ("rejected",)}
    allowed = groups.get(state)
    rows_all = ctx.db.scalars(
        scoped_select(InboxItemRecord, ctx.client_id, InboxItemRecord.pillar == "communities").order_by(InboxItemRecord.id.desc()).limit(300)
    ).all()
    rows = [r for r in rows_all if allowed is None or r.decision in allowed]
    items = [
        {"id": r.id, "title": r.title[:140], "sub": f"#{r.id} · {r.platform} · {r.decision}", "chips": [r.origin, f"AI {r.ai_mode}", r.send_mode]}
        for r in rows[:8]
    ]
    text = f"{_plural(len(rows), 'community reply', 'community replies')} {state}." if rows else f"No community replies {state} right now."
    return ToolResult(text=text, title="Community replies", items=items, data={"count": len(rows), "state": state}, nav={"domain": "qa_websites", "subOption": "replies"})


# ---------------------------------------------------------------- jobs


def t_jobs_scan(ctx: AssistantContext, args: dict[str, Any]) -> ToolResult:
    from pillars.jobs.jobs_flow.sources import run_job_scan

    res = run_job_scan(ctx.db, ctx.client_id, trigger="assistant")
    counts = res.get("counts", {}) if isinstance(res, dict) else {}
    status = str(res.get("status", "completed")) if isinstance(res, dict) else "completed"
    summary = str(res.get("summary", "")) if isinstance(res, dict) else ""
    return ToolResult(
        text=_clean(f"Job scan: {summary}" if summary else "Job scan finished."),
        status="ok" if status == "completed" else "skipped",
        title="Job finder",
        data={k: counts.get(k) for k in ("new_finds", "qualified", "traps", "drafted", "freelancer_mode", "job_board_mode") if k in counts},
        chips=[f"freelancer: {counts.get('freelancer_mode', 'off')}", f"job boards: {counts.get('job_board_mode', 'off')}"],
        nav={"domain": "platform_listing", "subOption": "jobs"},
    )


def t_jobs_list_proposals(ctx: AssistantContext, args: dict[str, Any]) -> ToolResult:
    from core.db.models import InboxItemRecord

    state = str(args.get("state") or "open").lower()
    groups = {"open": ("pending", "approved", "handed_off"), "submitted": ("sent",), "skipped": ("rejected",)}
    allowed = groups.get(state)
    rows_all = ctx.db.scalars(
        scoped_select(InboxItemRecord, ctx.client_id, InboxItemRecord.pillar == "jobs").order_by(InboxItemRecord.id.desc()).limit(300)
    ).all()
    rows = [r for r in rows_all if allowed is None or r.decision in allowed]
    items = [
        {"id": r.id, "title": r.title[:140], "sub": f"#{r.id} · {r.platform} · fit {r.intent_score}/10 · {r.decision}", "chips": [r.origin, f"AI {r.ai_mode}"]}
        for r in rows[:8]
    ]
    text = f"{_plural(len(rows), 'proposal')} {state}." if rows else f"No proposals {state} right now."
    return ToolResult(text=text, title="Proposals", items=items, data={"count": len(rows), "state": state}, nav={"domain": "platform_listing", "subOption": "proposals"})


# ---------------------------------------------------------------- outbound


def t_outbound_list_leads(ctx: AssistantContext, args: dict[str, Any]) -> ToolResult:
    from pillars.outbound.outbound_flow.leads import list_leads

    res = list_leads(
        ctx.db, ctx.client_id,
        status=(str(args.get("status")) if args.get("status") else None),
        verified_only=bool(args.get("verified_only", False)),
        min_score=_int(args, "min_score", None, 1, 10),
        limit=200,
    )
    leads = res.get("leads", [])
    counts = res.get("counts", {})
    verified = sum(1 for d in leads if d.get("email_verified"))
    items = [
        {"id": d.get("opportunity_id"), "title": f"{d.get('company_name') or d.get('domain') or 'Lead'}", "sub": f"{d.get('contact_name') or ''} · score {d.get('score', '-')} · {d.get('status')}", "chips": [d.get("origin", ""), "verified" if d.get("email_verified") else "not verified"]}
        for d in leads[:8]
    ]
    text = f"{_plural(len(leads), 'outbound lead')}, {verified} with a verified email." if leads else "No outbound leads yet for this client."
    return ToolResult(text=text, title="Outbound leads", items=items, data={"total": len(leads), "verified": verified, "by_status": counts}, nav={"domain": "outbound", "subOption": "scraping"})


def t_outbound_campaign_status(ctx: AssistantContext, args: dict[str, Any]) -> ToolResult:
    from pillars.outbound.outbound_flow.campaigns import list_campaigns

    camps = list_campaigns(ctx.db, ctx.client_id)
    items = [
        {"id": c.get("id"), "title": str(c.get("name") or f"Campaign {c.get('id')}"), "sub": f"{c.get('status', '')} · daily limit {c.get('daily_limit', '-')}", "chips": ["active" if c.get("active") else "paused"]}
        for c in camps[:8]
    ]
    active = sum(1 for c in camps if c.get("active"))
    text = f"{_plural(len(camps), 'campaign')}, {active} active." if camps else "No outbound campaigns yet for this client."
    return ToolResult(text=text, title="Campaigns", items=items, data={"total": len(camps), "active": active, "campaigns": [{"id": c.get("id"), "name": c.get("name"), "status": c.get("status")} for c in camps[:10]]}, nav={"domain": "outbound", "subOption": "email"})


def t_outbound_list_replies(ctx: AssistantContext, args: dict[str, Any]) -> ToolResult:
    from pillars.outbound.outbound_flow.replies import list_replies_overview

    res = list_replies_overview(ctx.db, ctx.client_id)
    replies = res.get("replies", [])
    by_cat: dict[str, int] = {}
    for r in replies:
        by_cat[str(r.get("category"))] = by_cat.get(str(r.get("category")), 0) + 1
    items = [
        {"id": r.get("inbox_id"), "title": str(r.get("company_name") or r.get("contact_email") or "Reply"), "sub": f"{r.get('category')} · {r.get('decision')}", "chips": [str(r.get("send_mode"))]}
        for r in replies[:8]
    ]
    text = (f"{_plural(len(replies), 'outbound reply', 'outbound replies')}: " + ", ".join(f"{v} {k}" for k, v in by_cat.items()) + ".") if replies else "No outbound replies yet."
    return ToolResult(text=text, title="Outbound replies", items=items, data={"total": len(replies), "by_category": by_cat, "suppressed": len(res.get("suppression", []))}, nav={"domain": "outbound", "subOption": "replies"})


# ---------------------------------------------------------------- content


def t_content_rank_topics(ctx: AssistantContext, args: dict[str, Any]) -> ToolResult:
    from pillars.content.studio.topics import rank_topics

    res = rank_topics(ctx.db, ctx.client_id, limit=_int(args, "limit", 10, 1, 20) or 10, trigger="assistant")
    topics = res.get("topics", [])
    items = [
        {"id": t.get("id"), "title": str(t.get("topic") or t.get("title") or ""), "sub": f"score {t.get('score', t.get('outlier_score', '-'))} · {t.get('channel', '')}", "chips": [str(t.get("origin", "")), f"AI {t.get('ai_mode', res.get('ai_mode', ''))}"]}
        for t in topics[:8]
    ]
    return ToolResult(
        text=_clean(str(res.get("summary") or f"{len(topics)} topics this week.")),
        title=f"Topics {res.get('week', '')}".strip(),
        items=items,
        data={"week": res.get("week"), "topics": len(topics), "warnings": res.get("warnings", [])[:3]},
        chips=[f"AI {res.get('ai_mode', 'practice')}"],
        nav={"domain": "content", "subOption": "miner"},
    )


def t_content_list_scheduled(ctx: AssistantContext, args: dict[str, Any]) -> ToolResult:
    from pillars.content.studio.composer import list_schedule

    rows = list_schedule(ctx.db, ctx.client_id)
    upcoming = [r for r in rows if str(r.get("status", "")) not in ("published", "sent", "cancelled", "rejected")]
    items = [
        {"id": r.get("id"), "title": str(r.get("title") or "Post"), "sub": f"{r.get('channel', '')} · {r.get('scheduled_for') or 'no time'} · {r.get('status')}", "chips": [str(r.get("send_mode", "not_sent"))]}
        for r in upcoming[:8]
    ]
    text = f"{_plural(len(upcoming), 'scheduled post')} waiting to go out ({len(rows)} in the calendar in total)." if rows else "Nothing in the content calendar yet."
    return ToolResult(text=text, title="Scheduled posts", items=items, data={"upcoming": len(upcoming), "total": len(rows)}, nav={"domain": "content", "subOption": "calendar"})


# ---------------------------------------------------------------- inbound


def t_inbound_list_leads(ctx: AssistantContext, args: dict[str, Any]) -> ToolResult:
    from core.inbound.desk import lead_board

    board = lead_board(ctx.db, ctx.client_id)
    leads = [it for col in board.get("columns", []) for it in col.get("items", [])]
    new = [d for d in leads if d.get("status") == "new"]
    breached = [d for d in leads if d.get("breached") or d.get("escalation_stage") in ("owner_alerted", "backup_escalated")]
    due_soon = [d for d in leads if d.get("escalation_stage") == "due_soon"]
    show = breached + [d for d in new if d not in breached]
    items = [
        {"id": d.get("id"), "title": str(d.get("contact_name") or d.get("contact_email") or d.get("company") or "Lead"), "sub": f"{d.get('service') or d.get('inquiry_type')} · {d.get('status')} · {d.get('escalation_stage')}", "chips": [str(d.get("origin", "")), "late reply" if d in breached else "new"]}
        for d in show[:8]
    ]
    text = f"{_plural(len(new), 'new inbound lead')}, {len(breached)} past the reply window, {len(due_soon)} due soon." if leads else "No inbound leads yet."
    return ToolResult(text=text, title="Inbound desk", items=items, data={"total": board.get("total", len(leads)), "new": len(new), "breached": len(breached), "due_soon": len(due_soon)}, nav={"domain": "inbox", "subOption": "inbound"})


# ---------------------------------------------------------------- today + inbox


ROLE_WORDS: list[tuple[str, str]] = [
    ("founder", "founder"),
    ("sales", "sales"),
    ("freelance", "freelance"),
    ("content", "content_communities"),
    ("communit", "content_communities"),
    ("ops", "ops_inbound"),
    ("inbound", "ops_inbound"),
]


def resolve_role(text: str) -> str | None:
    raw = (text or "").lower()
    from core.team.service import TEAM_ROLES

    if raw in TEAM_ROLES:
        return raw
    import re

    for word, role in ROLE_WORDS:
        if re.search(rf"\b{word}", raw):
            return role
    return None


def t_today_tasks(ctx: AssistantContext, args: dict[str, Any]) -> ToolResult:
    from core.team.service import list_teammates
    from core.team.today import personal_today

    person = str(args.get("person") or "").strip().lower()
    role = resolve_role(str(args.get("role") or "")) if args.get("role") else None
    user_id = None
    if person:
        for u in list_teammates(ctx.db, ctx.client_id):
            names = {(u.name or "").lower(), (u.name or "").lower().split(" ")[0] if u.name else ""}
            if person in names or (u.email or "").lower().startswith(person):
                user_id = u.id
                break
        if user_id is None:
            return ToolResult(text=f"I could not find a teammate called '{person}' on this client.", status="skipped", title="Today")
    res = personal_today(ctx.db, ctx.client_id, user_id=user_id, role=None if user_id else role)
    tasks = res.get("tasks", [])
    who = res.get("user_name") or res.get("role_label") or "Whole team"
    items = [
        {"id": t.get("id"), "title": str(t.get("title") or ""), "sub": " · ".join(str(x) for x in (t.get("pillar"), t.get("action_label") or t.get("why")) if x), "chips": [str(t.get("origin", ""))] if t.get("origin") else []}
        for t in tasks[:8]
    ]
    text = f"{who}: {_plural(int(res.get('count', len(tasks))), 'task')} today ({res.get('total_waiting', len(tasks))} waiting in total)." if tasks else f"{who}: nothing waiting today."
    return ToolResult(text=text, title="Today", items=items, data={"who": who, "count": res.get("count", len(tasks)), "total_waiting": res.get("total_waiting", len(tasks))}, nav={"domain": "command", "subOption": "overview"})


def t_inbox_summary(ctx: AssistantContext, args: dict[str, Any]) -> ToolResult:
    from core.workflow.inbox_service import get_inbox_counts, list_inbox_items

    counts = get_inbox_counts(ctx.db, ctx.client_id)
    pending = list_inbox_items(ctx.db, status="pending", entity_id=ctx.client_id, limit=8)
    pending = [p for p in pending if p.decision == "pending"]
    by_pillar: dict[str, int] = {}
    for p in list_inbox_items(ctx.db, status="pending", entity_id=ctx.client_id, limit=500):
        if p.decision == "pending":
            by_pillar[p.pillar] = by_pillar.get(p.pillar, 0) + 1
    items = [
        {"id": p.id, "title": p.title[:140] or f"Item {p.id}", "sub": f"#{p.id} · {p.pillar} · {p.platform} · score {p.intent_score}", "chips": [p.origin, f"AI {p.ai_mode}", p.automation_level]}
        for p in pending
    ]
    parts = ", ".join(f"{v} {k}" for k, v in sorted(by_pillar.items()))
    text = f"{counts['pending']} waiting for approval" + (f" ({parts})" if parts else "") + f", {counts['copy_ready']} copy-ready, {counts['published']} sent, {counts['failed']} failed."
    return ToolResult(text=text, title="Inbox", items=items, data={**counts, "pending_by_pillar": by_pillar, "top_pending_ids": [p.id for p in pending]}, nav={"domain": "inbox", "subOption": "queue"})


def t_controls_status(ctx: AssistantContext, args: dict[str, Any]) -> ToolResult:
    from core.workflow.accuracy import get_controls

    c = get_controls(ctx.db, ctx.client_id)
    paused = c.get("paused_workflows", [])
    text = ("Sending is STOPPED for everyone. " if c.get("stop_all_sending") else "Sending is on. ") + (
        f"Paused workflows: {', '.join(_label(w) for w in paused)}." if paused else "No workflows are paused."
    )
    return ToolResult(text=text, title="Safety switches", data={"stop_all_sending": c.get("stop_all_sending"), "paused": paused}, nav={"domain": "clients", "subOption": "automation"})


def t_money_overview(ctx: AssistantContext, args: dict[str, Any]) -> ToolResult:
    try:
        from core.money.overview import money_overview
    except Exception:  # noqa: BLE001 - money module is optional at runtime
        return ToolResult(text="The money overview is not available in this build yet.", status="skipped", title="Money")
    m = money_overview(ctx.db, ctx.client_id)
    text = (
        f"MRR ${m.get('mrr_usd', 0)}, {m.get('won_deals_count', 0)} won deals, {m.get('open_deals_count', 0)} open, "
        f"{m.get('amc_renewals_due_count', 0)} renewals due (${m.get('amc_renewals_mrr_at_stake_usd', 0)} MRR at stake), "
        f"partner payouts due ${m.get('partner_payouts_due_usd', 0)}, AI spend this month ${m.get('ai_spend_this_month_usd', 0)}."
    )
    if m.get("practice_note"):
        text += " " + str(m["practice_note"])
    keys = ("mrr_usd", "won_deals_count", "open_deals_count", "amc_renewals_due_count", "amc_renewals_mrr_at_stake_usd", "partner_payouts_due_usd", "ai_spend_this_month_usd", "month", "sample_only")
    return ToolResult(text=_clean(text), title=f"Money {m.get('month', '')}".strip(), data={k: m.get(k) for k in keys}, chips=["sample only"] if m.get("sample_only") else [], nav={"domain": "deals", "subOption": "followups"})


def t_tenders_list_bids(ctx: AssistantContext, args: dict[str, Any]) -> ToolResult:
    from pillars.tenders.decisions import board_counts, list_bids

    view = str(args.get("view") or "open")
    if view not in ("open", "decide", "preparing", "submitted", "skipped", "all"):
        view = "open"
    bids = list_bids(ctx.db, ctx.client_id, view=view)
    counts = board_counts(ctx.db, ctx.client_id)
    items = [
        {
            "id": b.get("opportunity_id"),
            "title": str(b.get("title") or b.get("bid_number") or "Bid"),
            "sub": f"{b.get('organisation') or b.get('ministry') or ''} · score {b.get('score', '-')} · "
            + (f"{b['days_left']} days left" if b.get("days_left") is not None else "no deadline read"),
            "chips": [str(b.get("status", "")), "overdue" if b.get("overdue") else str(b.get("platform_label") or "")],
        }
        for b in bids[:8]
    ]
    text = (
        f"{_plural(len(bids), 'bid')} in '{view}'. {counts.get('decide', 0)} waiting for a Bid/Skip decision, "
        f"{counts.get('due_soon', 0)} due within 3 days, {counts.get('overdue', 0)} overdue. Submission on GeM stays manual."
    )
    keys = ("find", "found_today", "decide", "prepare", "submit", "track_won", "track_lost", "overdue", "due_soon", "skipped")
    return ToolResult(text=_clean(text), title="Govt tenders", items=items, data={"view": view, "total": len(bids), **{k: counts.get(k, 0) for k in keys}}, nav={"domain": "gem_portal", "subOption": "packs" if view == "preparing" else "tenders"})


def t_offline_overview(ctx: AssistantContext, args: dict[str, Any]) -> ToolResult:
    from pillars.offline.partners import list_agencies
    from pillars.offline.qr import list_campaigns as list_qr
    from pillars.offline.shops import list_shops
    from pillars.offline.visits import list_visits

    shops = list_shops(ctx.db, ctx.client_id, min_score=_int(args, "min_score", 0, 0, 10) or 0)
    due = list_visits(ctx.db, ctx.client_id, status="due")
    agencies = list_agencies(ctx.db, ctx.client_id)
    qr = list_qr(ctx.db, ctx.client_id)
    not_visited = [s for s in shops if not s.get("visit_id")]
    items = [
        {"id": v.get("id"), "title": str(v.get("shop_name") or "Shop"), "sub": f"{v.get('area') or ''} · follow-up {v.get('follow_up_date') or ''}", "chips": [str(v.get("status_label") or v.get("status") or ""), "due"]}
        for v in due[:5]
    ] + [
        {"id": s.get("find_id"), "title": str(s.get("name") or "Shop"), "sub": f"{s.get('area') or ''} · score {s.get('score', '-')}", "chips": ["not visited"]}
        for s in sorted(not_visited, key=lambda x: -(x.get("score") or 0))[: max(0, 8 - min(5, len(due)))]
    ]
    text = (
        f"{_plural(len(shops), 'local shop')} found, {len(not_visited)} not visited yet. "
        f"{_plural(len(due), 'visit follow-up')} due. {_plural(len(agencies), 'agency partner')}, {_plural(len(qr), 'QR campaign')}."
    )
    return ToolResult(text=text, title="Offline", items=items, data={"shops": len(shops), "not_visited": len(not_visited), "followups_due": len(due), "agencies": len(agencies), "qr_campaigns": len(qr)}, nav={"domain": "offline", "subOption": "visits" if due else "local"})


def t_deals_followups(ctx: AssistantContext, args: dict[str, Any]) -> ToolResult:
    from core.money.followups import list_followups

    rows = list_followups(ctx.db, ctx.client_id, status="open", limit=200)
    by_reason: dict[str, int] = {}
    for r in rows:
        key = str(r.get("reason_label") or r.get("reason") or "other")
        by_reason[key] = by_reason.get(key, 0) + 1
    items = [
        {"id": r.get("id"), "title": str(r.get("company") or f"Deal {r.get('deal_id')}"), "sub": f"{r.get('reason_label') or r.get('reason')} · {r.get('days_idle', 0)} days idle · ${r.get('mrr_usd', 0)} MRR", "chips": [str(r.get("stage") or ""), str(r.get("draft_status") or "no draft")]}
        for r in rows[:8]
    ]
    text = (
        f"{_plural(len(rows), 'open deal follow-up')}: " + ", ".join(f"{n} {k}" for k, n in sorted(by_reason.items(), key=lambda kv: -kv[1])) + ". Drafts wait in the Inbox."
        if rows else "No open deal follow-ups: no stale deals, renewals or proposals waiting."
    )
    return ToolResult(text=_clean(text), title="Deal follow-ups", items=items, data={"open": len(rows), "by_reason": by_reason}, nav={"domain": "deals", "subOption": "followups"})


def t_automation_levels(ctx: AssistantContext, args: dict[str, Any]) -> ToolResult:
    from core.workflow.accuracy import list_alerts, list_levels, list_spot_checks

    levels = list_levels(ctx.db, ctx.client_id)
    checks = list_spot_checks(ctx.db, ctx.client_id, status="pending", limit=100)
    alerts = list_alerts(ctx.db, ctx.client_id, limit=10)
    by_level: dict[str, int] = {}
    for lv in levels:
        by_level[str(lv.get("level"))] = by_level.get(str(lv.get("level")), 0) + 1
    items = [
        {"id": lv.get("task_key"), "title": str(lv.get("label") or lv.get("task_key")), "sub": f"confidence bar {lv.get('confidence_threshold', '-')}", "chips": [str(lv.get("level")), f"target {lv.get('target_level')}" if lv.get("target_level") else ""]}
        for lv in levels[:8]
    ]
    text = (
        "Automation levels: " + ", ".join(f"{n} at {k}" for k, n in sorted(by_level.items())) + ". "
        f"{_plural(len(checks), 'spot-check')} waiting for a person, {_plural(len(alerts), 'recent alert')}. "
        "Changing a level is done in Settings, 5. Automation & AI Accuracy."
    )
    return ToolResult(text=_clean(text), title="Automation & accuracy", items=items, data={"by_level": by_level, "spot_checks_pending": len(checks), "alerts": len(alerts)}, nav={"domain": "clients", "subOption": "automation"})


def t_run_workflow_now(ctx: AssistantContext, args: dict[str, Any]) -> ToolResult:
    from core.jobs.runner import SCHEDULED_ELSEWHERE, UnifiedJobRunner

    wf = _workflow_arg(args)
    if wf == "communities_find_check":
        return t_communities_find_threads(ctx, {})
    if wf == "jobs_find_check":
        return t_jobs_scan(ctx, {})
    if wf == "content_results_reader":
        from pillars.content.studio.results import run_results_reader

        out = run_results_reader(ctx.db, ctx.client_id, trigger="assistant")
        return ToolResult(text=_clean(out["summary"]), title=_label(wf), data={"checked": len(out["checked"]), "warnings": out["warnings"][:5]}, nav={"domain": "content", "subOption": "calendar"})
    if wf in SCHEDULED_ELSEWHERE:
        return ToolResult(text=f"{_label(wf)} runs on its own schedule and cannot be started from here.", status="skipped", title="Run workflow")
    run = UnifiedJobRunner(ctx.db, ctx.client_id).run_workflow(wf, trigger="assistant", limit=_int(args, "limit", 10, 1, 50) or 10)
    ok = run.status == "completed"
    return ToolResult(
        text=_clean(f"{_label(wf)}: {run.summary or run.status}"),
        status="ok" if ok else "skipped",
        title=_label(wf),
        data={"run_id": run.id, "status": run.status, "counts": run.counts_json or {}},
        nav={"domain": "command", "subOption": "activity"},
    )


# ---------------------------------------------------------------- side-effect tools (confirmation required)


def _inbox_item(ctx: AssistantContext, args: dict[str, Any]):
    from core.db.models import InboxItemRecord

    inbox_id = _int(args, "inbox_id")
    if not inbox_id:
        raise ToolInputError("Which item? Give the inbox item number, for example 'approve item 12'.")
    item = ctx.db.get(InboxItemRecord, inbox_id)
    if item is None or item.client_id != ctx.client_id:
        raise ToolInputError(f"Inbox item #{inbox_id} was not found for this client.")
    return item


def p_inbox_approve(ctx: AssistantContext, args: dict[str, Any]) -> Preview:
    from core.workflow.accuracy import get_level, is_sending_stopped, is_workflow_paused
    from core.workflow.inbox_service import COPY_ONLY_PLATFORMS

    item = _inbox_item(ctx, args)
    if item.decision != "pending":
        raise ToolInputError(f"Item #{item.id} is already '{item.decision}', so there is nothing to approve.")
    send_now = bool(args.get("send_now", False))
    plat = (item.platform or "manual").lower()
    level = get_level(ctx.db, item.client_id, item.task_key)[0] if item.task_key else "L2"
    warnings: list[str] = []
    if send_now and plat not in COPY_ONLY_PLATFORMS and level != "L1":
        effect = (
            f"Approves item #{item.id} and sends it now on {plat} through the normal send path "
            "(kill switch, duplicate check, validators and fact check all run first). If a check fails, nothing is sent."
        )
        if is_sending_stopped(ctx.db):
            warnings.append("Stop all sending is ON, so the send will be blocked.")
        if item.workflow and is_workflow_paused(ctx.db, ctx.client_id, item.workflow):
            warnings.append(f"{_label(item.workflow)} is paused, so the send will be blocked.")
    else:
        why = "copy-only platform" if plat in COPY_ONLY_PLATFORMS else ("task is at L1 (assist)" if level == "L1" else "no send requested")
        effect = f"Approves item #{item.id} as copy-ready ({why}). Nothing is posted by the tool; a person does the final click on {plat}."
    return Preview(summary=f"Approve #{item.id}: {item.title[:90]}", effect=effect, warnings=warnings)


def t_inbox_approve(ctx: AssistantContext, args: dict[str, Any]) -> ToolResult:
    from core.workflow.inbox_service import approve_inbox_item

    item = _inbox_item(ctx, args)
    if item.decision != "pending":
        return ToolResult(text=f"Item #{item.id} is already '{item.decision}'; nothing changed.", status="skipped", title="Approve")
    try:
        done = approve_inbox_item(ctx.db, item.id, publish_now=bool(args.get("send_now", False)), reviewed_by=ctx.user)
    except ValueError as exc:  # SendingStopped, validator blocks, second-opinion disagreement
        ctx.db.rollback()
        return ToolResult(text=_clean(f"Not done: {exc}"), status="error", title="Approve")
    detail = str((done.publish_result_json or {}).get("detail") or "")
    outcome = {"sent": "sent (platform confirmed)", "handed_off": "copy-ready for a person", "failed": "send failed"}.get(done.decision, done.decision)
    return ToolResult(
        text=_clean(f"Item #{done.id} approved: {outcome}. {detail}"),
        status="ok" if done.decision != "failed" else "error",
        title="Approved",
        data={"inbox_id": done.id, "decision": done.decision, "send_mode": done.send_mode},
        chips=[done.send_mode],
        nav={"domain": "inbox", "subOption": "queue"},
    )


def p_inbox_reject(ctx: AssistantContext, args: dict[str, Any]) -> Preview:
    item = _inbox_item(ctx, args)
    if item.decision != "pending":
        raise ToolInputError(f"Item #{item.id} is already '{item.decision}', so there is nothing to reject.")
    reason = str(args.get("reason") or "Rejected from assistant")
    return Preview(summary=f"Reject #{item.id}: {item.title[:90]}", effect=f"Marks item #{item.id} as rejected (reason: {reason}). Nothing is sent. It can be reopened from the Inbox.")


def t_inbox_reject(ctx: AssistantContext, args: dict[str, Any]) -> ToolResult:
    from core.workflow.inbox_service import reject_inbox_item

    item = _inbox_item(ctx, args)
    if item.decision != "pending":
        return ToolResult(text=f"Item #{item.id} is already '{item.decision}'; nothing changed.", status="skipped", title="Reject")
    done = reject_inbox_item(ctx.db, item.id, reason=str(args.get("reason") or "Rejected from assistant"), reviewed_by=ctx.user)
    return ToolResult(text=f"Item #{done.id} rejected.", title="Rejected", data={"inbox_id": done.id, "decision": done.decision}, nav={"domain": "inbox", "subOption": "queue"})


def p_pause(ctx: AssistantContext, args: dict[str, Any]) -> Preview:
    wf = _workflow_arg(args)
    return Preview(summary=f"Pause {_label(wf)}", effect=f"Pauses '{wf}' for this client: it will not run on schedule and nothing from it can be sent until resumed.")


def t_pause(ctx: AssistantContext, args: dict[str, Any]) -> ToolResult:
    from core.workflow.accuracy import set_workflow_pause

    wf = _workflow_arg(args)
    set_workflow_pause(ctx.db, client_id=ctx.client_id, workflow=wf, paused=True, reason=str(args.get("reason") or "Paused from assistant"), set_by=ctx.user)
    return ToolResult(text=f"{_label(wf)} is paused.", title="Paused", data={"workflow": wf, "paused": True}, nav={"domain": "clients", "subOption": "automation"})


def p_resume(ctx: AssistantContext, args: dict[str, Any]) -> Preview:
    wf = _workflow_arg(args)
    return Preview(summary=f"Resume {_label(wf)}", effect=f"Resumes '{wf}' for this client: it runs on its schedule again and its approved items can be sent.")


def t_resume(ctx: AssistantContext, args: dict[str, Any]) -> ToolResult:
    from core.workflow.accuracy import set_workflow_pause

    wf = _workflow_arg(args)
    set_workflow_pause(ctx.db, client_id=ctx.client_id, workflow=wf, paused=False, reason=str(args.get("reason") or "Resumed from assistant"), set_by=ctx.user)
    return ToolResult(text=f"{_label(wf)} is running again.", title="Resumed", data={"workflow": wf, "paused": False}, nav={"domain": "clients", "subOption": "automation"})


def p_stop_all(ctx: AssistantContext, args: dict[str, Any]) -> Preview:
    return Preview(summary="Stop all sending", effect="Turns on 'Stop all sending' for EVERY client: no email, post or reply goes out until someone resumes sending.")


def t_stop_all(ctx: AssistantContext, args: dict[str, Any]) -> ToolResult:
    from core.workflow.accuracy import set_stop_all_sending

    set_stop_all_sending(ctx.db, active=True, reason=str(args.get("reason") or "Stopped from assistant"), set_by=ctx.user)
    return ToolResult(text="All sending is stopped for every client.", title="Sending stopped", data={"stop_all_sending": True}, nav={"domain": "clients", "subOption": "automation"})


def p_resume_all(ctx: AssistantContext, args: dict[str, Any]) -> Preview:
    return Preview(summary="Resume sending", effect="Turns 'Stop all sending' off for every client: approved items can be sent again (paused workflows stay paused).")


def t_resume_all(ctx: AssistantContext, args: dict[str, Any]) -> ToolResult:
    from core.workflow.accuracy import set_stop_all_sending

    set_stop_all_sending(ctx.db, active=False, reason=str(args.get("reason") or "Resumed from assistant"), set_by=ctx.user)
    return ToolResult(text="Sending is back on. Paused workflows stay paused.", title="Sending resumed", data={"stop_all_sending": False}, nav={"domain": "clients", "subOption": "automation"})


# ---------------------------------------------------------------- registry

_WF = {"type": "string", "description": "Workflow key or plain name, e.g. 'jobs_find_check' or 'jobs'."}
_ID = {"type": "integer", "description": "Inbox item number (shown as #id)."}

TOOLS: dict[str, ToolDef] = {
    t.name: t
    for t in [
        ToolDef("communities_find_threads", "Run the community finder now: search Reddit, Quora and forums for buyer questions, score them and draft replies (drafts wait in the Inbox).", _schema({"max_queries": {"type": "integer", "minimum": 0, "maximum": 500}}), t_communities_find_threads, pillar="communities"),
        ToolDef("communities_list_threads", "List community threads already found, with score and status.", _schema({"status": {"type": "string", "enum": ["open", "all", "qualified", "skipped", "drafted", "in_inbox", "sent"]}, "min_score": {"type": "integer", "minimum": 1, "maximum": 10}, "limit": {"type": "integer", "minimum": 1, "maximum": 50}}), t_communities_list_threads, pillar="communities"),
        ToolDef("communities_list_replies", "List community reply drafts (open, posted or skipped).", _schema({"state": {"type": "string", "enum": ["open", "posted", "skipped", "all"]}}), t_communities_list_replies, pillar="communities"),
        ToolDef("jobs_scan", "Scan freelance job sources now, score jobs and draft proposals for good fits.", _schema(), t_jobs_scan, pillar="jobs"),
        ToolDef("jobs_list_proposals", "List job proposals (open, submitted or skipped).", _schema({"state": {"type": "string", "enum": ["open", "submitted", "skipped", "all"]}}), t_jobs_list_proposals, pillar="jobs"),
        ToolDef("outbound_list_leads", "List outbound leads with score and email verification.", _schema({"status": {"type": "string"}, "verified_only": {"type": "boolean"}, "min_score": {"type": "integer", "minimum": 1, "maximum": 10}}), t_outbound_list_leads, pillar="outbound"),
        ToolDef("outbound_campaign_status", "Show outbound email campaigns and their status.", _schema(), t_outbound_campaign_status, pillar="outbound"),
        ToolDef("outbound_list_replies", "List replies to outbound emails, grouped by category.", _schema(), t_outbound_list_replies, pillar="outbound"),
        ToolDef("content_rank_topics", "Rank this week's content topic ideas from buyer questions and competitor evidence.", _schema({"limit": {"type": "integer", "minimum": 1, "maximum": 20}}), t_content_rank_topics, pillar="content"),
        ToolDef("content_list_scheduled", "List posts in the content calendar that are waiting to go out.", _schema(), t_content_list_scheduled, pillar="content"),
        ToolDef("inbound_list_leads", "List new inbound leads and any that are past their reply window.", _schema(), t_inbound_list_leads, pillar="inbound"),
        ToolDef("today_tasks", "Today's task list for one teammate (by first name) or a role, or the whole team.", _schema({"person": {"type": "string"}, "role": {"type": "string", "enum": ["founder", "sales", "freelance", "content_communities", "ops_inbound"]}}), t_today_tasks),
        ToolDef("inbox_summary", "Summarise the approval Inbox: counts and the top pending items with their numbers.", _schema(), t_inbox_summary),
        ToolDef("controls_status", "Show whether sending is stopped and which workflows are paused.", _schema(), t_controls_status),
        ToolDef("money_overview", "Money overview: MRR, deals, renewals due, partner payouts, AI spend.", _schema(), t_money_overview, pillar="money"),
        ToolDef("tenders_list_bids", "List government tender bids (GeM/CPPP) with score and deadline, plus how many wait for a Bid/Skip decision or are due soon.", _schema({"view": {"type": "string", "enum": ["open", "decide", "preparing", "submitted", "skipped", "all"]}}), t_tenders_list_bids, pillar="tenders"),
        ToolDef("offline_overview", "Offline pillar: local shops found and not yet visited, visit follow-ups due, agency partners and QR campaigns.", _schema({"min_score": {"type": "integer", "minimum": 0, "maximum": 10}}), t_offline_overview, pillar="offline"),
        ToolDef("deals_followups", "Open deal follow-ups: stale deals, AMC renewals due and proposals with no reply, with days idle and MRR.", _schema(), t_deals_followups, pillar="money"),
        ToolDef("automation_levels", "Automation level (L1/L2/L3) of each task, spot-checks waiting for a person and recent accuracy alerts. Read only.", _schema(), t_automation_levels),
        ToolDef("run_workflow_now", "Run one workflow now (find, check and draft only; nothing is sent).", _schema({"workflow": _WF, "limit": {"type": "integer", "minimum": 1, "maximum": 50}}, ["workflow"]), t_run_workflow_now),
        ToolDef("inbox_approve", "Approve one Inbox item. With send_now it is sent through the normal checks. Needs the person's confirmation.", _schema({"inbox_id": _ID, "send_now": {"type": "boolean"}}, ["inbox_id"]), t_inbox_approve, side_effect=True, preview=p_inbox_approve),
        ToolDef("inbox_reject", "Reject one Inbox item. Needs the person's confirmation.", _schema({"inbox_id": _ID, "reason": {"type": "string"}}, ["inbox_id"]), t_inbox_reject, side_effect=True, preview=p_inbox_reject),
        ToolDef("pause_workflow", "Pause one workflow for this client. Needs the person's confirmation.", _schema({"workflow": _WF, "reason": {"type": "string"}}, ["workflow"]), t_pause, side_effect=True, preview=p_pause),
        ToolDef("resume_workflow", "Resume one paused workflow for this client. Needs the person's confirmation.", _schema({"workflow": _WF, "reason": {"type": "string"}}, ["workflow"]), t_resume, side_effect=True, preview=p_resume),
        ToolDef("stop_all_sending", "Kill switch: stop all sending for every client. Needs the person's confirmation.", _schema({"reason": {"type": "string"}}), t_stop_all, side_effect=True, preview=p_stop_all),
        ToolDef("resume_sending", "Turn the kill switch off so sending can happen again. Needs the person's confirmation.", _schema({"reason": {"type": "string"}}), t_resume_all, side_effect=True, preview=p_resume_all),
    ]
}

from core.assistant.work_tools import WORK_TOOLS  # noqa: E402 - needs the helpers defined above

TOOLS.update({t.name: t for t in WORK_TOOLS})

SIDE_EFFECT_TOOLS: frozenset[str] = frozenset(n for n, t in TOOLS.items() if t.side_effect)


def visible_pillars() -> set[str]:
    """Pillars the team works in right now (VISIBLE_PILLARS). Tools of other pillars are hidden."""
    from core.config import get_settings

    return {p.strip() for p in (get_settings().visible_pillars or "").split(",") if p.strip()}


def tool_visible(tool: ToolDef) -> bool:
    return tool.pillar == "shared" or tool.pillar in visible_pillars()


def get_tool(name: str) -> ToolDef | None:
    tool = TOOLS.get(name)
    return tool if tool is not None and tool_visible(tool) else None


def visible_tools() -> list[ToolDef]:
    return [t for t in TOOLS.values() if tool_visible(t)]


def tool_specs() -> list[dict[str, Any]]:
    """Anthropic tool definitions (only tools of the visible pillars)."""
    return [{"name": t.name, "description": t.description, "input_schema": t.schema} for t in visible_tools()]


def run_tool(ctx: AssistantContext, name: str, args: dict[str, Any]) -> ToolResult:
    """Run a read-only tool. Side-effect tools are refused here: they must go through the confirmation flow."""
    tool = get_tool(name)
    if tool is None:
        if name in TOOLS:
            return ToolResult(text=_clean(f"That part of GTM Suite ({TOOLS[name].pillar}) is switched off right now."), status="skipped", title=name)
        return ToolResult(text=f"Unknown tool '{name}'.", status="error")
    if tool.side_effect:
        raise PermissionError(f"'{name}' needs confirmation and cannot run directly.")
    require_client_id(ctx.client_id)
    try:
        res = tool.handler(ctx, dict(args or {}))
        ctx.db.commit()
        return res
    except ToolInputError as exc:
        ctx.db.rollback()
        return ToolResult(text=_clean(str(exc)), status="skipped", title=name)
    except Exception as exc:  # noqa: BLE001 - report honestly, never invent a result
        ctx.db.rollback()
        return ToolResult(text=_clean(f"{name} failed: {str(exc).splitlines()[0][:160] if str(exc) else type(exc).__name__}"), status="error", title=name)


def execute_confirmed(ctx: AssistantContext, name: str, args: dict[str, Any]) -> ToolResult:
    """Run a side-effect tool after the person confirmed it. Only called from the confirmation flow."""
    tool = get_tool(name)
    if tool is None or not tool.side_effect:
        return ToolResult(text=f"'{name}' is not a confirmable action.", status="error")
    try:
        res = tool.handler(ctx, dict(args or {}))
        ctx.db.commit()
        return res
    except ToolInputError as exc:
        ctx.db.rollback()
        return ToolResult(text=_clean(str(exc)), status="skipped", title=name)
    except Exception as exc:  # noqa: BLE001
        ctx.db.rollback()
        return ToolResult(text=_clean(f"{name} failed: {str(exc).splitlines()[0][:160] if str(exc) else type(exc).__name__}"), status="error", title=name)


__all__ = [
    "AssistantContext",
    "Preview",
    "SIDE_EFFECT_TOOLS",
    "TOOLS",
    "ToolDef",
    "ToolInputError",
    "ToolResult",
    "execute_confirmed",
    "get_tool",
    "resolve_role",
    "resolve_workflow",
    "run_tool",
    "tool_specs",
    "tool_visible",
    "visible_tools",
]
