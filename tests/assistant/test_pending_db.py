"""Confirm tokens stored in the database: same rules as the in-memory store, and they survive a restart."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from core.assistant.confirm import DbPendingActionStore, PendingActionError
from core.db.models import AssistantPendingAction

CID = "humble_solutions"


class Clock:
    def __init__(self) -> None:
        self.t = datetime(2027, 1, 2, 9, 0, tzinfo=timezone.utc)

    def __call__(self) -> datetime:
        return self.t


def _make(store: DbPendingActionStore, db: Session, **over):
    kw = dict(tool="stop_all_sending", args={"reason": "audit"}, client_id=CID, user="priya", summary="Stop all sending", effect="Stops every send.", warnings=["Affects all clients"])
    kw.update(over)
    return store.create(db=db, **kw)


def test_created_action_is_stored_hashed_and_readable(isolated_db: Session) -> None:
    store = DbPendingActionStore()
    a = _make(store, isolated_db)
    rows = isolated_db.scalars(select(AssistantPendingAction)).all()
    assert len(rows) == 1
    assert rows[0].token_hash != a.token and len(rows[0].token_hash) == 64  # only the hash is stored
    peek = store.peek(a.token, db=isolated_db)
    assert peek is not None and peek.tool == "stop_all_sending" and peek.args == {"reason": "audit"} and peek.warnings == ["Affects all clients"]


def test_single_use_and_survives_restart(isolated_db: Session) -> None:
    a = _make(DbPendingActionStore(), isolated_db)
    restarted = DbPendingActionStore()  # a new process / second API worker
    got = restarted.consume(a.token, client_id=CID, user="priya", db=isolated_db)
    assert got.tool == "stop_all_sending"
    with pytest.raises(PendingActionError) as e:
        restarted.consume(a.token, client_id=CID, user="priya", db=isolated_db)
    assert e.value.code == "unknown"


def test_bound_to_client_and_user_without_burning(isolated_db: Session) -> None:
    store = DbPendingActionStore()
    a = _make(store, isolated_db)
    with pytest.raises(PendingActionError) as e:
        store.consume(a.token, client_id="assignxperts", user="priya", db=isolated_db)
    assert e.value.code == "wrong_client"
    with pytest.raises(PendingActionError) as e:
        store.consume(a.token, client_id=CID, user="ravi", db=isolated_db)
    assert e.value.code == "wrong_user"
    assert store.consume(a.token, client_id=CID, user="priya", db=isolated_db).tool == "stop_all_sending"


def test_expires_after_ten_minutes(isolated_db: Session) -> None:
    clock = Clock()
    store = DbPendingActionStore(clock=clock)
    a = _make(store, isolated_db)
    clock.t += timedelta(minutes=9, seconds=59)
    assert store.peek(a.token, db=isolated_db) is not None
    clock.t += timedelta(seconds=2)
    with pytest.raises(PendingActionError) as e:
        store.consume(a.token, client_id=CID, user="priya", db=isolated_db)
    assert e.value.code == "expired"
    assert store.peek(a.token, db=isolated_db) is None  # expired row removed


def test_cancel_burns_and_old_rows_are_swept(isolated_db: Session) -> None:
    clock = Clock()
    store = DbPendingActionStore(clock=clock)
    a = _make(store, isolated_db)
    store.cancel(a.token, client_id=CID, user="priya", db=isolated_db)
    with pytest.raises(PendingActionError):
        store.consume(a.token, client_id=CID, user="priya", db=isolated_db)
    _make(store, isolated_db)
    clock.t += timedelta(hours=1)
    _make(store, isolated_db)  # creating a new one sweeps expired rows
    assert len(isolated_db.scalars(select(AssistantPendingAction)).all()) == 1


def test_orchestrator_default_store_is_the_database(isolated_db: Session) -> None:
    from core.agent.orchestrator import ClaudeAgentOrchestrator
    from core.workflow.accuracy import is_sending_stopped

    orch = ClaudeAgentOrchestrator(isolated_db, force_mode="practice")
    res = orch.run_command("Stop all sending now", entity_id=CID)
    assert res.pending_action is not None
    assert isolated_db.scalars(select(AssistantPendingAction)).first() is not None
    # a fresh orchestrator (as after a restart) can still confirm it
    ClaudeAgentOrchestrator(isolated_db, force_mode="practice").confirm(res.pending_action.token, CID)
    assert is_sending_stopped(isolated_db)
