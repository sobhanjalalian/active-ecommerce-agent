"""Deterministic rules engine (no LLM here).

Formulas from the bootcamp brief:
  realization       = net units sold / unit target
  budget usage      = actual cost / approved budget
  page discount     = (reference price - sale price) / reference price
A zero or missing denominator gives status "نامشخص" (unknown), never 0 % or 100 %.
Orderable, out of stock, fetch error and stale data are separate states.
"""

from __future__ import annotations

import re

import numpy as np
import pandas as pd

from .ingest import Config, Workbook

UNKNOWN = "نامشخص"
FRESH = "تازه"
STALE = "داده کهنه"
FETCH_ERROR = "خطای دریافت"
OUT_OF_STOCK = "ناموجود"
ORDERABLE = "قابل سفارش"
INSUFFICIENT_DATA = "داده ناکافی"

ALL_OFFERS = "همه عرضه‌های کیس"
ALL_LOCATIONS = "همه موقعیت‌های کیس"

TEXT_EQUAL = "برابر متنی؛ پذیرش نهایی نیست"
TEXT_DIFFERENT = "متن متفاوت؛ بررسی معنایی لازم است"
NO_EVIDENCE = "شاهد کافی نیست"


def safe_ratio(num: pd.Series, den: pd.Series) -> tuple[pd.Series, pd.Series]:
    """Ratio with an explicit status column. Zero/missing denominator -> NaN + 'نامشخص'."""
    num = pd.to_numeric(num, errors="coerce")
    den = pd.to_numeric(den, errors="coerce")
    ok = den.notna() & (den != 0) & num.notna()
    ratio = (num / den).where(ok)
    status = pd.Series(np.where(ok, "محاسبه‌شده", UNKNOWN), index=num.index)
    return ratio, status


# ---------------------------------------------------------------------------
# 1. Targets and realization
# ---------------------------------------------------------------------------

def daily_targets(wb: Workbook) -> pd.DataFrame:
    """Day target = monthly target x day weight / sum of the month's weights (recomputed, not read)."""
    plan = wb["daily_plan"][["day", "month", "account_id", "day_weight"]].copy()
    plan["weight_sum"] = plan.groupby(["month", "account_id"])["day_weight"].transform("sum")
    monthly = wb["monthly_plan"][["month", "month_order", "account_id", "target_units"]]
    out = plan.merge(monthly, on=["month", "account_id"], how="left", validate="many_to_one")
    out["day_target"] = out["target_units"] * out["day_weight"] / out["weight_sum"]
    return out


def realization(wb: Workbook) -> pd.DataFrame:
    """Per account x month: target to date, sales to date, realization, gap and status."""
    cfg = wb.config
    tg = daily_targets(wb)
    sales = wb["sales"].groupby(["account_id", "day"], as_index=False)["net_units"].sum()
    support = wb["sales"].groupby(["account_id", "month"], as_index=False)["brand_discount_support_toman"].sum()

    tg = tg.merge(sales, on=["account_id", "day"], how="left")
    tg["elapsed"] = tg["day"] <= cfg.cutoff_day
    tg["has_data"] = tg["day"] <= cfg.last_sales_day

    def agg(g: pd.DataFrame) -> pd.Series:
        elapsed = g[g["elapsed"]]
        covered = g[g["has_data"]]
        return pd.Series({
            "month_order": g["month_order"].iloc[0],
            "month_target": g["target_units"].iloc[0],
            "days_in_month": len(g),
            "days_elapsed": int(g["elapsed"].sum()),
            "days_with_data": int(g["has_data"].sum()),
            "target_to_date": elapsed["day_target"].sum() if len(elapsed) else np.nan,
            "sales_to_date": covered["net_units"].sum() if len(covered) else np.nan,
        })

    out = tg.groupby(["account_id", "month"]).apply(agg, include_groups=False).reset_index()
    out = out.merge(support, on=["account_id", "month"], how="left")
    out = out.sort_values(["month_order", "account_id"]).reset_index(drop=True)

    out["realization_to_date"], out["realization_status"] = safe_ratio(out["sales_to_date"], out["target_to_date"])
    out["month_realization"], _ = safe_ratio(out["sales_to_date"], out["month_target"])
    out["gap_to_plan"] = out["sales_to_date"] - out["target_to_date"]      # schedule gap (to date)
    out["remaining_to_target"] = out["month_target"] - out["sales_to_date"]  # month shortfall
    days_left = out["days_in_month"] - out["days_elapsed"]
    out["required_daily_rate"] = (out["remaining_to_target"] / days_left).where(days_left > 0)

    # Months not started / after the last day of data are not "zero sales"
    not_started = out["days_elapsed"] == 0
    missing = out["days_elapsed"] > out["days_with_data"]
    out.loc[not_started, ["sales_to_date", "realization_to_date", "month_realization"]] = np.nan
    out.loc[not_started, "realization_status"] = "شروع نشده"
    out.loc[missing & ~not_started, ["realization_to_date", "month_realization", "gap_to_plan"]] = np.nan
    out.loc[missing & ~not_started, "realization_status"] = INSUFFICIENT_DATA
    return out


def total_realization(wb: Workbook) -> dict[str, float]:
    r = realization(wb)
    r = r[r["realization_status"] == "محاسبه‌شده"]
    return {"sales": float(r["sales_to_date"].sum()), "target": float(r["target_to_date"].sum()),
            "realization": float(r["sales_to_date"].sum() / r["target_to_date"].sum())}


# ---------------------------------------------------------------------------
# 2. Budget usage
# ---------------------------------------------------------------------------

def discount_budget_usage(wb: Workbook) -> pd.DataFrame:
    r = realization(wb)[["account_id", "month", "month_order", "brand_discount_support_toman", "realization_status"]]
    plan = wb["monthly_plan"][["account_id", "month", "discount_budget_toman"]]
    out = r.merge(plan, on=["account_id", "month"])
    out["usage"], out["usage_status"] = safe_ratio(out["brand_discount_support_toman"], out["discount_budget_toman"])
    return out


STANDARD_REPORT = re.compile(r"^EXEC-\d+$")


def media_budget_usage(wb: Workbook) -> pd.DataFrame:
    """Reported media cost vs monthly media budget. Uses one standard report per commitment."""
    ex = wb["media_exec"]
    std = ex[ex["report_id"].astype(str).str.match(STANDARD_REPORT)]
    std = std.sort_values("report_hour").drop_duplicates("commitment_id", keep="last")
    mp = wb["media_plan"][["commitment_id", "month", "account_id", "channel"]]
    cost = std.merge(mp, on=["commitment_id", "account_id"]).groupby(["account_id", "month"], as_index=False)[
        "reported_cost_toman"].sum()
    plan = wb["monthly_plan"][["account_id", "month", "month_order", "media_budget_toman"]]
    out = plan.merge(cost, on=["account_id", "month"], how="left")
    out["usage"], out["usage_status"] = safe_ratio(out["reported_cost_toman"], out["media_budget_toman"])
    return out.sort_values(["month_order", "account_id"]).reset_index(drop=True)


# ---------------------------------------------------------------------------
# 3. Offer observations: freshness, discount, policy, breach
# ---------------------------------------------------------------------------

def observation_status(obs: pd.DataFrame, cfg: Config) -> pd.DataFrame:
    """Age and time/fetch status. Fetch error takes precedence over freshness."""
    out = obs.copy()
    out["age_h"] = cfg.cutoff_hours - out["observed_hour"]
    out["time_status"] = np.select(
        [out["availability"] == FETCH_ERROR, out["age_h"] > cfg.max_observation_age_h],
        [FETCH_ERROR, STALE], default=FRESH)
    rp, sp = out["reference_price"], out["sale_price"]
    valid = rp.notna() & sp.notna() & (rp > 0) & (sp >= 0) & (sp <= rp)
    out["observed_discount"] = ((rp - sp) / rp).where(valid)
    out["discount_status"] = np.where(valid, "محاسبه‌شده", UNKNOWN)
    return out


def _scope_match(scope: object, value: object, wildcard: str) -> bool:
    if scope is None or (isinstance(scope, float) and np.isnan(scope)):
        return False
    s = str(scope).strip()
    return s in (wildcard, "*") or s == str(value).strip()


def resolve_policy(policies: pd.DataFrame, account_id: str, product_id: str, offer_id: str,
                   location: str, day: int) -> tuple[str | None, float]:
    """Highest-priority approved policy valid for this account/product/offer/location/day."""
    p = policies[
        (policies["account_id"] == account_id)
        & (policies["start_day"] <= day) & (policies["end_day"] >= day)
        & policies["approval_status"].astype(str).str.startswith("مصوب")
    ]
    p = p[p.apply(lambda r: _scope_match(r["product_scope"], product_id, "*")
                  and _scope_match(r["offer_scope"], offer_id, ALL_OFFERS)
                  and _scope_match(r["location_scope"], location, ALL_LOCATIONS), axis=1)]
    if p.empty:
        return None, np.nan
    best = p.sort_values("priority", ascending=False).iloc[0]
    return best["policy_id"], float(best["max_discount"])


def discount_checks(wb: Workbook) -> pd.DataFrame:
    """One row per observation: discount, applicable policy, breach, and whether it is decision-ready."""
    obs = observation_status(wb["observations"], wb.config)
    pol = wb["policies"]
    loc = obs["city"].astype(str) + " / " + obs["location"].astype(str)
    res = [resolve_policy(pol, a, p, o, l, int(d)) for a, p, o, l, d in
           zip(obs["account_id"], obs["product_id"], obs["offer_id"], loc, obs["day"])]
    obs["policy_id"] = [r[0] for r in res]
    obs["discount_cap"] = [r[1] for r in res]
    obs["breach"] = (obs["observed_discount"] > obs["discount_cap"] + 1e-9).fillna(False)
    # A breach can only drive a decision if the evidence is fresh and readable
    obs["decision_ready"] = obs["time_status"] == FRESH
    return obs


def offer_current_state(wb: Workbook) -> pd.DataFrame:
    """Latest observation per offer at the cutoff. Counts offers, not observations."""
    chk = discount_checks(wb)
    latest = chk.sort_values(["observed_hour", "observation_id"]).groupby("offer_id").tail(1)
    return latest.reset_index(drop=True)


def breach_summary(wb: Workbook) -> dict[str, int]:
    chk = discount_checks(wb)
    cur = offer_current_state(wb)
    return {
        "breach_observations": int(chk["breach"].sum()),
        "offers_with_any_breach": int(chk.loc[chk["breach"], "offer_id"].nunique()),
        "offers_breaching_now_fresh": int((cur["breach"] & cur["decision_ready"]).sum()),
        "offers_breaching_now_any_age": int(cur["breach"].sum()),
    }


# ---------------------------------------------------------------------------
# 4. Stock
# ---------------------------------------------------------------------------

def stock_coverage(wb: Workbook) -> pd.DataFrame:
    st = wb["stock"].copy()
    st["coverage_days"], st["coverage_status"] = safe_ratio(st["available_units"], st["net_units_7d"] / 7)
    return st


def stock_level_conflicts(wb: Workbook) -> pd.DataFrame:
    """Fresh local out-of-stock observation while the account-level report still shows stock > 0.

    These are two different data levels (one location vs. whole account), not a contradiction
    to "fix": the right follow-up is to check the local offer, not to declare a stock-out.
    """
    obs = observation_status(wb["observations"], wb.config)
    oos = obs[(obs["availability"] == OUT_OF_STOCK) & (obs["time_status"] == FRESH)]
    st = wb["stock"].sort_values("report_hour").groupby(["account_id", "product_id"]).tail(1)
    out = oos.merge(st[["account_id", "product_id", "available_units", "report_id"]],
                    on=["account_id", "product_id"], how="left")
    return out[out["available_units"] > 0].reset_index(drop=True)


# ---------------------------------------------------------------------------
# 5. Media execution
# ---------------------------------------------------------------------------

def _text_compare(observed: object, planned: object) -> str:
    if observed is None or (isinstance(observed, float) and np.isnan(observed)) or str(observed).strip() == "":
        return NO_EVIDENCE
    return TEXT_EQUAL if str(observed).strip() == str(planned).strip() else TEXT_DIFFERENT


def media_checks(wb: Workbook) -> pd.DataFrame:
    """Delivery vs commitment-to-date, plus three-valued text comparisons (equal is NOT acceptance)."""
    ex = wb["media_exec"].merge(
        wb["media_plan"][["commitment_id", "month", "channel", "start_day", "end_day", "placement", "creative",
                          "destination", "scope", "committed_volume", "budget_toman", "min_delivery_ratio"]],
        on="commitment_id", how="left")
    duration = ex["end_day"] - ex["start_day"] + 1
    elapsed = (np.minimum(ex["report_day"], ex["end_day"]) - ex["start_day"] + 1).clip(lower=0)
    ex["committed_to_report"] = ex["committed_volume"] * (elapsed / duration).clip(upper=1)
    ex["delivery_ratio"], _ = safe_ratio(ex["delivered_units"], ex["committed_to_report"])
    for obs_col, plan_col, name in [("obs_creative", "creative", "creative_check"),
                                    ("obs_destination", "destination", "destination_check"),
                                    ("obs_placement", "placement", "placement_check"),
                                    ("obs_scope", "scope", "scope_check")]:
        ex[name] = [_text_compare(o, p) for o, p in zip(ex[obs_col], ex[plan_col])]
    checks = ex[["creative_check", "destination_check", "placement_check", "scope_check"]]
    ex["quantity_ok"] = ex["delivery_ratio"] >= ex["min_delivery_ratio"]
    ex["evidence_status"] = np.select(
        [ex["independent_check"] == FETCH_ERROR, (checks == NO_EVIDENCE).any(axis=1),
         (checks == TEXT_DIFFERENT).any(axis=1)],
        ["شاهد ناکافی (خطای دریافت)", "شاهد ناکافی", "مغایرت؛ بررسی انسانی"],
        default="بدون مغایرت متنی")
    return ex
