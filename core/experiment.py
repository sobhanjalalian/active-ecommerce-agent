"""Run the leave-one-account-out x rolling-origin x target-history grid and build the results table.

Usage:  python -m core.experiment  [path.xlsx]   -> writes results/results.json
The numbers shown in the UI must be read from this file, never recomputed or typed.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from . import ingest
from .features import TEST_WINDOWS, base_panel, build_features, experiment_grid
from .models import METHODS

SEED = 0
N_BOOT = 2000


def run_cell(panel, target, window, k):
    start, end = window
    hist = None if k is None else {target: start - k}
    feats = build_features(panel, hist)
    is_t = feats["account_id"] == target
    train_t = feats[is_t & (feats["day"] < start)]
    if k is not None:
        train_t = train_t[train_t["day"] >= start - k]
    train_s = feats[~is_t & (feats["day"] < start)]
    test = feats[is_t & feats["day"].between(start, end)]
    y = np.exp(test["y"].to_numpy())
    rows = []
    for name, fn in METHODS.items():
        pred = np.exp(fn(train_t, train_s, test))
        rows.append({"target": target, "window": f"{start}-{end}", "k": "all" if k is None else k,
                     "method": name, "mae": float(np.mean(np.abs(pred - y))),
                     "wape": float(np.sum(np.abs(pred - y)) / np.sum(y)),
                     "n_train_target": int(len(train_t)), "n_test": int(len(test))})
    return rows


def bootstrap_ci(x: np.ndarray, rng, n=N_BOOT) -> tuple[float, float]:
    idx = rng.integers(0, len(x), size=(n, len(x)))
    m = x[idx].mean(axis=1)
    return float(np.percentile(m, 2.5)), float(np.percentile(m, 97.5))


def summarize(cells: pd.DataFrame) -> dict:
    rng = np.random.default_rng(SEED)
    table, paired = [], []
    for k, gk in cells.groupby("k", sort=False):
        for method, g in gk.groupby("method", sort=False):
            lo, hi = bootstrap_ci(g["wape"].to_numpy(), rng)
            table.append({"k": k, "method": method, "wape": float(g["wape"].mean()),
                          "wape_ci": [lo, hi], "mae": float(g["mae"].mean()), "n_cells": int(len(g))})
        piv = gk.pivot_table(index=["target", "window"], columns="method", values="wape")
        # The claim: does a transfer method beat independent per-domain training?
        for method in [m for m in piv.columns if m != "Independent"]:
            d = (piv[method] - piv["Independent"]).to_numpy()
            lo, hi = bootstrap_ci(d, rng)
            verdict = "better" if hi < 0 else ("worse" if lo > 0 else "no significant difference")
            paired.append({"k": k, "method": method, "mean_diff_wape": float(d.mean()), "ci": [lo, hi],
                           "wins": int((d < 0).sum()), "n": int(len(d)), "verdict": verdict})
    return {"table": table, "paired_vs_independent": paired}


def run(path) -> dict:
    wb = ingest.load(path)
    panel = base_panel(wb)
    accounts = sorted(panel["account_id"].unique())
    cells = pd.DataFrame([r for t, w, k in experiment_grid(accounts) for r in run_cell(panel, t, w, k)])
    data_hash = hashlib.sha256(Path(path).read_bytes()).hexdigest()[:16]
    corr = panel.pivot_table(index=["day", "product_id"], columns="account_id", values="net_units").corr()
    return {
        "meta": {"data_sha256_16": data_hash, "cutoff_day": wb.config.cutoff_day, "seed": SEED,
                 "test_windows": TEST_WINDOWS, "metric": "WAPE = sum|pred-y| / sum y (lower is better)",
                 "domain_correlation": {f"{a}~{b}": round(float(corr.loc[a, b]), 4)
                                        for i, a in enumerate(accounts) for b in accounts[i + 1:]},
                 "cat_note": "CAT-style = supervised analogue of You et al. 2022 (per-source models, "
                             "learned correspondence, adaptive source weights); not a reproduction of the RL method."},
        **summarize(cells),
        "cells": cells.to_dict(orient="records"),
    }


if __name__ == "__main__":
    path = sys.argv[1] if len(sys.argv) > 1 else "data/active_sample.xlsx"
    res = run(path)
    out = Path("results/results.json")
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(res, ensure_ascii=False, indent=1))
    for r in res["table"]:
        print(f"k={str(r['k']):>3}  {r['method']:28} WAPE {r['wape']:.4f}  CI [{r['wape_ci'][0]:.4f}, {r['wape_ci'][1]:.4f}]")
    print()
    for p in res["paired_vs_independent"]:
        print(f"k={str(p['k']):>3}  {p['method']:28} - Independent {p['mean_diff_wape']:+.4f}  "
              f"CI [{p['ci'][0]:+.4f}, {p['ci'][1]:+.4f}]  wins {p['wins']}/{p['n']}  {p['verdict']}")
