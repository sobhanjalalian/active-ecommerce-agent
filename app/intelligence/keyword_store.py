"""Read keyword rankings from the database and hand them to the pure rank logic (keyword_ranks.py)."""

from __future__ import annotations

from sqlalchemy import select

from app.db import as_utc, keyword_rankings
from app.intelligence import keyword_ranks as kr

_COLS = ("run_id", "platform", "keyword", "platform_product_id", "title", "brand", "rank", "is_sponsored",
         "observed_at", "origin")


def load_rows(conn, *, platform: str | None = None, keyword: str | None = None, max_snapshots: int = 20) -> list[dict]:
    """Rows of the newest `max_snapshots` runs per (shop, keyword); times attached as UTC."""
    t = keyword_rankings
    q = select(*[t.c[c] for c in _COLS]).order_by(t.c.observed_at.desc(), t.c.rank)
    if platform:
        q = q.where(t.c.platform == platform)
    if keyword:
        q = q.where(t.c.keyword == keyword)
    rows = []
    for r in conn.execute(q).mappings():
        d = dict(r)
        d["observed_at"] = as_utc(d["observed_at"])
        rows.append(d)
    # keep only the newest runs of each (platform, keyword)
    seen: dict[tuple, list] = {}
    keep = []
    for d in rows:                                           # newest first
        runs = seen.setdefault((d["platform"], d["keyword"]), [])
        if d["run_id"] not in runs:
            runs.append(d["run_id"])
        if len(runs) <= max_snapshots:
            keep.append(d)
    return keep


def overview(conn, **kw) -> list[dict]:
    return kr.overview(load_rows(conn, **kw))


def history(conn, platform: str, keyword: str, max_snapshots: int = 50) -> list[dict]:
    snaps = kr.snapshots(load_rows(conn, platform=platform, keyword=keyword, max_snapshots=max_snapshots))
    return kr.history(snaps.get((platform, keyword), []))
