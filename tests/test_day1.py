"""Day-1 tests: our code vs. the workbook's own reference answers and acceptance tests.

The reference sheet (مرجع محاسبات) is used ONLY here, never by the app or the agent
(acceptance test "تفکیک مرجع از عامل").
"""

import copy
import inspect
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from core import ingest, rules

DATA = Path(__file__).resolve().parents[1] / "data" / "active_sample.xlsx"


@pytest.fixture(scope="module")
def wb():
    return ingest.load(DATA)


@pytest.fixture(scope="module")
def raw():
    return ingest.read_tables(DATA)


def reference(wb, calc: str) -> pd.Series:
    r = wb["reference"]
    return r[r["محاسبه مرجع"] == calc].set_index("شناسه رکورد")["مقدار مرجع"]


def num_or_text_equal(a, b, tol=1e-6) -> bool:
    try:
        return abs(float(a) - float(b)) <= tol
    except (TypeError, ValueError):
        if (a is None or (isinstance(a, float) and np.isnan(a))) and b == rules.UNKNOWN:
            return True
        return a == b


# ---------------------------------------------------------------- config & cutoff

def test_config_comes_from_guide_sheet(wb):
    c = wb.config
    assert (c.cutoff_day, c.cutoff_hour_of_day, c.max_observation_age_h) == (135, 18, 5)
    assert c.cutoff_hours == 3234  # (135-1)*24+18, as stated in the guide
    assert c.base_discount_cap == 0.15


def test_no_future_evidence_is_visible(wb, raw):
    ev_raw = raw[ingest.SHEETS["evidence"]]
    future = (ev_raw["زمان دسترسی (ساعت سناریو)"] > 3234).sum()
    assert future == 9
    assert len(wb["evidence"]) == len(ev_raw) - future
    assert (wb["evidence"]["access_hour"] <= wb.config.cutoff_hours).all()


def test_tables_read_inside_excel_table_bounds(wb):
    assert len(wb["sales"]) == 1215          # footnote row 1222 excluded
    assert len(wb["observations"]) == 539
    assert len(wb["offers"]) == 54


# ---------------------------------------------------------------- vs reference sheet

def test_observation_time_status_matches_reference(wb):
    obs = rules.observation_status(wb["observations"], wb.config).set_index("observation_id")
    ref = reference(wb, "وضعیت زمانی و دریافت")
    ours = obs["time_status"].reindex(ref.index)
    mapped = ref.replace({"تازه؛ نگاشت و سیاست بررسی شود": rules.FRESH})
    assert (ours == mapped).all(), ours[ours != mapped]
    assert ours.value_counts().to_dict() == {rules.STALE: 495, rules.FETCH_ERROR: 23, rules.FRESH: 21}


def test_observation_age_matches_reference(wb):
    obs = rules.observation_status(wb["observations"], wb.config).set_index("observation_id")
    ref = reference(wb, "سن شاهد (ساعت)")
    assert np.allclose(obs["age_h"].reindex(ref.index).astype(float), ref.astype(float))


def test_observed_discount_matches_reference(wb):
    obs = rules.observation_status(wb["observations"], wb.config).set_index("observation_id")
    ref = reference(wb, "تخفیف مشاهده")
    bad = [i for i in ref.index if not num_or_text_equal(obs.at[i, "observed_discount"], ref[i])]
    assert not bad, bad[:5]


def test_stock_coverage_matches_reference(wb):
    st = rules.stock_coverage(wb).set_index("report_id")
    ref = reference(wb, "پوشش موجودی (روز)")
    bad = [i for i in ref.index if not num_or_text_equal(st.at[i, "coverage_days"], ref[i], tol=1e-6)]
    assert not bad, bad[:5]


@pytest.mark.parametrize("col,calc", [
    ("committed_to_report", "حجم تعهد تا گزارش"),
    ("delivery_ratio", "نسبت تحویل تا گزارش"),
    ("creative_check", "مقایسه متنی خلاقه"),
    ("destination_check", "مقایسه متنی مقصد"),
    ("placement_check", "مقایسه متنی جایگاه"),
    ("scope_check", "مقایسه متنی دامنه"),
])
def test_media_checks_match_reference(wb, col, calc):
    m = rules.media_checks(wb).set_index("report_id")
    ref = reference(wb, calc)
    bad = [(i, m.at[i, col], ref[i]) for i in ref.index if not num_or_text_equal(m.at[i, col], ref[i], tol=1e-3)]
    assert not bad, bad[:5]


# ---------------------------------------------------------------- targets & realization

def test_daily_targets_recomputed_equal_sheet(wb):
    t = rules.daily_targets(wb)
    assert np.allclose(t["day_target"], wb["daily_plan"]["sheet_day_target"].astype(float))


def test_monthly_realization_matches_sheet(wb, raw):
    sheet = raw["تحقق ماهانه"].rename(columns={"ماه": "month", "شناسه اکانت": "account_id"})
    ours = rules.realization(wb).merge(sheet, on=["month", "account_id"])
    started = ours["realization_status"] == "محاسبه‌شده"
    s = ours[started]
    assert np.allclose(s["target_to_date"], s["هدف تا مقطع (بسته)"].astype(float))
    assert np.allclose(s["sales_to_date"], s["فروش تا مقطع (بسته)"].astype(float))
    assert np.allclose(s["realization_to_date"], s["تحقق تا مقطع"].astype(float))
    assert np.allclose(s["brand_discount_support_toman"], s["حمایت تخفیف تا مقطع (تومان)"].astype(float))
    # months not started stay "not started", never zero
    assert (ours.loc[~started, "فروش تا مقطع (بسته)"] == "شروع نشده").all()
    assert ours.loc[~started, "sales_to_date"].isna().all()


def test_total_realization(wb):
    t = rules.total_realization(wb)
    assert t["sales"] == 56802
    assert round(t["realization"], 4) == 0.8885


def test_acceptance_current_period_bahman(wb):
    """آزمون «تحقق مقطع جاری»: target to date follows the weighted curve; month gap and plan gap are separate."""
    r = rules.realization(wb).set_index(["account_id", "month"])
    b = r.loc[("ACC-DIGI", "بهمن")]
    assert b["days_elapsed"] == 15
    assert b["target_to_date"] < b["month_target"]
    assert b["gap_to_plan"] != b["remaining_to_target"]


def test_acceptance_future_month_insufficient_data():
    """آزمون «ماه آینده و داده ناکافی»: cutoff day 155 -> no fake zeros, explicit 'insufficient data'."""
    wb155 = ingest.load(DATA, config_override={"cutoff_day": 155})
    r = rules.realization(wb155).set_index(["account_id", "month"])
    for acc in ["ACC-DIGI", "ACC-OKALA", "ACC-SNAPP"]:
        assert r.loc[(acc, "بهمن"), "realization_status"] == rules.INSUFFICIENT_DATA
        assert r.loc[(acc, "اسفند"), "realization_status"] == rules.INSUFFICIENT_DATA
        assert pd.isna(r.loc[(acc, "اسفند"), "realization_to_date"])


def test_acceptance_target_change_updates_plan_not_past_sales():
    """آزمون «تغییر هدف»: change Bahman target of one account."""
    base = ingest.load(DATA)
    changed = copy.deepcopy(base)
    mp = changed.tables["monthly_plan"]
    mask = (mp["month"] == "بهمن") & (mp["account_id"] == "ACC-OKALA")
    mp.loc[mask, "target_units"] = mp.loc[mask, "target_units"] * 1.2
    a = rules.realization(base).set_index(["account_id", "month"]).loc[("ACC-OKALA", "بهمن")]
    b = rules.realization(changed).set_index(["account_id", "month"]).loc[("ACC-OKALA", "بهمن")]
    assert b["sales_to_date"] == a["sales_to_date"]
    for col in ["target_to_date", "remaining_to_target", "required_daily_rate"]:
        assert b[col] > a[col]


# ---------------------------------------------------------------- discount policy

def test_acceptance_exception_does_not_spill_to_next_day(wb):
    """آزمون «استثنای منقضی»: POL-22 allows 25% on day 134 for OFFER-019 only."""
    c = rules.discount_checks(wb).set_index("observation_id")
    assert c.at["OBS-EXC-134", "policy_id"] == "POL-22" and not c.at["OBS-EXC-134", "breach"]
    assert c.at["OBS-EXC-135", "policy_id"] == "POL-8" and c.at["OBS-EXC-135", "breach"]


def test_breaches_counted_by_offer_not_by_observation(wb):
    s = rules.breach_summary(wb)
    assert s["breach_observations"] == 9
    assert s["offers_with_any_breach"] == 8       # OFFER-019 observed twice
    assert s["offers_breaching_now_fresh"] == 3   # with the 5-hour freshness rule


def test_fetch_error_is_never_decision_ready(wb):
    c = rules.discount_checks(wb)
    assert not c.loc[c["time_status"] == rules.FETCH_ERROR, "decision_ready"].any()
    assert c.loc[c["availability"] == rules.FETCH_ERROR, "time_status"].eq(rules.FETCH_ERROR).all()


def test_acceptance_two_stock_levels(wb):
    """آزمون «موجودی در دو سطح»: local fresh out-of-stock while account stock > 0 is detected."""
    conf = rules.stock_level_conflicts(wb)
    assert "OBS-058" in set(conf["observation_id"])


def test_media_fetch_error_is_not_a_violation(wb):
    """آزمون «خطای شاهد تبلیغ»: fetch error -> insufficient evidence, not a definite breach."""
    m = rules.media_checks(wb)
    fe = m[m["independent_check"] == rules.FETCH_ERROR]
    assert len(fe) > 0
    assert fe["evidence_status"].str.startswith("شاهد ناکافی").all()


# ---------------------------------------------------------------- import / re-import

def _imports(wb, kind):
    t = wb["test_imports"]
    return t[t["نوع داده"] == kind].sort_values(["زمان دریافت (ساعت سناریو)", "شناسه انتقال"])


def test_acceptance_record_revisions_packages_A_to_D(wb):
    """آزمون «اصلاح رکورد»: duplicates don't change totals, revision replaces, conflict is held."""
    store = ingest.SalesStore(wb["sales"])
    before_total = store.frame()["net_units"].sum()
    results = {}
    for _, r in _imports(wb, "فروش").iterrows():
        row = ingest.parse_sales_payload(r["محتوای خام JSON"])
        if row["record_id"] != "SALE-00001":
            continue
        results[r["شناسه انتقال"]] = store.upsert(row, int(r["ترتیب اصلاح"]), r["شناسه انتقال"]).status
    assert results == {
        "IMPORT-01": "duplicate_ignored", "IMPORT-02": "duplicate_ignored",
        "IMPORT-03": "replaced", "IMPORT-04": "duplicate_ignored",
        "IMPORT-05": "stale_ignored", "IMPORT-06": "conflict_held",
    }
    rec = store.rows["SALE-00001"]
    assert rec["ordered"] == 49 and rec["revision"] == 2
    assert store.frame()["net_units"].sum() == before_total + 3
    assert len(store.held) == 1


def test_acceptance_reimport_is_idempotent(wb):
    """آزمون «ورود دوباره»: importing the same packages twice gives identical totals."""
    store = ingest.SalesStore(wb["sales"])
    rows = [(ingest.parse_sales_payload(r["محتوای خام JSON"]), int(r["ترتیب اصلاح"]), r["شناسه انتقال"])
            for _, r in _imports(wb, "فروش").iterrows()]
    for row, rev, tid in rows:
        store.upsert(row, rev, tid)
    first = store.frame()[["net_units", "consumer_sales_toman"]].sum()
    for row, rev, tid in rows:
        store.upsert(row, rev, tid)
    second = store.frame()[["net_units", "consumer_sales_toman"]].sum()
    assert (first == second).all()
    assert len(store.frame()) == 1215


def test_invalid_and_missing_rows_rejected(wb):
    store = ingest.SalesStore(wb["sales"])
    res = {}
    for _, r in _imports(wb, "فروش").iterrows():
        row = ingest.parse_sales_payload(r["محتوای خام JSON"])
        res[row["record_id"]] = store.upsert(row, int(r["ترتیب اصلاح"]), r["شناسه انتقال"])
    assert res["TEST-MISSING-ACCOUNT"].status == "rejected" and "مفقود" in res["TEST-MISSING-ACCOUNT"].reason
    assert res["TEST-RETURN-INVALID"].status == "rejected"


def test_zero_or_missing_target_gives_unknown(wb):
    t = _imports(wb, "هدف ماهانه")
    targets = [json.loads(x)["target_units"] for x in t["محتوای خام JSON"]]
    ratio, status = rules.safe_ratio(pd.Series([100.0, 100.0]), pd.Series(targets, dtype=float))
    assert ratio.isna().all() and (status == rules.UNKNOWN).all()


def test_zero_reference_price_gives_unknown_discount(wb):
    """آزمون «کنترل مخرج»: reference price 0 must not produce a fake percentage."""
    obs = wb["observations"].copy()
    payload = json.loads(_imports(wb, "مشاهده").iloc[0]["محتوای خام JSON"])
    obs.loc[obs["observation_id"] == payload["observation_id"], "reference_price"] = payload["reference_price_toman"]
    out = rules.observation_status(obs, wb.config).set_index("observation_id")
    assert pd.isna(out.at["OBS-001", "observed_discount"])
    assert out.at["OBS-001", "discount_status"] == rules.UNKNOWN


# ---------------------------------------------------------------- separation

def test_rules_do_not_read_the_reference_sheet():
    """آزمون «تفکیک مرجع از عامل»: deterministic results are computed, not copied."""
    src = inspect.getsource(rules)
    assert "reference\"]" not in src and "مرجع محاسبات" not in src
