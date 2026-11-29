"""Baselines and the CAT-style transfer model.

All models predict y = log(net units). Linear (Ridge) on purpose: ~40 rows for a
7-day target history leave no room for anything bigger, and every method gets the
same model family so the comparison isolates *what data / structure* is used.

About CAT
---------
CAT (You et al., UAI 2022, PMLR 180:2299-2309) is a deep-RL method: it learns a
state-action correspondence from each source task to the target task and adaptively
weights several source policies. There is no policy here, so we use a supervised
analogue that keeps its three ingredients:
  1. one model per source domain                 (source "policies")
  2. a learned correspondence source -> target   (affine map in output space,
                                                  fitted on the target's few rows,
                                                  shrunk toward identity)
  3. adaptive weighting of the sources            (softmax of each mapped source's
                                                  error on the target's rows)
It is reported as "CAT-style", not as a reproduction of the paper.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from .features import FEATURES

ALPHA = 1.0


def _ridge(X: pd.DataFrame, y: pd.Series):
    return make_pipeline(StandardScaler(), Ridge(alpha=ALPHA)).fit(X, y)


def predict_naive(train_t: pd.DataFrame, train_s: pd.DataFrame, test: pd.DataFrame) -> np.ndarray:
    """No learning: plan x recent realization x recent product share (all target-only)."""
    return np.log(np.exp(test["log_target"]) * test["r_roll7"] * test["share_roll7"]).to_numpy()


def predict_independent(train_t, train_s, test):
    return _ridge(train_t[FEATURES], train_t["y"]).predict(test[FEATURES])


def predict_pooled(train_t, train_s, test):
    tr = pd.concat([train_t, train_s])
    return _ridge(tr[FEATURES], tr["y"]).predict(test[FEATURES])


def predict_pooled_domain(train_t, train_s, test):
    tr = pd.concat([train_t, train_s])
    accs = sorted(tr["account_id"].unique())

    def X(df):
        d = df[FEATURES].copy()
        for a in accs:
            d["acc_" + a] = (df["account_id"] == a).astype(float)
        return d

    return _ridge(X(tr), tr["y"]).predict(X(test))


TEMPERATURE = None  # softmax temperature; None = median source error on target rows

# Prior strength of the correspondence map toward identity (a=1, b=0), as (slope, intercept).
# v1 was declared before any result. v2 was changed after a TRAINING-data diagnosis
# (source models were ~4% biased on the target's own training rows, v1 corrected only ~2.7%):
# keep the slope near 1, let the level shift be learned. Both versions are reported.
SHRINK_V1 = (10.0, 10.0)
SHRINK_V2 = (10.0, 0.1)


def _fit_correspondence(f: np.ndarray, y: np.ndarray, shrink=SHRINK_V2) -> tuple[float, float]:
    """min ||y - (a f + b)||^2 + s_a (a-1)^2 + s_b b^2, closed form."""
    A = np.column_stack([f, np.ones_like(f)])
    lhs = A.T @ A + np.diag(shrink)
    rhs = A.T @ y + np.array([shrink[0], 0.0])
    a, b = np.linalg.solve(lhs, rhs)
    return float(a), float(b)


def cat_style(train_t, train_s, test, return_details=False, shrink=SHRINK_V2):
    details = {}
    mapped_train, mapped_test, errs = [], [], []
    for src, d in train_s.groupby("account_id"):
        m = _ridge(d[FEATURES], d["y"])
        f_tr, f_te = m.predict(train_t[FEATURES]), m.predict(test[FEATURES])
        a, b = _fit_correspondence(f_tr, train_t["y"].to_numpy(), shrink)
        mt, me = a * f_tr + b, a * f_te + b
        mapped_train.append(mt)
        mapped_test.append(me)
        errs.append(float(np.mean((train_t["y"].to_numpy() - mt) ** 2)))
        details[src] = {"a": a, "b": b, "mse_on_target": errs[-1]}
    errs = np.array(errs)
    tau = TEMPERATURE or max(float(np.median(errs)), 1e-12)
    w = np.exp(-(errs - errs.min()) / tau)
    w /= w.sum()
    for (src, _), wi in zip(train_s.groupby("account_id"), w):
        details[src]["weight"] = float(wi)
    pred = np.sum(np.array(mapped_test) * w[:, None], axis=0)
    return (pred, details) if return_details else pred


METHODS = {
    "Naive (plan x recent level)": predict_naive,
    "Independent": predict_independent,
    "Pooled": predict_pooled,
    "Pooled + domain": predict_pooled_domain,
    "CAT-style v1 (pre-declared)": lambda t, s, x: cat_style(t, s, x, shrink=SHRINK_V1),
    "CAT-style": cat_style,
}
