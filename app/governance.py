"""System-wide audit log. Every human decision and every data-changing run writes one event."""

from __future__ import annotations

from sqlalchemy import insert, select
from sqlalchemy.engine import Connection

from app.db import as_utc, audit_events, utcnow

SECRET_KEYS = ("password", "token", "secret", "credential", "authorization", "cookie")


def _redact(detail):
    if isinstance(detail, dict):
        return {k: ("***" if any(s in k.lower() for s in SECRET_KEYS) else _redact(v)) for k, v in detail.items()}
    if isinstance(detail, list):
        return [_redact(v) for v in detail]
    return detail


def audit(conn: Connection, actor: str, action: str, entity_type: str | None = None,
          entity_id: str | None = None, detail: dict | None = None) -> None:
    conn.execute(insert(audit_events).values(at=utcnow(), actor=actor, action=action, entity_type=entity_type,
                                             entity_id=entity_id, detail=_redact(detail or {})))


def list_audit(conn: Connection, limit: int = 100, offset: int = 0, action: str | None = None) -> list[dict]:
    q = select(audit_events).order_by(audit_events.c.audit_id.desc()).limit(limit).offset(offset)
    if action:
        q = q.where(audit_events.c.action == action)
    rows = [dict(r._mapping) for r in conn.execute(q)]
    for r in rows:
        r["at"] = as_utc(r["at"])
    return rows
