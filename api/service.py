"""API logic as plain functions (testable without a web server).

Every number returned here comes from results/results.json (written by core.experiment)
or from the deterministic rules engine. Nothing is typed in by hand.
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
from pathlib import Path

import numpy as np

from core import experiment, ingest, rules
from core.features import base_panel

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "active_sample.xlsx"
RESULTS = ROOT / "results" / "results.json"

METHOD_ORDER = ["Naive (plan x recent level)", "Independent", "Pooled", "Pooled + domain",
                "CAT-style v1 (pre-declared)", "CAT-style"]
K_ORDER = [7, 14, 30, "all"]


def _data_hash() -> str:
    return hashlib.sha256(DATA.read_bytes()).hexdigest()[:16]


def load_results() -> dict:
    if not RESULTS.exists():
        raise FileNotFoundError("results/results.json وجود ندارد؛ ابتدا python -m core.experiment را اجرا کنید")
    return json.loads(RESULTS.read_text(encoding="utf-8"))


def results_status() -> dict:
    res = load_results()
    current = _data_hash()
    return {"results_data_hash": res["meta"]["data_sha256_16"], "current_data_hash": current,
            "fresh": res["meta"]["data_sha256_16"] == current}


def results_summary() -> dict:
    res = load_results()
    return {"meta": res["meta"], "status": results_status(), "methods": METHOD_ORDER, "k_values": K_ORDER,
            "table": res["table"], "paired_vs_independent": res["paired_vs_independent"]}


def cells(target: str | None = None, window: str | None = None, k: str | None = None) -> list[dict]:
    out = load_results()["cells"]
    if target:
        out = [c for c in out if c["target"] == target]
    if window:
        out = [c for c in out if c["window"] == window]
    if k:
        out = [c for c in out if str(c["k"]) == str(k)]
    return out


_wb_cache: dict = {}
_wb_lock = threading.Lock()


def _workbook():
    """The workbook, reloaded whenever the data file's content changes (the ops pipeline may reload it too)."""
    h = _data_hash()
    with _wb_lock:
        if _wb_cache.get("hash") != h:
            _wb_cache.update(hash=h, wb=ingest.load(DATA))
        return _wb_cache["wb"]


def domains() -> dict:
    """Per-account description of the three domains, from the deterministic layer."""
    wb = _workbook()
    panel = base_panel(wb)
    accounts = sorted(panel["account_id"].unique())
    corr = panel.pivot_table(index=["day", "product_id"], columns="account_id", values="net_units").corr()
    real = rules.realization(wb)
    months = list(dict.fromkeys(real.sort_values("month_order")["month"]))
    monthly = []
    for m in months:
        row = {"month": m}
        for a in accounts:
            x = real[(real["month"] == m) & (real["account_id"] == a)].iloc[0]
            row[a] = None if np.isnan(x["realization_to_date"]) else float(x["realization_to_date"])
            row[a + "_status"] = x["realization_status"]
        monthly.append(row)
    total = rules.total_realization(wb)
    return {
        "accounts": [{"account_id": a,
                      "rows": int((panel["account_id"] == a).sum()),
                      "mean_daily_units": float(panel[panel["account_id"] == a].groupby("day")["net_units"].sum().mean()),
                      "net_units": int(panel.loc[panel["account_id"] == a, "net_units"].sum())}
                     for a in accounts],
        "correlation": [[float(corr.loc[a, b]) for b in accounts] for a in accounts],
        "monthly_realization": monthly,
        "total_realization": total,
        "cutoff": {"day": wb.config.cutoff_day, "hour": wb.config.cutoff_hour_of_day,
                   "scenario_hour": wb.config.cutoff_hours},
    }


_rerun_lock = threading.Lock()


def rerun() -> dict:
    """Recompute the experiment from the data file and overwrite results.json (one rerun at a time)."""
    with _rerun_lock:
        res = experiment.run(DATA)
        RESULTS.parent.mkdir(exist_ok=True)
        tmp = RESULTS.with_name(RESULTS.name + ".tmp")
        tmp.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, RESULTS)        # readers never see a half-written results.json
        return results_status()
