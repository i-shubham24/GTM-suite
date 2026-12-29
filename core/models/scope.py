"""Single client-isolation helper so queries cannot mix Humble Solutions and AssignXperts."""

from __future__ import annotations

from typing import Any, TypeVar

from sqlalchemy import Select, select
from sqlalchemy.orm import Session

TModel = TypeVar("TModel")


def require_client_id(client_id: str | None) -> str:
    """Validate and normalize a required client identifier."""
    clean = (client_id or "").strip()
    if not clean:
        raise ValueError("client_id is required for all scoped database queries")
    return clean


def scoped_select(model: type[TModel], client_id: str, *extra_filters: Any) -> Select[tuple[TModel]]:
    """Build a SQLAlchemy select() statement strictly filtered by client_id or entity_id."""
    cid = require_client_id(client_id)
    if hasattr(model, "client_id"):
        stmt = select(model).where(getattr(model, "client_id") == cid)
    elif hasattr(model, "entity_id"):
        stmt = select(model).where(getattr(model, "entity_id") == cid)
    elif hasattr(model, "id") and getattr(model, "__tablename__", "") == "entities":
        stmt = select(model).where(getattr(model, "id") == cid)
    else:
        raise TypeError(f"Model {model.__name__} does not define client_id or entity_id")

    for expr in extra_filters:
        stmt = stmt.where(expr)
    return stmt


def verify_client_record(db: Session, model: type[TModel], record_id: int, client_id: str) -> TModel | None:
    """Fetch a single row by primary key only if it belongs to the given client_id."""
    stmt = scoped_select(model, client_id, getattr(model, "id") == record_id)
    return db.scalars(stmt).first()
