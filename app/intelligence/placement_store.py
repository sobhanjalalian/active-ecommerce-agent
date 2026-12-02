"""Read observed media placements from the database and hand them to the pure logic (placements.py)."""

from __future__ import annotations

from sqlalchemy import select

from app.db import as_utc, media_placements
from app.intelligence import placements as pl

_COLS = ("run_id", "platform", "placement_type", "page", "position", "advertiser", "title", "target_url",
         "evidence_uri", "observed_at", "origin")


def load_rows(conn, *, platform: str | None = None, max_looks: int = 20) -> list[dict]:
    """Rows of the newest `max_looks` runs per shop; times attached as UTC."""
    t = media_placements
    q = select(*[t.c[c] for c in _COLS]).order_by(t.c.observed_at.desc(), t.c.placement_type, t.c.position)
    if platform:
        q = q.where(t.c.platform == platform)
    seen: dict[str, list] = {}
    keep = []
    for r in conn.execute(q).mappings():
        d = dict(r)
        d["observed_at"] = as_utc(d["observed_at"])
        runs = seen.setdefault(d["platform"], [])
        if d["run_id"] not in runs:
            runs.append(d["run_id"])
        if len(runs) <= max_looks:
            keep.append(d)
    return keep


def overview(conn, **kw) -> list[dict]:
    return pl.overview(load_rows(conn, **kw))


def history(conn, platform: str, max_looks: int = 50) -> list[dict]:
    return pl.history(pl.looks(load_rows(conn, platform=platform, max_looks=max_looks)).get(platform, []))


def latest_look(conn, platform: str) -> dict | None:
    ls = pl.looks(load_rows(conn, platform=platform, max_looks=1)).get(platform)
    return ls[-1] if ls else None
