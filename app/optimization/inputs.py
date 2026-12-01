"""Build optimizer inputs from stored media performance (I/O side, kept apart from the pure optimizer)."""

from __future__ import annotations

from datetime import date

from sqlalchemy import select
from sqlalchemy.engine import Connection

from app.analytics.kpi import media_kpis
from app.db import media_performance_daily
from app.optimization.budget import LineInput


def lines_from_history(conn: Connection, *, level: str = "platform", date_from: date | None = None,
                       date_to: date | None = None, overrides: dict[str, dict] | None = None,
                       platforms: list[str] | None = None) -> list[LineInput]:
    group = "campaign" if level == "campaign" else "platform"
    margins: dict[tuple, list] = {}
    for r in conn.execute(select(media_performance_daily.c.platform, media_performance_daily.c.campaign_id,
                                 media_performance_daily.c.gross_margin)).mappings():
        key = (r["platform"], r["campaign_id"] if group == "campaign" else None)
        margins.setdefault(key, []).append(r["gross_margin"])
    lines = []
    seen = set()
    for k in media_kpis(conn, group_by=group, date_from=date_from, date_to=date_to):
        if platforms is not None and k["platform"] not in platforms:
            continue                       # a platform the manager left out of the plan
        cid = k.get("campaign_id") if group == "campaign" else None
        lid = f"{k['platform']}:{cid}" if cid else k["platform"]
        ms = margins.get((k["platform"], cid), [])
        margin = (sum(ms) / len(ms)) if ms and all(m is not None for m in ms) else None
        days = (k["date_to"] - k["date_from"]).days + 1
        x = LineInput(line_id=lid, platform=k["platform"], campaign_id=cid, historical_spend=k["spend"],
                      attributed_revenue=k["attributed_revenue"], gross_margin=margin, days_of_data=days,
                      estimated=k["estimated_rows"] > 0, mixed_attribution=k["mixed_attribution"],
                      attribution_methods=k["attribution_methods"],
                      origin="SIMULATED" if "SIMULATED" in k["data_origins"] else
                      ("LIVE" if k["data_origins"] == ["LIVE"] else "IMPORTED"))
        for f, v in (overrides or {}).get(lid, {}).items():
            if hasattr(x, f) and f not in ("line_id", "platform", "campaign_id"):
                setattr(x, f, v)
        lines.append(x)
        seen.add(lid)
    # a platform the manager wants in the plan but with no history at all: explicit INSUFFICIENT_DATA line
    for p in platforms or []:
        if group == "platform" and p not in seen:
            x = LineInput(line_id=p, platform=p)
            for f, v in (overrides or {}).get(p, {}).items():
                if hasattr(x, f) and f not in ("line_id", "platform", "campaign_id"):
                    setattr(x, f, v)
            lines.append(x)
    return lines
