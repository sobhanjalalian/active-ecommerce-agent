"""Recommendation store and the human approval workflow.

Agents can only *create* recommendations (status PENDING). Approve / edit / reject is a human
action taken by the signed-in manager; it records a decision and an audit event and executes
nothing outside the system (no price, budget, campaign or message change).

A recommendation is identified by `dedup_key`; re-running an agent on the same evidence does not
create a duplicate. When the evidence changes, the earlier pending recommendation for the same
entity is marked SUPERSEDED.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field

from sqlalchemy import and_, insert, select, update
from sqlalchemy.engine import Connection

from app.db import as_utc, recommendations, utcnow
from app.governance import audit

PENDING, APPROVED, EDITED, REJECTED, SUPERSEDED = "PENDING", "APPROVED", "EDITED", "REJECTED", "SUPERSEDED"


class DecisionError(Exception):
    pass


@dataclass
class Recommendation:
    agent: str
    entity_type: str
    entity_id: str
    finding: str
    severity: str
    priority: float
    evidence: list[dict]
    source: str
    confidence: float
    data_freshness: str
    suggested_action: str
    expected_impact: str | None
    risk: str | None
    origin: str
    evidence_key: str                  # what the finding is based on; part of the dedup key
    tool_calls: list[dict] = field(default_factory=list)


def save(conn: Connection, r: Recommendation) -> tuple[str, bool]:
    """Returns (recommendation_id, created)."""
    key = f"{r.agent}|{r.entity_type}|{r.entity_id}|{r.evidence_key}"
    existing = conn.execute(select(recommendations.c.recommendation_id).where(
        recommendations.c.dedup_key == key)).first()
    if existing:
        return existing[0], False
    conn.execute(update(recommendations).where(and_(
        recommendations.c.agent == r.agent, recommendations.c.entity_type == r.entity_type,
        recommendations.c.entity_id == r.entity_id, recommendations.c.approval_status == PENDING))
        .values(approval_status=SUPERSEDED))
    rid = "REC-" + uuid.uuid4().hex[:10]
    ev = list(r.evidence) + ([{"type": "tool_trace", "calls": r.tool_calls}] if r.tool_calls else [])
    conn.execute(insert(recommendations).values(
        recommendation_id=rid, agent=r.agent, entity_type=r.entity_type, entity_id=r.entity_id, finding=r.finding,
        severity=r.severity, priority=r.priority, evidence=ev, source=r.source, confidence=r.confidence,
        data_freshness=r.data_freshness, suggested_action=r.suggested_action, expected_impact=r.expected_impact,
        risk=r.risk, origin=r.origin, created_at=utcnow(), approval_status=PENDING, dedup_key=key))
    audit(conn, f"agent:{r.agent}", "recommendation.created", "recommendation", rid,
          {"entity": f"{r.entity_type}:{r.entity_id}", "severity": r.severity})
    return rid, True


def _row(r) -> dict:
    d = dict(r)
    d["created_at"], d["decided_at"] = as_utc(d["created_at"]), as_utc(d["decided_at"])
    return d


def list_recommendations(conn: Connection, *, status=None, agent=None, limit=50, offset=0) -> dict:
    q = select(recommendations)
    if status:
        q = q.where(recommendations.c.approval_status == status)
    if agent:
        q = q.where(recommendations.c.agent == agent)
    rows = [_row(r) for r in conn.execute(q.order_by(recommendations.c.priority.desc(),
                                                     recommendations.c.created_at.desc())).mappings()]
    return {"total": len(rows), "items": rows[offset:offset + limit]}


def get(conn: Connection, rid: str) -> dict:
    r = conn.execute(select(recommendations).where(recommendations.c.recommendation_id == rid)).mappings().first()
    if r is None:
        raise KeyError(rid)
    return _row(r)


def decide(conn: Connection, rid: str, actor: str, *, approve: bool, edited_action: str | None = None,
           note: str = "") -> dict:
    if not actor or actor.startswith("agent:"):
        raise DecisionError("only a signed-in person can approve or reject a recommendation")
    r = get(conn, rid)
    if r["approval_status"] != PENDING:
        raise DecisionError(f"recommendation is {r['approval_status']}, not pending")
    if approve:
        final = edited_action.strip() if edited_action and edited_action.strip() else r["suggested_action"]
        status = EDITED if final != r["suggested_action"] else APPROVED
    else:
        final, status = None, REJECTED
    conn.execute(update(recommendations).where(recommendations.c.recommendation_id == rid).values(
        approval_status=status, decided_by=actor, decided_at=utcnow(), final_action=final, decision_note=note or None))
    audit(conn, actor, f"recommendation.{status.lower()}", "recommendation", rid,
          {"final_action": final, "note": note, "executed_externally": False})
    return get(conn, rid)
