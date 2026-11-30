"""Media KPI engine. Pure functions; formulas (docs/V2_BUDGET_OPTIMIZATION.md §KPIs):

    CTR  = clicks / impressions
    CPC  = spend / clicks
    CPM  = spend / impressions × 1000
    ROAS = attributed revenue / spend
    CPA  = spend / attributed orders

A KPI is None (NOT_AVAILABLE) when its numerator or denominator is missing or the denominator is 0.
A sum is only reported when every row reported that field; otherwise it is None and `coverage`
says how many rows did report it (missing is never treated as zero).
Attributed revenue is attributed by the method recorded on each row, never inferred from total sales.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date

from sqlalchemy import and_, select
from sqlalchemy.engine import Connection

from app.db import media_performance_daily


def safe_div(n, d, scale: float = 1.0):
    if n is None or d is None or d == 0:
        return None
    return n / d * scale


def _sum(rows, f):
    vals = [r[f] for r in rows]
    present = [v for v in vals if v is not None]
    return (sum(present) if len(present) == len(vals) and vals else None), len(present)


def kpis(rows: list[dict]) -> dict:
    n = len(rows)
    spend, _ = _sum(rows, "spend")
    impressions, c_imp = _sum(rows, "impressions")
    clicks, c_clk = _sum(rows, "clicks")
    revenue, c_rev = _sum(rows, "attributed_revenue")
    orders, c_ord = _sum(rows, "attributed_orders")
    methods = sorted({r["attribution_method"] for r in rows})
    est = sum(bool(r.get("is_estimated")) for r in rows)
    origins = sorted({r["origin"] for r in rows})
    return {
        "rows": n, "spend": spend, "impressions": impressions, "clicks": clicks,
        "attributed_revenue": revenue, "attributed_orders": orders,
        "ctr": safe_div(clicks, impressions), "cpc": safe_div(spend, clicks), "cpm": safe_div(spend, impressions, 1000),
        "roas": safe_div(revenue, spend), "cpa": safe_div(spend, orders),
        "coverage": {"impressions": c_imp, "clicks": c_clk, "attributed_revenue": c_rev, "attributed_orders": c_ord},
        "attribution_methods": methods,
        "mixed_attribution": len(methods) > 1,
        "estimated_rows": est, "data_origins": origins,
    }


def media_kpis(conn: Connection, *, group_by: str = "platform", platform: str | None = None,
               date_from: date | None = None, date_to: date | None = None) -> list[dict]:
    t = media_performance_daily
    q = select(t)
    conds = []
    if platform:
        conds.append(t.c.platform == platform)
    if date_from:
        conds.append(t.c.date >= date_from)
    if date_to:
        conds.append(t.c.date <= date_to)
    if conds:
        q = q.where(and_(*conds))
    rows = [dict(r) for r in conn.execute(q).mappings()]
    keys = {"platform": ("platform",), "campaign": ("platform", "campaign_id"), "total": ()}[group_by]
    groups: dict[tuple, list] = defaultdict(list)
    for r in rows:
        groups[tuple(r[k] for k in keys)].append(r)
    out = []
    for k, rs in sorted(groups.items()):
        out.append({**dict(zip(keys, k)), "date_from": min(r["date"] for r in rs), "date_to": max(r["date"] for r in rs),
                    **kpis(rs)})
    return out
