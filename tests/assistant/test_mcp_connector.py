"""GTM Suite MCP connector: protocol, auth, per-company isolation and confirm-before-acting."""

from __future__ import annotations

import json
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from core.db import connection as db_conn
from core.db.models import InboxItemRecord

TOKEN = "t" * 32


@pytest.fixture()
def client(isolated_db: Session, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    from dashboard.api.routes import mcp as mcp_mod

    s = mcp_mod.get_settings().model_copy(update={"mcp_tokens": f"tester:{TOKEN}", "auth_enabled": True})
    monkeypatch.setattr(mcp_mod, "get_settings", lambda: s)
    app = FastAPI()
    app.include_router(mcp_mod.router)
    app.dependency_overrides[db_conn.get_db] = lambda: isolated_db
    return TestClient(app)


def rpc(client: TestClient, method: str, params: dict[str, Any] | None = None, *, token: str = TOKEN, msg_id: int = 1) -> Any:
    return client.post("/mcp", json={"jsonrpc": "2.0", "id": msg_id, "method": method, "params": params or {}}, headers={"Authorization": f"Bearer {token}"})


def call(client: TestClient, name: str, args: dict[str, Any]) -> dict[str, Any]:
    res = rpc(client, "tools/call", {"name": name, "arguments": args})
    assert res.status_code == 200, res.text
    return json.loads(res.json()["result"]["content"][0]["text"])


def _pending_item(db: Session, client_id: str, title: str) -> InboxItemRecord:
    item = InboxItemRecord(client_id=client_id, pillar="communities", platform="reddit", title=title, draft_text="Helpful reply text.", decision="pending", source_ref=f"t:{title}")
    db.add(item)
    db.commit()
    return item


def test_requires_a_valid_token(client: TestClient) -> None:
    assert rpc(client, "tools/list", token="wrong" * 8).status_code == 401
    assert client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "ping"}).status_code == 401


def test_initialize_and_tool_list_need_a_company(client: TestClient) -> None:
    init = rpc(client, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}).json()["result"]
    assert init["protocolVersion"] == "2025-06-18" and init["serverInfo"]["name"] == "gtm-suite"
    assert client.post("/mcp", json={"jsonrpc": "2.0", "method": "notifications/initialized"}, headers={"Authorization": f"Bearer {TOKEN}"}).status_code == 202

    tools = {t["name"]: t for t in rpc(client, "tools/list").json()["result"]["tools"]}
    for must in ("today", "confirm_action", "inbox_item_detail", "communities_draft_reply", "content_weekly_plan", "outbound_check_replies"):
        assert must in tools
    assert "money_overview" not in tools and "tenders_list_bids" not in tools  # hidden pillars
    assert tools["inbox_item_detail"]["inputSchema"]["required"][0] == "company"


def test_other_company_items_are_invisible(client: TestClient, isolated_db: Session) -> None:
    humble = _pending_item(isolated_db, "humble_solutions", "Humble thread")
    out = call(client, "inbox_item_detail", {"company": "assignxperts", "inbox_id": humble.id})
    assert "not found" in out["result"]
    ok = call(client, "inbox_item_detail", {"company": "humble_solutions", "inbox_id": humble.id})
    assert ok["data"]["draft_text"] == "Helpful reply text."


def test_actions_wait_for_confirmation_bound_to_company(client: TestClient, isolated_db: Session) -> None:
    item = _pending_item(isolated_db, "humble_solutions", "To reject")
    pending = call(client, "inbox_reject", {"company": "humble_solutions", "inbox_id": item.id, "reason": "not relevant"})
    assert pending["status"] == "waiting_for_confirmation"
    isolated_db.refresh(item)
    assert item.decision == "pending"  # nothing happened yet

    wrong = call(client, "confirm_action", {"company": "assignxperts", "confirm_token": pending["confirm_token"]})
    assert wrong["status"] == "error"

    done = call(client, "confirm_action", {"company": "humble_solutions", "confirm_token": pending["confirm_token"]})
    assert done["status"] == "ok"
    isolated_db.refresh(item)
    assert item.decision == "rejected"
    again = call(client, "confirm_action", {"company": "humble_solutions", "confirm_token": pending["confirm_token"]})
    assert again["status"] == "error"  # single use


def test_unknown_company_is_refused(client: TestClient) -> None:
    out = call(client, "today", {"company": "someone_else"})
    assert out["status"] == "error"


def test_writers_learn_from_this_brands_rejections_only(isolated_db: Session) -> None:
    from core.ai.runner import HelperRunner

    for cid, why in (("humble_solutions", "Too salesy, no pricing talk"), ("assignxperts", "Mentions the wrong brand")):
        isolated_db.add(InboxItemRecord(client_id=cid, pillar="communities", platform="reddit", title="t", draft_text="x",
                                        decision="rejected", reason=why, source_ref=f"rej:{cid}"))
    isolated_db.add(InboxItemRecord(client_id="humble_solutions", pillar="communities", platform="reddit", title="t", draft_text="x",
                                    decision="rejected", reason="Rejected by operator", source_ref="rej:generic"))
    isolated_db.commit()
    prompt = HelperRunner(isolated_db, "humble_solutions")._build_full_system_prompt("You write replies.", [], "reply_writer")
    assert "Too salesy, no pricing talk" in prompt
    assert "Mentions the wrong brand" not in prompt and "Rejected by operator" not in prompt
    assert "RECENT REJECTIONS" not in HelperRunner(isolated_db, "humble_solutions")._build_full_system_prompt("x", [], "lead_checker_threads")
