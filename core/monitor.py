"""Monitoring: turn deterministic rule results into findings (candidate cases).

`at(wb, hour)` gives the world as it was visible at a scenario hour: nothing accessed or
reported after that hour is visible, and freshness is measured from that hour.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field

import pandas as pd

from . import matching, rules
from .ingest import Workbook

TIME_COLS = {"observations": "access_hour", "stock": "report_hour", "evidence": "access_hour",
             "media_exec": "access_hour", "case_events": "event_hour", "cases": "opened_hour"}

ISSUE_DISCOUNT = "تخفیف"
ISSUE_OOS = "ناموجودی"
ISSUE_TITLE = "عنوان کالا"
ISSUE_CREATIVE = "خلاقه رسانه"
ISSUE_DESTINATION = "مقصد رسانه"
ISSUE_MEDIA_EVIDENCE = "شاهد رسانه ناکافی"


def at(wb: Workbook, hour: float) -> Workbook:
    """A copy of the workbook as visible at `hour` (<= original cutoff)."""
    hour = float(min(hour, wb.config.cutoff_hours))
    w = copy.copy(wb)
    w.config = copy.copy(wb.config)
    w.config.cutoff_day = int(hour // 24) + 1
    w.config.cutoff_hour_of_day = hour - (w.config.cutoff_day - 1) * 24
    w.tables = dict(wb.tables)
    for name, col in TIME_COLS.items():
        if name in w.tables and col in w.tables[name].columns:
            w.tables[name] = w.tables[name][w.tables[name][col] <= hour]
    if "sales" in w.tables:
        w.tables["sales"] = w.tables["sales"][w.tables["sales"]["day"] <= w.config.last_sales_day]
    return w


@dataclass
class Finding:
    issue_type: str
    account_id: str
    product_id: str | None
    scope_id: str                      # offer id or media commitment id
    location: str | None
    evidence_ref: str                  # observation / report id
    evidence_hour: float
    details: dict = field(default_factory=dict)

    @property
    def key(self) -> tuple:
        return (self.issue_type, self.account_id, self.scope_id)


def _loc(r) -> str:
    return f"{r['city']} / {r['location']}"


def findings(wb: Workbook) -> list[Finding]:
    out: list[Finding] = []
    cur = rules.offer_current_state(wb)
    stock = wb["stock"].sort_values("report_hour").groupby(["account_id", "product_id"]).tail(1)
    stock = stock.set_index(["account_id", "product_id"])

    for _, r in cur.iterrows():
        if r["time_status"] != rules.FRESH:
            continue        # stale / fetch error never opens a case; the agent asks for a fresh read
        if r["breach"]:
            out.append(Finding(ISSUE_DISCOUNT, r["account_id"], r["product_id"], r["offer_id"], _loc(r),
                               r["observation_id"], float(r["observed_hour"]),
                               {"observed_discount": float(r["observed_discount"]), "cap": float(r["discount_cap"]),
                                "policy_id": r["policy_id"]}))
        if r["availability"] == rules.OUT_OF_STOCK:
            key = (r["account_id"], r["product_id"])
            acc_stock = float(stock.loc[key, "available_units"]) if key in stock.index else None
            out.append(Finding(ISSUE_OOS, r["account_id"], r["product_id"], r["offer_id"], _loc(r),
                               r["observation_id"], float(r["observed_hour"]),
                               {"account_available_units": acc_stock,
                                "data_level_conflict": acc_stock is not None and acc_stock > 0}))

    m = rules.media_checks(wb)
    if len(m):
        latest = m.sort_values("report_hour").groupby("commitment_id").tail(1)
        for _, r in latest.iterrows():
            base = dict(account_id=r["account_id"], product_id=None, scope_id=r["commitment_id"], location=None,
                        evidence_ref=r["report_id"], evidence_hour=float(r["access_hour"]))
            if r["evidence_status"].startswith("شاهد ناکافی"):
                out.append(Finding(ISSUE_MEDIA_EVIDENCE, **base, details={"evidence_status": r["evidence_status"]}))
            elif r["creative_check"] == rules.TEXT_DIFFERENT:
                out.append(Finding(ISSUE_CREATIVE, **base, details={"planned": r["creative"], "observed": r["obs_creative"]}))
            elif r["destination_check"] == rules.TEXT_DIFFERENT:
                out.append(Finding(ISSUE_DESTINATION, **base,
                                   details={"planned": r["destination"], "observed": r["obs_destination"],
                                            "placement_ok": r["placement_check"] == rules.TEXT_EQUAL}))

    mt = matching.match_all(wb)
    for _, r in mt[mt["status"] != matching.MATCH].iterrows():
        out.append(Finding(ISSUE_TITLE, r["account_id"], r["product_id"], r["offer_id"],
                           f"{r['city']} / {r['location']}", r["uri"], 0.0,
                           {"status": r["status"], "issues": r["issues"], "missing": r["missing"]}))
    return out
