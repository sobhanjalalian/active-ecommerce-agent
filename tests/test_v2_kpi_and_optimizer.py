"""KPI formulas (missing ≠ zero) and the budget optimizer's required edge cases."""

import pytest

from app.analytics.kpi import kpis, safe_div
from app.optimization.budget import LineInput, compare, optimize


def row(**k):
    base = dict(spend=1000.0, impressions=100000, clicks=500, attributed_revenue=4000.0, attributed_orders=40,
                attribution_method="platform_reported", is_estimated=False, origin="IMPORTED")
    return {**base, **k}


# ---------------------------------------------------------------- KPIs
def test_kpi_formulas():
    k = kpis([row(), row()])
    assert k["ctr"] == pytest.approx(1000 / 200000)
    assert k["cpc"] == pytest.approx(2000 / 1000)
    assert k["cpm"] == pytest.approx(2000 / 200000 * 1000)
    assert k["roas"] == pytest.approx(8000 / 2000)
    assert k["cpa"] == pytest.approx(2000 / 80)


def test_zero_or_missing_denominators_are_not_available():
    assert safe_div(5, 0) is None and safe_div(None, 5) is None and safe_div(5, None) is None
    k = kpis([row(impressions=0, clicks=0, spend=0.0)])
    assert k["ctr"] is None and k["cpc"] is None and k["cpm"] is None and k["roas"] is None


def test_a_missing_value_is_not_summed_as_zero():
    k = kpis([row(), row(impressions=None)])
    assert k["impressions"] is None and k["cpm"] is None and k["coverage"]["impressions"] == 1
    assert k["clicks"] == 1000                                         # complete fields still work


def test_spend_without_attributed_revenue_has_no_roas():
    k = kpis([row(attributed_revenue=None, attributed_orders=None, attribution_method="unknown")])
    assert k["roas"] is None and k["spend"] == 1000


# ---------------------------------------------------------------- optimizer (the 10 required cases)
def L(pid, spend=1000.0, rev=4000.0, margin=0.4, **k):
    return LineInput(line_id=pid, platform=pid, historical_spend=spend, attributed_revenue=rev, gross_margin=margin,
                     days_of_data=60, **k)


def test_1_zero_budget():
    r = optimize([L("digikala"), L("okala")], 0.0)
    assert r["status"] == "OPTIMAL" and r["totals"]["allocated"] == 0 and r["totals"]["utilization"] is None


def test_2_limited_budget_is_binding_and_respected():
    lines = [L("digikala", rev=6000), L("okala", rev=3000), L("snappmarket", rev=4000)]
    r = optimize(lines, 900.0)
    assert r["totals"]["allocated"] == pytest.approx(900.0, rel=1e-6)
    assert r["budget_multiplier"] > 0
    a = r["by_platform"]
    assert a["digikala"] > a["snappmarket"] > a["okala"]               # better history gets more
    # optimality: equal marginal contribution across interior lines
    m = [x["marginal_roas"] * 0.4 for x in r["lines"]]
    assert max(m) == pytest.approx(min(m), rel=1e-4)


def test_3_platform_without_data_gets_no_optimised_money():
    lines = [L("digikala"), LineInput(line_id="okala", platform="okala", min_spend=100.0)]
    r = optimize(lines, 5000.0)
    ok = {x["line_id"]: x for x in r["lines"]}["okala"]
    assert ok["status"] == "INSUFFICIENT_DATA" and ok["allocation"] == 100.0 and ok["expected_revenue"] is None


def test_4_campaign_without_inventory_is_not_executable():
    r = optimize([L("digikala", inventory_available=False), L("okala")], 5000.0)
    d = {x["line_id"]: x for x in r["lines"]}["digikala"]
    assert d["status"] == "NOT_EXECUTABLE" and d["allocation"] == 0
    r2 = optimize([L("digikala", inventory_available=False, committed=200.0)], 5000.0)
    assert r2["status"] == "INFEASIBLE" and "inventory" in r2["reasons"][0]


def test_5_spend_without_attributed_revenue_is_insufficient():
    r = optimize([L("digikala", rev=None)], 5000.0)
    assert r["status"] == "INSUFFICIENT_DATA" and r["totals"]["expected_attributed_revenue"] is None
    assert r["lines"][0]["allocation"] == 0


def test_6_incomplete_data_missing_margin():
    r = optimize([L("digikala", margin=None), L("okala")], 5000.0)
    d = {x["line_id"]: x for x in r["lines"]}
    assert d["digikala"]["status"] == "INSUFFICIENT_DATA" and "margin" in d["digikala"]["reasons"][0]
    assert d["okala"]["status"] == "OPTIMISED"


def test_7_min_and_max_constraints():
    r = optimize([L("digikala", rev=50000, max_spend=1200.0), L("okala", rev=100.0, min_spend=300.0)], 10000.0)
    d = {x["line_id"]: x for x in r["lines"]}
    assert d["digikala"]["allocation"] == pytest.approx(1200.0)
    assert d["okala"]["allocation"] == pytest.approx(300.0)
    assert r["totals"]["allocated"] <= 10000.0


def test_8_negative_forecast_input_is_rejected():
    r = optimize([L("digikala", rev=-10.0)], 5000.0)
    assert r["status"] == "INSUFFICIENT_DATA" and "negative" in r["lines"][0]["reasons"][0]


def test_9_scenarios_are_comparable():
    s = compare([L("digikala"), L("okala", rev=3000)], 2000.0)
    assert set(s) == {"conservative", "balanced", "aggressive"}
    alloc = {k: v["totals"]["allocated"] for k, v in s.items()}
    assert alloc["conservative"] <= alloc["balanced"] <= alloc["aggressive"]
    assert all(v["assumptions"] and v["risk_level"] for v in s.values())
    assert s["aggressive"]["risk_level"] == "high"


def test_10_infeasible_problem_reports_why():
    r = optimize([L("digikala", min_spend=800.0), L("okala", committed=500.0)], 1000.0)
    assert r["status"] == "INFEASIBLE" and "exceed the total budget" in r["reasons"][0] and r["lines"] == []


def test_unprofitable_money_is_not_spent_and_origin_propagates():
    r = optimize([L("digikala", rev=1000.0, margin=0.2, origin="SIMULATED")], 100000.0)   # weak return
    assert r["totals"]["allocated"] < 100000.0 and r["totals"]["unallocated"] > 0
    assert r["origin"] == "SIMULATED"
    with pytest.raises(ValueError):
        optimize([L("digikala")], -1.0)
