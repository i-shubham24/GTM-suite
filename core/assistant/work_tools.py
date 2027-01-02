"""Working tools for the four main pillars (Jobs, Content, Communities, Outbound).

These let the assistant (in the app, or in Claude / Antigravity through the MCP connector) do the
day-to-day work, not just report on it: read a full draft, write or rewrite replies and proposals,
plan content, check the mailbox for replies, and mark a reply as posted.

Rules, same as every assistant tool:
- Everything is scoped to one company (``ctx.client_id``); a record of the other brand is "not found".
- Drafting tools only write drafts into the Inbox. Nothing is ever sent or posted by them.
- Anything that records an outward action or changes a switch needs the person's confirmation
  (``side_effect=True`` with a preview), and the usual send checks still run.
"""

from __future__ import annotations

from typing import Any

from core.assistant.tools import AssistantContext, Preview, ToolDef, ToolInputError, ToolResult, _clean, _int, _plural, _schema
from core.models.scope import scoped_select

_ID = {"type": "integer", "description": "Inbox item number (shown as #id)."}
_OPP = {"type": "integer", "description": "Opportunity id of the thread or job (the 'id' in list results)."}
_NOTE = {"type": "string", "description": "Optional guidance for the rewrite, e.g. 'shorter, mention Shopify speed'."}


def _own_item(ctx: AssistantContext, inbox_id: int | None):
    from core.db.models import InboxItemRecord

    if not inbox_id:
        raise ToolInputError("Which item? Give the inbox item number, for example #12.")
    item = ctx.db.get(InboxItemRecord, inbox_id)
    if item is None or item.client_id != ctx.client_id:
        raise ToolInputError(f"Inbox item #{inbox_id} was not found for this company.")
    return item


# ---------------------------------------------------------------- read


def t_inbox_item_detail(ctx: AssistantContext, args: dict[str, Any]) -> ToolResult:
    item = _own_item(ctx, _int(args, "inbox_id"))
    text = (item.edited_text or "").strip() or item.draft_text or ""
    violations = [str(v.get("message") or v.get("code") or v) if isinstance(v, dict) else str(v) for v in (item.violations_json or [])]
    return ToolResult(
        text=_clean(f"#{item.id} · {item.pillar} · {item.platform} · {item.decision}: {item.title[:120]}"),
        title=f"Item #{item.id}",
        data={
            "inbox_id": item.id,
            "pillar": item.pillar,
            "platform": item.platform,
            "decision": item.decision,
            "title": item.title,
            "to": item.channel_label,
            "source_url": item.source_url,
            "context": (item.context_preview or "")[:800],
            "draft_text": text,
            "edited": bool((item.edited_text or "").strip()),
            "ai_mode": item.ai_mode,
            "checks_to_fix": violations[:6],
        },
        nav={"domain": "inbox", "subOption": "queue"},
    )


def t_jobs_list_found(ctx: AssistantContext, args: dict[str, Any]) -> ToolResult:
    from core.db.models import FindRecord, OpportunityRecord

    status = str(args.get("status") or "open").lower()
    limit = _int(args, "limit", 8, 1, 30) or 8
    finds = ctx.db.scalars(scoped_select(FindRecord, ctx.client_id, FindRecord.pillar == "jobs").order_by(FindRecord.id.desc()).limit(500)).all()
    opps = {o.find_id: o for o in ctx.db.scalars(scoped_select(OpportunityRecord, ctx.client_id, OpportunityRecord.pillar == "jobs")).all()}
    rows: list[dict[str, Any]] = []
    for f in finds:
        opp = opps.get(f.id)
        st = opp.status if opp else "found"
        if status == "open" and st not in ("qualified", "drafted", "in_inbox", "approved"):
            continue
        if status not in ("open", "all") and st != status:
            continue
        rows.append({"id": opp.id if opp else None, "title": f.title[:140], "sub": f"{f.platform} · fit {opp.score if opp else '-'}/10 · {st}", "chips": [f.origin], "url": f.url})
        if len(rows) >= limit:
            break
    text = f"{_plural(len(rows), 'job')} ({status})." if rows else f"No jobs {status} right now. Ask me to scan jobs."
    return ToolResult(text=text, title="Found jobs", items=rows, data={"shown": len(rows), "status": status}, nav={"domain": "platform_listing", "subOption": "jobs"})


def t_content_list_topics(ctx: AssistantContext, args: dict[str, Any]) -> ToolResult:
    from pillars.content.studio.topics import list_topics, week_label

    topics = list_topics(ctx.db, ctx.client_id, week=week_label())
    items = [{"id": t.get("id"), "title": str(t.get("topic") or t.get("title") or "")[:140], "sub": f"{t.get('channel', '')} · score {t.get('score', '-')} · {t.get('status', '')}", "chips": [str(t.get("origin", ""))]} for t in topics[:10]]
    text = f"{_plural(len(topics), 'topic')} this week." if topics else "No topics this week yet. Ask me to find trending topics."
    return ToolResult(text=text, title="Topics", items=items, data={"count": len(topics)}, nav={"domain": "content", "subOption": "topics"})


def t_company_profile(ctx: AssistantContext, args: dict[str, Any]) -> ToolResult:
    from core.knowledge_base import KnowledgeBase

    try:
        ent = KnowledgeBase().get_entity(ctx.client_id)
    except Exception as exc:  # noqa: BLE001
        raise ToolInputError(f"No Business Profile for {ctx.client_id}: {exc}") from exc
    services = [{"id": s.id, "name": s.name, "what": s.description} for s in ent.service_lines]
    icps = [{"name": i.name, "pains": list(i.pain_points or [])[:4]} for i in ent.icps]
    return ToolResult(
        text=_clean(f"{ent.name}: {len(services)} services, {len(icps)} buyer profiles."),
        title=ent.name,
        data={"company": ctx.client_id, "name": ent.name, "tagline": ent.tagline, "services": services, "buyers": icps},
    )


# ---------------------------------------------------------------- drafting (writes drafts only, never sends)


def t_communities_draft_reply(ctx: AssistantContext, args: dict[str, Any]) -> ToolResult:
    from pillars.communities.communities.replies import draft_for_opportunity

    opp_id = _int(args, "opportunity_id")
    if not opp_id:
        raise ToolInputError("Which thread? Give its id from the thread list.")
    item = draft_for_opportunity(ctx.db, ctx.client_id, opp_id, note=str(args.get("note") or ""), force=True, assignee=ctx.user)
    return ToolResult(
        text=_clean(f"Reply drafted as Inbox item #{item.id} ({'AI' if item.ai_mode == 'real' else 'template'}). Nothing was posted."),
        title="Reply drafted",
        data={"inbox_id": item.id, "ai_mode": item.ai_mode, "draft_text": item.draft_text, "checks_to_fix": item.violations_json or []},
        nav={"domain": "qa_websites", "subOption": "replies"},
    )


def t_jobs_draft_proposal(ctx: AssistantContext, args: dict[str, Any]) -> ToolResult:
    from pillars.jobs.jobs_flow.proposals import draft_proposal

    opp_id = _int(args, "opportunity_id")
    if not opp_id:
        raise ToolInputError("Which job? Give its id from the job list.")
    item = draft_proposal(ctx.db, ctx.client_id, opp_id, note=str(args.get("note") or ""), force=True)
    return ToolResult(
        text=_clean(f"Proposal drafted as Inbox item #{item.id} ({'AI' if item.ai_mode == 'real' else 'template'}). You submit it on the platform yourself."),
        title="Proposal drafted",
        data={"inbox_id": item.id, "ai_mode": item.ai_mode, "draft_text": item.draft_text},
        nav={"domain": "platform_listing", "subOption": "proposals"},
    )


def t_edit_draft(ctx: AssistantContext, args: dict[str, Any]) -> ToolResult:
    from core.workflow.inbox_service import update_inbox_draft

    item = _own_item(ctx, _int(args, "inbox_id"))
    text = str(args.get("text") or "").strip()
    if not text:
        raise ToolInputError("Give the new text for the draft.")
    if item.decision not in ("pending", "approved", "handed_off"):
        raise ToolInputError(f"Item #{item.id} is '{item.decision}', so its text can no longer change.")
    done = update_inbox_draft(ctx.db, item.id, _clean_keep_lines(text))
    return ToolResult(text=f"Draft #{done.id} updated. It still waits for review; nothing was sent.", title="Draft edited", data={"inbox_id": done.id, "draft_text": done.edited_text})


def _clean_keep_lines(text: str) -> str:
    """Like _clean but keeps line breaks (posts and emails need them)."""
    return "\n".join(_clean(line) for line in text.replace("\r\n", "\n").split("\n")).strip()


def t_content_weekly_plan(ctx: AssistantContext, args: dict[str, Any]) -> ToolResult:
    from pillars.content.studio.planner import generate_weekly_plan, get_weekly_plan

    if args.get("generate"):
        plats = [str(p) for p in (args.get("platforms") or []) if p]
        plan = generate_weekly_plan(ctx.db, ctx.client_id, focus=str(args.get("focus") or ""), platforms=plats or None)
    else:
        plan = get_weekly_plan(ctx.db, ctx.client_id)
    items = plan.get("items") or []
    if not items:
        return ToolResult(text="No weekly plan yet. Ask me to generate one.", title="Weekly plan", data={"week": plan.get("week")})
    rows = [{"id": None, "title": f"{it.get('day')} · {it.get('platform_label')}: {it.get('topic')}", "sub": it.get("hook", "")[:120], "chips": [it.get("source", "")]} for it in items]
    mode = "AI" if plan.get("ai_mode") == "real" else "template"
    return ToolResult(
        text=_clean(f"Weekly plan {plan.get('week')} ({mode}): {plan.get('theme') or ''}. " + " ".join(plan.get("warnings") or [])),
        title="Weekly plan",
        items=rows,
        data={"week": plan.get("week"), "theme": plan.get("theme"), "ai_mode": plan.get("ai_mode"), "days": items},
        nav={"domain": "content", "subOption": "plan"},
    )


def t_content_find_trending(ctx: AssistantContext, args: dict[str, Any]) -> ToolResult:
    from pillars.content.studio.topics import discover_trending_topics

    res = discover_trending_topics(ctx.db, ctx.client_id, niche=str(args.get("niche") or ""), limit=_int(args, "limit", 6, 1, 12) or 6)
    added = res.get("added") or []
    items = [{"id": t.get("id"), "title": str(t.get("topic") or "")[:140], "sub": str(t.get("channel") or ""), "chips": [str(t.get("origin") or "")]} for t in added]
    return ToolResult(
        text=_clean(f"Added {len(added)} topic(s) ({'live web' if res.get('mode') == 'real' else 'from the profile'}). " + " ".join(res.get("warnings") or [])),
        title="Trending topics",
        items=items,
        data={"added": len(added), "mode": res.get("mode")},
        nav={"domain": "content", "subOption": "topics"},
    )


def t_content_write_script(ctx: AssistantContext, args: dict[str, Any]) -> ToolResult:
    from pillars.content.studio.scripts import script_dict, write_script

    topic_id = _int(args, "topic_id")
    if not topic_id:
        raise ToolInputError("Which topic? Give its id from the topic list.")
    fmt = str(args.get("format") or "short_video")
    d = script_dict(write_script(ctx.db, ctx.client_id, topic_id, channel=str(args.get("channel") or "youtube"), format_type=fmt, note=str(args.get("note") or "")))
    return ToolResult(
        text=_clean(f"Script written for '{d.get('topic')}' ({'AI' if d.get('ai_mode') == 'real' else 'template'}). " + " ".join(d.get("warnings") or [])),
        title="Script",
        data={"script_id": d.get("id"), "hooks": d.get("hooks"), "beats": d.get("beats"), "status": d.get("status")},
        nav={"domain": "content", "subOption": "scripts"},
    )


def t_content_write_post(ctx: AssistantContext, args: dict[str, Any]) -> ToolResult:
    from pillars.content.studio.posts import POST_KINDS, build_written_post, post_dict

    topic_id = _int(args, "topic_id")
    kind = str(args.get("kind") or "linkedin_post")
    if not topic_id:
        raise ToolInputError("Which topic? Give its id from the topic list.")
    if kind not in POST_KINDS:
        raise ToolInputError(f"Pick one of: {', '.join(POST_KINDS)}.")
    d = post_dict(build_written_post(ctx.db, ctx.client_id, kind=kind, topic_id=topic_id))
    return ToolResult(
        text=_clean(f"{d.get('platform_label')} post written ({'AI' if d.get('ai_mode') == 'real' else 'template'}), status {d.get('status')}. " + " ".join(d.get("warnings") or [])),
        title="Post",
        data={"post_id": d.get("id"), "blocks": d.get("blocks"), "status": d.get("status")},
        nav={"domain": "content", "subOption": "composer"},
    )


def t_outbound_check_replies(ctx: AssistantContext, args: dict[str, Any]) -> ToolResult:
    from pillars.outbound.outbound_flow.mailbox_replies import poll_mailbox_replies

    res = poll_mailbox_replies(ctx.db, only_client=ctx.client_id, limit=80)
    cats = ", ".join(f"{v} {k}" for k, v in (res.get("categories") or {}).items()) or "none"
    return ToolResult(
        text=_clean(f"Mailbox checked: {res.get('checked', 0)} new message(s), {res.get('matched', 0)} replies to our emails ({cats}). " + " ".join(res.get("warnings") or [])),
        title="Email replies",
        data=res,
        nav={"domain": "outbound", "subOption": "replies"},
    )


# ---------------------------------------------------------------- confirmed actions


def p_mark_posted(ctx: AssistantContext, args: dict[str, Any]) -> Preview:
    item = _own_item(ctx, _int(args, "inbox_id"))
    if item.pillar != "communities":
        raise ToolInputError("Mark posted is for community replies. For emails use approve.")
    url = str(args.get("live_url") or "").strip()
    if not url.startswith("http"):
        raise ToolInputError("Give the link to your posted comment (it starts with http).")
    return Preview(summary=f"Mark #{item.id} as posted", effect=f"Records that you posted reply #{item.id} yourself at {url[:120]} and starts tracking responses. Nothing is posted by the tool.")


def t_mark_posted(ctx: AssistantContext, args: dict[str, Any]) -> ToolResult:
    from pillars.communities.communities.replies import mark_posted

    item = _own_item(ctx, _int(args, "inbox_id"))
    res = mark_posted(ctx.db, ctx.client_id, item.id, str(args.get("live_url") or ""), posted_by=ctx.user)
    warn = " ".join(res.get("warnings") or []) if isinstance(res, dict) else ""
    return ToolResult(text=_clean(f"Reply #{item.id} marked as posted. {warn}"), title="Marked posted", data={"inbox_id": item.id}, nav={"domain": "qa_websites", "subOption": "tracking"})


WORK_TOOLS: list[ToolDef] = [
    ToolDef("company_profile", "This company's services and buyer profiles (what we sell and to whom). Use it before writing anything.", _schema(), t_company_profile),
    ToolDef("inbox_item_detail", "Full text and details of one Inbox item (reply, proposal, email), ready to copy, plus any checks to fix.", _schema({"inbox_id": _ID}, ["inbox_id"]), t_inbox_item_detail),
    ToolDef("jobs_list_found", "List freelance jobs found, with fit score and status.", _schema({"status": {"type": "string", "enum": ["open", "all", "qualified", "skipped", "in_inbox", "sent"]}, "limit": {"type": "integer", "minimum": 1, "maximum": 30}}), t_jobs_list_found, pillar="jobs"),
    ToolDef("jobs_draft_proposal", "Write (or rewrite) the proposal for one job. It goes to the Inbox; a person submits it.", _schema({"opportunity_id": _OPP, "note": _NOTE}, ["opportunity_id"]), t_jobs_draft_proposal, pillar="jobs"),
    ToolDef("communities_draft_reply", "Write (or rewrite) the reply for one community thread. It goes to the Inbox; a person posts it.", _schema({"opportunity_id": _OPP, "note": _NOTE}, ["opportunity_id"]), t_communities_draft_reply, pillar="communities"),
    ToolDef("edit_draft", "Replace the text of one draft in the Inbox (reply, proposal or email). Nothing is sent.", _schema({"inbox_id": _ID, "text": {"type": "string"}}, ["inbox_id", "text"]), t_edit_draft),
    ToolDef("content_list_topics", "List this week's content topics with score and status.", _schema(), t_content_list_topics, pillar="content"),
    ToolDef("content_find_trending", "Find trending topics for this company on the live web and add them as topic ideas.", _schema({"niche": {"type": "string"}, "limit": {"type": "integer", "minimum": 1, "maximum": 12}}), t_content_find_trending, pillar="content"),
    ToolDef("content_weekly_plan", "Show this week's 7-day content plan, or generate a new one (generate=true) for chosen platforms.", _schema({"generate": {"type": "boolean"}, "focus": {"type": "string"}, "platforms": {"type": "array", "items": {"type": "string", "enum": ["linkedin", "x", "instagram", "youtube", "facebook"]}}}), t_content_weekly_plan, pillar="content"),
    ToolDef("content_write_script", "Write a short or long video script for one topic.", _schema({"topic_id": {"type": "integer"}, "format": {"type": "string", "enum": ["short_video", "long_video"]}, "channel": {"type": "string"}, "note": _NOTE}, ["topic_id"]), t_content_write_script, pillar="content"),
    ToolDef("content_write_post", "Write a LinkedIn post, X thread, Facebook post or carousel for one topic.", _schema({"topic_id": {"type": "integer"}, "kind": {"type": "string", "enum": ["linkedin_post", "x_thread", "facebook_post", "carousel"]}}, ["topic_id"]), t_content_write_post, pillar="content"),
    ToolDef("outbound_check_replies", "Check the mailbox now for replies and bounces to this company's outreach emails, and sort them.", _schema(), t_outbound_check_replies, pillar="outbound"),
    ToolDef("mark_reply_posted", "Record that a person posted a community reply, with the link to the comment. Needs the person's confirmation.", _schema({"inbox_id": _ID, "live_url": {"type": "string"}}, ["inbox_id", "live_url"]), t_mark_posted, side_effect=True, preview=p_mark_posted, pillar="communities"),
]
