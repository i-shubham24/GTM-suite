"""Sprint 11 assistant: practice routing, confirmation safety, tokens, kill switch, activity feed, real tool loop."""

from __future__ import annotations

import io
import sys
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from core.agent.orchestrator import ClaudeAgentOrchestrator
from core.assistant.activity import activity_feed
from core.assistant.confirm import PendingActionError, PendingActionStore
from core.assistant.practice import match_intent
from core.assistant.tools import SIDE_EFFECT_TOOLS, TOOLS, AssistantContext, run_tool, visible_tools
from core.db.models import AICallRecord, AlertRecord, InboxItemRecord, RunRecord, SendRecord
from core.workflow.accuracy import is_sending_stopped, is_workflow_paused, set_stop_all_sending

CID = "humble_solutions"
OTHER = "assignxperts"


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 12, 31, 9, 0, tzinfo=timezone.utc)

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture()
def clock() -> Clock:
    return Clock()


@pytest.fixture()
def store(clock: Clock) -> PendingActionStore:
    return PendingActionStore(clock=clock)


@pytest.fixture()
def orch(isolated_db: Session, store: PendingActionStore) -> ClaudeAgentOrchestrator:
    return ClaudeAgentOrchestrator(isolated_db, force_mode="practice", store=store)


def _item(db: Session, *, client_id: str = CID, platform: str = "email", pillar: str = "outbound", workflow: str = "outbound_lead_find", title: str = "Hello Acme") -> InboxItemRecord:
    row = InboxItemRecord(
        client_id=client_id, pillar=pillar, platform=platform, title=title, draft_text="Hi there, a short note.",
        channel_label="buyer@acme-widgets.com", decision="pending", workflow=workflow, task_key="", origin="sample",
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


# ---------------------------------------------------------------- 1. practice routing (30 scripted requests)

SCRIPTED: list[tuple[str, str]] = [
    ("Find new buyer questions on Reddit", "communities_find_threads"),
    ("Scan communities for threads", "communities_find_threads"),
    ("Show me the community threads we found", "communities_list_threads"),
    ("List all Quora threads", "communities_list_threads"),
    ("Which community reply drafts are open?", "communities_list_replies"),
    ("Scan Upwork jobs", "jobs_scan"),
    ("Find freelance jobs for us", "jobs_scan"),
    ("List open proposals", "jobs_list_proposals"),
    ("Show submitted bids", "jobs_list_proposals"),
    ("Show outbound leads", "outbound_list_leads"),
    ("List verified prospects", "outbound_list_leads"),
    ("What is the campaign status?", "outbound_campaign_status"),
    ("Who replied to our emails?", "outbound_list_replies"),
    ("Rank this week's content topics", "content_rank_topics"),
    ("What should we post this week?", "content_rank_topics"),
    ("Show scheduled posts", "content_list_scheduled"),
    ("Any new inbound leads?", "inbound_list_leads"),
    ("Which leads breached the reply window?", "inbound_list_leads"),
    ("What are my tasks today?", "today_tasks"),
    ("Show today's tasks for the sales team", "today_tasks"),
    ("Give me the inbox summary", "inbox_summary"),
    ("What is pending approval?", "inbox_summary"),
    ("Approve item 12", "inbox_approve"),
    ("Approve #7 and send it", "inbox_approve"),
    ("Reject item 9", "inbox_reject"),
    ("Pause the outbound workflow", "pause_workflow"),
    ("Resume jobs", "resume_workflow"),
    ("Stop all sending now", "stop_all_sending"),
    ("Resume sending", "resume_sending"),
    ("How much MRR do we have?", "money_overview"),
    ("Run the tender finder now", "run_workflow_now"),
    ("Is anything paused?", "controls_status"),
    ("Which tenders are due this week?", "tenders_list_bids"),
    ("Any GeM bids waiting for bid or skip?", "tenders_list_bids"),
    ("Which shops should I visit?", "offline_overview"),
    ("Show stale deals and renewals", "deals_followups"),
    ("What automation level is each task at?", "automation_levels"),
    ("Any spot checks waiting?", "automation_levels"),
]


@pytest.mark.parametrize("message,tool", SCRIPTED)
def test_practice_rules_map_requests_to_tools(message: str, tool: str) -> None:
    intent = match_intent(message, ["Priya Sharma"])
    assert intent is not None, message
    assert intent.tool == tool, f"{message!r} -> {intent.tool}"


def test_practice_rules_extract_arguments() -> None:
    assert match_intent("Approve item 12").args == {"inbox_id": 12}
    assert match_intent("Approve #7 and send it").args == {"inbox_id": 7, "send_now": True}
    assert match_intent("Pause the outbound workflow").args["workflow"] == "outbound_lead_find"
    assert match_intent("Resume jobs").args["workflow"] == "jobs_find_check"
    assert match_intent("Show today's tasks for the sales team").args == {"role": "sales"}
    assert match_intent("What are Priya's tasks today?", ["Priya Sharma"]).args == {"person": "priya"}
    assert match_intent("Run the tender finder now").args == {"workflow": "tenders_find_read"}
    assert match_intent("tell me a joke") is None


def test_practice_mode_end_to_end_says_practice(orch: ClaudeAgentOrchestrator) -> None:
    res = orch.run_command("Scan Upwork jobs", entity_id=CID)
    assert res.mode == "practice"
    assert res.reply.startswith("Practice mode")
    assert [s.tool for s in res.steps_executed] == ["jobs_scan"]
    assert res.steps_executed[0].status == "ok"
    assert "\u2014" not in res.reply and "--" not in res.reply

    unknown = orch.run_command("tell me a joke", entity_id=CID)
    assert unknown.steps_executed == [] and "I can:" in unknown.reply


def test_jobs_scan_reports_real_counts(isolated_db: Session, orch: ClaudeAgentOrchestrator) -> None:
    res = orch.run_command("Scan Upwork jobs", entity_id=CID)
    run = isolated_db.scalars(select(RunRecord).where(RunRecord.workflow == "jobs_scan", RunRecord.client_id == CID)).one()
    c = run.counts_json
    assert f"{c['new_finds']} new jobs" in res.reply and f"{c['qualified']} good fits" in res.reply
    assert run.trigger == "assistant"
    listed = orch.run_command("List open proposals", entity_id=CID)
    open_n = len(isolated_db.scalars(select(InboxItemRecord).where(InboxItemRecord.client_id == CID, InboxItemRecord.pillar == "jobs", InboxItemRecord.decision.in_(("pending", "approved", "handed_off")))).all())
    assert f"{open_n} proposal" in listed.reply


# ---------------------------------------------------------------- 2. confirmation required for every side-effect tool


ALL_PILLARS = {"jobs", "content", "communities", "outbound", "money", "tenders", "offline", "inbound"}


@pytest.fixture()
def all_pillars_visible(monkeypatch: pytest.MonkeyPatch) -> None:
    import core.assistant.tools as tools_mod

    monkeypatch.setattr(tools_mod, "visible_pillars", lambda: set(ALL_PILLARS))


@pytest.mark.parametrize("name", ["tenders_list_bids", "offline_overview", "deals_followups"])
def test_hidden_pillar_tools_are_switched_off_by_default(isolated_db: Session, name: str) -> None:
    res = run_tool(AssistantContext(db=isolated_db, client_id=CID, user="operator"), name, {})
    assert res.status == "skipped" and "switched off" in res.text
    assert name not in {t.name for t in visible_tools()}


@pytest.mark.parametrize("name", ["tenders_list_bids", "offline_overview", "deals_followups", "automation_levels"])
def test_new_read_only_tools_run_on_empty_client(isolated_db: Session, all_pillars_visible: None, name: str) -> None:
    res = run_tool(AssistantContext(db=isolated_db, client_id=CID, user="operator"), name, {})
    assert res.status == "ok", res.text
    assert res.text and "\u2014" not in res.text
    assert res.nav and res.nav.get("domain")
    assert name not in SIDE_EFFECT_TOOLS


def test_side_effect_tool_set() -> None:
    assert SIDE_EFFECT_TOOLS == {"inbox_approve", "inbox_reject", "pause_workflow", "resume_workflow", "stop_all_sending", "resume_sending", "mark_reply_posted"}
    for name in SIDE_EFFECT_TOOLS:
        assert TOOLS[name].preview is not None


@pytest.mark.parametrize("name", sorted({"inbox_approve", "inbox_reject", "pause_workflow", "resume_workflow", "stop_all_sending", "resume_sending", "mark_reply_posted"}))
def test_side_effect_tools_cannot_run_directly(isolated_db: Session, name: str) -> None:
    with pytest.raises(PermissionError):
        run_tool(AssistantContext(db=isolated_db, client_id=CID), name, {"inbox_id": 1, "workflow": "jobs"})


def test_approve_needs_confirmation_then_runs(isolated_db: Session, orch: ClaudeAgentOrchestrator) -> None:
    item = _item(isolated_db, platform="reddit", pillar="communities", workflow="communities_find_check")
    res = orch.run_command(f"Approve item {item.id}", entity_id=CID)
    assert res.pending_action is not None
    assert res.steps_executed[0].status == "pending"
    assert "copy-ready" in res.pending_action.effect
    isolated_db.refresh(item)
    assert item.decision == "pending"  # nothing happened yet

    done = orch.confirm(res.pending_action.token, CID, user="operator")
    isolated_db.refresh(item)
    assert item.decision == "handed_off" and item.send_mode == "manual"
    assert done.steps_executed[0].status == "ok"
    assert isolated_db.scalars(select(SendRecord).where(SendRecord.inbox_item_id == item.id)).one().send_mode == "manual"


def test_reject_pause_resume_stop_all_need_confirmation(isolated_db: Session, orch: ClaudeAgentOrchestrator) -> None:
    item = _item(isolated_db)
    rej = orch.run_command(f"Reject item {item.id}", entity_id=CID)
    assert rej.pending_action and isolated_db.get(InboxItemRecord, item.id).decision == "pending"
    orch.confirm(rej.pending_action.token, CID)
    isolated_db.refresh(item)
    assert item.decision == "rejected"

    pause = orch.run_command("Pause jobs", entity_id=CID)
    assert pause.pending_action and not is_workflow_paused(isolated_db, CID, "jobs_find_check")
    orch.confirm(pause.pending_action.token, CID)
    assert is_workflow_paused(isolated_db, CID, "jobs_find_check")

    resume = orch.run_command("Resume jobs", entity_id=CID)
    assert resume.pending_action and is_workflow_paused(isolated_db, CID, "jobs_find_check")
    orch.confirm(resume.pending_action.token, CID)
    assert not is_workflow_paused(isolated_db, CID, "jobs_find_check")

    stop = orch.run_command("Stop all sending", entity_id=CID)
    assert stop.pending_action and not is_sending_stopped(isolated_db)
    assert "EVERY client" in stop.pending_action.effect
    orch.confirm(stop.pending_action.token, CID)
    assert is_sending_stopped(isolated_db)

    back = orch.run_command("Resume sending", entity_id=CID)
    assert back.pending_action and is_sending_stopped(isolated_db)
    orch.confirm(back.pending_action.token, CID)
    assert not is_sending_stopped(isolated_db)


def test_send_request_needs_confirmation(isolated_db: Session, orch: ClaudeAgentOrchestrator) -> None:
    item = _item(isolated_db)
    res = orch.run_command(f"Approve #{item.id} and send it", entity_id=CID)
    assert res.pending_action is not None
    assert "sends it now" in res.pending_action.effect
    assert isolated_db.scalars(select(SendRecord)).all() == []
    assert isolated_db.get(InboxItemRecord, item.id).decision == "pending"


def test_approve_without_id_or_other_client_item_creates_no_pending(isolated_db: Session, orch: ClaudeAgentOrchestrator) -> None:
    no_id = orch.run_command("Approve it", entity_id=CID)
    assert no_id.pending_action is None and "Which item" in no_id.reply
    foreign = _item(isolated_db, client_id=OTHER)
    res = orch.run_command(f"Approve item {foreign.id}", entity_id=CID)
    assert res.pending_action is None and "not found for this client" in res.reply


# ---------------------------------------------------------------- 3. tokens: single use, expiry, client + user binding


def test_token_single_use(isolated_db: Session, orch: ClaudeAgentOrchestrator) -> None:
    res = orch.run_command("Pause jobs", entity_id=CID)
    tok = res.pending_action.token
    orch.confirm(tok, CID)
    with pytest.raises(PendingActionError) as exc:
        orch.confirm(tok, CID)
    assert exc.value.code == "unknown"


def test_token_expires_after_10_minutes(isolated_db: Session, orch: ClaudeAgentOrchestrator, clock: Clock) -> None:
    res = orch.run_command("Pause jobs", entity_id=CID)
    clock.now += timedelta(minutes=10, seconds=1)
    with pytest.raises(PendingActionError) as exc:
        orch.confirm(res.pending_action.token, CID)
    assert exc.value.code == "expired"
    assert not is_workflow_paused(isolated_db, CID, "jobs_find_check")


def test_token_valid_just_before_expiry(isolated_db: Session, orch: ClaudeAgentOrchestrator, clock: Clock) -> None:
    res = orch.run_command("Pause jobs", entity_id=CID)
    clock.now += timedelta(minutes=9, seconds=59)
    orch.confirm(res.pending_action.token, CID)
    assert is_workflow_paused(isolated_db, CID, "jobs_find_check")


def test_token_bound_to_client_and_user(isolated_db: Session, orch: ClaudeAgentOrchestrator) -> None:
    res = orch.run_command("Pause jobs", entity_id=CID, user="asha")
    tok = res.pending_action.token
    with pytest.raises(PendingActionError) as wrong_client:
        orch.confirm(tok, OTHER, user="asha")
    assert wrong_client.value.code == "wrong_client"
    with pytest.raises(PendingActionError) as wrong_user:
        orch.confirm(tok, CID, user="someone_else")
    assert wrong_user.value.code == "wrong_user"
    assert not is_workflow_paused(isolated_db, CID, "jobs_find_check")
    assert not is_workflow_paused(isolated_db, OTHER, "jobs_find_check")
    # A mismatch does not burn the token for the right person.
    orch.confirm(tok, CID, user="asha")
    assert is_workflow_paused(isolated_db, CID, "jobs_find_check")


def test_cancel_burns_token(isolated_db: Session, orch: ClaudeAgentOrchestrator) -> None:
    res = orch.run_command("Stop all sending", entity_id=CID)
    out = orch.cancel(res.pending_action.token, CID)
    assert "Nothing was changed" in out.reply
    with pytest.raises(PendingActionError):
        orch.confirm(res.pending_action.token, CID)
    assert not is_sending_stopped(isolated_db)


# ---------------------------------------------------------------- 4. kill switch respected


def test_kill_switch_blocks_confirmed_send(isolated_db: Session, orch: ClaudeAgentOrchestrator) -> None:
    item = _item(isolated_db)
    set_stop_all_sending(isolated_db, active=True, reason="test", set_by="test")
    res = orch.run_command(f"Approve #{item.id} and send it", entity_id=CID)
    assert res.pending_action is not None
    assert any("Stop all sending is ON" in w for w in res.pending_action.warnings)
    done = orch.confirm(res.pending_action.token, CID)
    assert done.steps_executed[0].status == "error"
    assert "stopped" in done.reply.lower()
    isolated_db.refresh(item)
    assert item.decision == "pending"
    assert isolated_db.scalars(select(SendRecord)).all() == []


def test_paused_workflow_blocks_confirmed_send(isolated_db: Session, orch: ClaudeAgentOrchestrator) -> None:
    from core.workflow.accuracy import set_workflow_pause

    item = _item(isolated_db)
    set_workflow_pause(isolated_db, client_id=CID, workflow="outbound_lead_find", paused=True, set_by="test")
    res = orch.run_command(f"Approve #{item.id} and send it", entity_id=CID)
    done = orch.confirm(res.pending_action.token, CID)
    assert done.steps_executed[0].status == "error" and "paused" in done.reply.lower()
    assert isolated_db.scalars(select(SendRecord)).all() == []


# ---------------------------------------------------------------- 5. activity feed honest counts


def test_activity_feed_counts_and_isolation(isolated_db: Session) -> None:
    now = datetime.now(timezone.utc)
    run = RunRecord(client_id=CID, workflow="jobs_scan", trigger="schedule", status="completed", counts_json={"new_finds": 18, "qualified": 8, "drafted": 3}, summary="x", started_at=now - timedelta(minutes=5))
    isolated_db.add(run)
    isolated_db.add(RunRecord(client_id=OTHER, workflow="jobs_scan", status="completed", counts_json={"new_finds": 99, "qualified": 50}, started_at=now))
    isolated_db.flush()
    isolated_db.add_all([
        AICallRecord(client_id=CID, run_id=run.id, helper_name="lead_checker_jobs", ai_mode="practice"),
        AICallRecord(client_id=CID, run_id=run.id, helper_name="bid_writer", ai_mode="real", cost_usd=0.01),
        AICallRecord(client_id=CID, run_id=None, helper_name="assistant", ai_mode="real", created_at=now - timedelta(minutes=1)),
        AICallRecord(client_id=OTHER, run_id=None, helper_name="assistant", ai_mode="real"),
        AlertRecord(client_id=CID, kind="run_failed", severity="warning", message="Gmail reader failed", created_at=now - timedelta(minutes=2)),
        AlertRecord(client_id="*", kind="kill_switch", severity="critical", message="All sending STOPPED by asha.", created_at=now - timedelta(minutes=3)),
        AlertRecord(client_id=OTHER, kind="run_failed", message="other client alert"),
        SendRecord(client_id=CID, pillar="outbound", channel="email", send_mode="api", sent_at=now - timedelta(minutes=4), idempotency_key="k1"),
        SendRecord(client_id=CID, pillar="communities", channel="reddit", send_mode="manual", live_url="https://reddit.com/x", sent_at=now - timedelta(minutes=6)),
        SendRecord(client_id=OTHER, pillar="outbound", channel="email", send_mode="api", idempotency_key="k2"),
    ])
    isolated_db.commit()

    feed = activity_feed(isolated_db, CID, limit=50)
    texts = [e["text"] for e in feed["events"]]
    assert "Job Finder checked 18 jobs, 8 good fits, 3 drafts written" in texts
    run_ev = next(e for e in feed["events"] if e["id"] == f"run-{run.id}")
    assert run_ev["helper"] == "Job Finder" and "AI real x1" in run_ev["chips"] and "AI practice x1" in run_ev["chips"]
    assert any(t.startswith("Assistant made 1 AI call (real)") for t in texts)
    assert "Gmail reader failed" in texts and "All sending STOPPED by asha." in texts
    assert "Outbound: sent on email, confirmed by the platform" in texts
    assert "Communities: posted on reddit by a person" in texts
    assert feed["totals"] == {"runs": 1, "ai_calls": 3, "alerts": 2, "sends": 2}
    joined = " ".join(texts)
    assert "99" not in joined and "other client alert" not in joined
    assert [e["kind"] for e in feed["events"]][:2] == ["ai_call", "alert"]  # newest first


def test_activity_feed_empty_client(isolated_db: Session) -> None:
    feed = activity_feed(isolated_db, OTHER, limit=10)
    assert feed["totals"]["runs"] == 0 and feed["totals"]["sends"] == 0


# ---------------------------------------------------------------- 6. real-mode tool loop with a mocked Anthropic client


def _fake_anthropic(monkeypatch: pytest.MonkeyPatch, rounds: list[list[SimpleNamespace]], calls: list[dict]) -> None:
    class FakeMessages:
        def create(self, **kwargs):
            calls.append(kwargs)
            content = rounds[min(len(calls) - 1, len(rounds) - 1)]
            return SimpleNamespace(content=content, usage=SimpleNamespace(input_tokens=100, output_tokens=20))

    class FakeAnthropic:
        def __init__(self, api_key: str = "", **_kw) -> None:
            self.api_key = api_key
            self.messages = FakeMessages()

    monkeypatch.setitem(sys.modules, "anthropic", SimpleNamespace(Anthropic=FakeAnthropic))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-key")


def test_real_mode_tool_loop(isolated_db: Session, store: PendingActionStore, monkeypatch: pytest.MonkeyPatch) -> None:
    _item(isolated_db)
    calls: list[dict] = []
    _fake_anthropic(monkeypatch, [
        [SimpleNamespace(type="tool_use", id="t1", name="inbox_summary", input={})],
        [SimpleNamespace(type="tool_use", id="t2", name="stop_all_sending", input={"reason": "audit"})],
        [SimpleNamespace(type="text", text="You have 1 item waiting. Stopping all sending needs your confirmation.")],
    ], calls)
    orch = ClaudeAgentOrchestrator(isolated_db, store=store)
    monkeypatch.setattr(orch, "claude_ready", lambda _cid: True)

    res = orch.run_command("What's waiting, and then stop all sending", entity_id=CID)
    assert res.mode == "real"
    assert [(s.tool, s.status) for s in res.steps_executed] == [("inbox_summary", "ok"), ("stop_all_sending", "pending")]
    assert res.pending_action is not None and res.pending_action.tool == "stop_all_sending"
    assert not is_sending_stopped(isolated_db)  # model call alone never flips the switch
    assert len(calls) == 3
    model, _cfg = ClaudeAgentOrchestrator.thinker_model()
    assert calls[0]["model"] == model
    sent_tools = {t["name"] for t in calls[0]["tools"]}
    assert sent_tools == {t.name for t in visible_tools()} and sent_tools < set(TOOLS)
    assert "money_overview" not in sent_tools and "inbox_summary" in sent_tools  # hidden pillars are not offered to the model
    # tool result fed back to the model is the real count
    tool_msg = calls[1]["messages"][2]["content"][0]["content"]  # same list object, so index the first tool result
    assert '"pending": 1' in tool_msg
    ai = isolated_db.scalars(select(AICallRecord).where(AICallRecord.helper_name == "assistant")).all()
    assert len(ai) == 3 and all(a.ai_mode == "real" and a.client_id == CID for a in ai)

    orch.confirm(res.pending_action.token, CID)
    assert is_sending_stopped(isolated_db)


def test_real_mode_sends_earlier_turns_as_history(isolated_db: Session, store: PendingActionStore, monkeypatch: pytest.MonkeyPatch) -> None:
    from core.agent.orchestrator import history_messages

    calls: list[dict] = []
    _fake_anthropic(monkeypatch, [[SimpleNamespace(type="text", text="Approving the second one needs your confirmation.")]], calls)
    orch = ClaudeAgentOrchestrator(isolated_db, store=store)
    monkeypatch.setattr(orch, "claude_ready", lambda _cid: True)
    history = [
        {"role": "assistant", "text": "Welcome"},  # dropped: Claude needs the user to speak first
        {"role": "user", "text": "Show my inbox"},
        {"role": "assistant", "text": "Two items: #4 Acme reply, #7 Beta proposal."},
    ]
    orch.run_command("approve the second one", entity_id=CID, history=history)
    msgs = calls[0]["messages"]
    assert [m["role"] for m in msgs[:3]] == ["user", "assistant", "user"]
    assert msgs[0]["content"] == "Show my inbox"
    assert "#7 Beta proposal" in msgs[1]["content"]
    assert msgs[2]["content"].endswith("approve the second one")

    # caps: only the last 10 turns, roles merged so they alternate, long text cut
    many = [{"role": "user" if i % 2 == 0 else "assistant", "text": f"turn {i} " + "x" * 3000} for i in range(30)]
    out = history_messages(many)
    assert len(out) == 10 and out[0]["role"] == "user" and "turn 20" in out[0]["content"]
    assert all(len(m["content"]) <= 1500 for m in out)
    merged = history_messages([{"role": "user", "text": "a"}, {"role": "user", "text": "b"}, {"role": "bot", "text": "c"}])
    assert merged == [{"role": "user", "content": "a\n\nb"}]


def test_real_mode_failure_falls_back_honestly(isolated_db: Session, store: PendingActionStore, monkeypatch: pytest.MonkeyPatch) -> None:
    class Boom:
        def __init__(self, *a, **k) -> None:
            raise RuntimeError("network down")

    monkeypatch.setitem(sys.modules, "anthropic", SimpleNamespace(Anthropic=Boom))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-key")
    orch = ClaudeAgentOrchestrator(isolated_db, store=store)
    monkeypatch.setattr(orch, "claude_ready", lambda _cid: True)
    res = orch.run_command("Give me the inbox summary", entity_id=CID)
    assert res.mode == "practice"
    assert "Claude call failed" in res.reply and "network down" in res.reply
    assert res.steps_executed[0].tool == "inbox_summary"


def test_mode_is_practice_without_healthy_claude(isolated_db: Session) -> None:
    assert ClaudeAgentOrchestrator(isolated_db).resolve_mode(CID) == "practice"


# ---------------------------------------------------------------- 7. HTTP routes


@pytest.fixture()
def client(isolated_db: Session, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    from core.assistant import confirm as confirm_mod
    from core.db import connection as db_conn
    from dashboard.api.routes.agent import router

    monkeypatch.setattr(confirm_mod, "pending_store", PendingActionStore())
    import core.agent.orchestrator as orch_mod

    monkeypatch.setattr(orch_mod, "pending_store", confirm_mod.pending_store)
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[db_conn.get_db] = lambda: isolated_db
    monkeypatch.setitem(sys.modules, "faster_whisper", None)
    return TestClient(app)


def test_http_command_confirm_cancel_activity(client: TestClient, isolated_db: Session) -> None:
    r = client.post("/api/agent/command", json={"message": "Pause jobs", "entity_id": CID})
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["mode"] == "practice" and "swarm_events" not in data
    tok = data["pending_action"]["token"]
    assert data["pending_action"]["client_id"] == CID

    assert client.post("/api/agent/confirm", json={"token": tok, "entity_id": OTHER}).status_code == 409
    ok = client.post("/api/agent/confirm", json={"token": tok, "entity_id": CID})
    assert ok.status_code == 200, ok.text
    assert is_workflow_paused(isolated_db, CID, "jobs_find_check")
    again = client.post("/api/agent/confirm", json={"token": tok, "entity_id": CID})
    assert again.status_code == 409

    stop = client.post("/api/agent/command", json={"message": "stop all sending", "entity_id": CID}).json()
    cancel = client.post("/api/agent/cancel", json={"token": stop["pending_action"]["token"], "entity_id": CID})
    assert cancel.status_code == 200 and not is_sending_stopped(isolated_db)

    feed = client.get(f"/api/agent/activity?client_id={CID}&limit=20")
    assert feed.status_code == 200
    body = feed.json()
    assert body["client_id"] == CID and any("paused" in e["text"].lower() for e in body["events"])

    brief = client.post(f"/api/agent/autopilot?entity_id={CID}")
    assert brief.status_code == 200
    assert [s["tool"] for s in brief.json()["steps_executed"]] == ["inbox_summary", "today_tasks", "controls_status"]  # inbound pillar is hidden by default

    mode = client.get(f"/api/agent/mode?entity_id={CID}").json()
    assert mode["mode"] == "practice"

    t = client.post("/api/agent/transcribe", files={"file": ("voice.webm", io.BytesIO(b"RIFF0000WAVE"), "audio/webm")})
    assert t.status_code == 200 and t.json()["available"] is False
