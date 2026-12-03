"""The `scrape_runs` table: one row per run of the daily web scraping (written by app.connectors.daily_all)."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import insert, select, update
from sqlalchemy.engine import Connection

from app.db import as_utc, scrape_runs


def _ts(x) -> datetime | None:
    if x is None or isinstance(x, datetime):
        return x
    return datetime.fromisoformat(str(x))


def record(conn: Connection, run: dict) -> None:
    """Insert or replace the run (a re-run of the agent on the same run updates it)."""
    row = {"run_id": run["run_id"], "day": run["date"], "trigger": run.get("trigger") or "manual",
           "started_at": _ts(run["started_at"]), "finished_at": _ts(run.get("finished_at")), "status": run["status"],
           "steps": run.get("steps") or [], "outcomes": run.get("outcomes") or [], "issues": run.get("issues") or [],
           "counts": run.get("counts") or {}, "agent": run.get("agent")}
    if conn.execute(select(scrape_runs.c.run_id).where(scrape_runs.c.run_id == run["run_id"])).first():
        conn.execute(update(scrape_runs).where(scrape_runs.c.run_id == run["run_id"]).values(**row))
    else:
        conn.execute(insert(scrape_runs).values(**row))


def set_agent(conn: Connection, run_id: str, brief: dict, name: str = "market") -> None:
    """Keep one agent's brief on the run; the `agent` column holds {agent name: brief} for every agent of the run."""
    r = conn.execute(select(scrape_runs.c.agent).where(scrape_runs.c.run_id == run_id)).first()
    have = _agents(r[0] if r else None)
    conn.execute(update(scrape_runs).where(scrape_runs.c.run_id == run_id).values(agent={**have, name: brief}))


def _agents(agent: dict | None) -> dict:
    if not agent:
        return {}
    if "headline" in agent:                       # a run stored before there was more than one agent
        return {agent.get("agent") or "market": agent}
    return dict(agent)


def brief(run: dict | None, name: str) -> dict | None:
    """The brief of one agent on a run, or None."""
    return _agents((run or {}).get("agent")).get(name)


def _row(r) -> dict:
    d = dict(r)
    d["started_at"], d["finished_at"] = as_utc(d["started_at"]), as_utc(d["finished_at"])
    return d


def latest(conn: Connection, limit: int = 20) -> list[dict]:
    q = select(scrape_runs).order_by(scrape_runs.c.started_at.desc()).limit(limit)
    return [_row(r) for r in conn.execute(q).mappings()]


def get(conn: Connection, run_id: str) -> dict | None:
    r = conn.execute(select(scrape_runs).where(scrape_runs.c.run_id == run_id)).mappings().first()
    return _row(r) if r else None


def last_ok_at(conn: Connection) -> datetime | None:
    r = conn.execute(select(scrape_runs.c.finished_at).where(scrape_runs.c.status.in_(("ok", "partial")))
                     .order_by(scrape_runs.c.started_at.desc()).limit(1)).first()
    return as_utc(r[0]) if r else None
