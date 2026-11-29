"""Model features at the (day, account, product) grain.

Forecast task: one day ahead. At the end of day d-1 predict net units of (account, product) on day d.
Allowed inputs for day d:
  - the plan for day d (day target, campaign flag): published in advance
  - observed sales up to and including day d-1 of the SAME account
Nothing from day d or later is used (checked by tests/test_day2.py::test_no_leakage).

A "data-scarce" target account is simulated as an account whose history starts `k` days
before the test window: its lag features are computed only from that window.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from . import rules
from .ingest import Workbook

FEATURES = ["log_target", "campaign", "p_CLEAR", "p_PEARL", "p_CREAM", "r_lag1", "r_roll7", "share_roll7"]
PRODUCT_COLS = {"PRD-CLEAR-450G": "p_CLEAR", "PRD-PEARL-450G": "p_PEARL", "PRD-CREAM-2000G": "p_CREAM"}


def base_panel(wb: Workbook) -> pd.DataFrame:
    """Sales joined with the recomputed daily plan. One row per (day, account, product)."""
    s = wb["sales"][["day", "account_id", "product_id", "net_units"]]
    t = rules.daily_targets(wb)[["day", "account_id", "day_target", "day_weight"]]
    p = s.merge(t, on=["day", "account_id"], how="left", validate="many_to_one")
    if p["day_target"].isna().any():
        raise ValueError("sales rows without a daily plan")
    return p.sort_values(["account_id", "day", "product_id"]).reset_index(drop=True)


def build_features(panel: pd.DataFrame, history_start: dict[str, int] | None = None) -> pd.DataFrame:
    """Add features. `history_start[account]` hides that account's data before the given day."""
    p = panel.copy()
    if history_start:
        keep = pd.Series(True, index=p.index)
        for acc, start in history_start.items():
            keep &= ~((p["account_id"] == acc) & (p["day"] < start))
        p = p[keep]

    daily = p.groupby(["account_id", "day"], as_index=False).agg(units=("net_units", "sum"),
                                                                 target=("day_target", "first"))
    daily["r"] = daily["units"] / daily["target"]
    g = daily.groupby("account_id")["r"]
    daily["r_lag1"] = g.shift(1)
    daily["r_roll7"] = g.transform(lambda x: x.shift(1).rolling(7, min_periods=1).mean())

    p = p.merge(daily[["account_id", "day", "units", "r_lag1", "r_roll7"]], on=["account_id", "day"])
    p["share"] = p["net_units"] / p["units"]
    p = p.sort_values(["account_id", "product_id", "day"])
    p["share_roll7"] = p.groupby(["account_id", "product_id"])["share"].transform(
        lambda x: x.shift(1).rolling(7, min_periods=1).mean())

    p["log_target"] = np.log(p["day_target"])
    p["campaign"] = (p["day_weight"] > 1).astype(float)
    for prod, col in PRODUCT_COLS.items():
        p[col] = (p["product_id"] == prod).astype(float)
    p["y"] = np.log(p["net_units"].clip(lower=1))
    p = p.drop(columns=["units", "share"])
    # first day of each history has no lag -> not usable for training or testing
    return p.dropna(subset=["r_lag1", "r_roll7", "share_roll7"]).sort_values(
        ["account_id", "day", "product_id"]).reset_index(drop=True)


# ---------------------------------------------------------------- evaluation protocol

TEST_WINDOWS = [(115, 121), (122, 128), (129, 135)]   # rolling origin, 3 x 7 days, all <= cutoff day
TARGET_HISTORY_DAYS = [7, 14, 30, None]                # None = all history available


def experiment_grid(accounts: list[str]):
    for target in accounts:
        for start, end in TEST_WINDOWS:
            for k in TARGET_HISTORY_DAYS:
                yield target, (start, end), k
