"""Day-2 gates: leak-free features, sound protocol, reproducible results file."""

import json
from pathlib import Path

import numpy as np
import pytest

from core import experiment, ingest
from core.features import FEATURES, TARGET_HISTORY_DAYS, TEST_WINDOWS, base_panel, build_features
from core.models import METHODS

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "active_sample.xlsx"
RESULTS = ROOT / "results" / "results.json"


@pytest.fixture(scope="module")
def panel():
    return base_panel(ingest.load(DATA))


@pytest.fixture(scope="module")
def result():
    return experiment.run(DATA)


def test_panel_grain(panel):
    assert len(panel) == 1215
    assert panel.groupby("account_id").size().to_dict() == {"ACC-DIGI": 405, "ACC-OKALA": 405, "ACC-SNAPP": 405}
    assert not panel.duplicated(["day", "account_id", "product_id"]).any()
    assert panel["day"].max() <= 135


def test_no_leakage(panel):
    """Changing sales on day >= d0 must not change any feature of a row on day <= d0."""
    d0 = 100
    changed = panel.copy()
    changed.loc[changed["day"] >= d0, "net_units"] *= 3
    a = build_features(panel).set_index(["day", "account_id", "product_id"])
    b = build_features(changed).set_index(["day", "account_id", "product_id"])
    idx = a.index[a.index.get_level_values("day") <= d0]
    assert np.allclose(a.loc[idx, FEATURES], b.loc[idx, FEATURES])


def test_scarce_history_is_really_hidden(panel):
    start = 101
    f = build_features(panel, {"ACC-OKALA": start})
    ok = f[f["account_id"] == "ACC-OKALA"]
    assert ok["day"].min() == start + 1        # first visible day has no lag -> dropped
    other = f[f["account_id"] == "ACC-DIGI"]
    assert other["day"].min() == 2             # sources keep full history


def test_test_windows_inside_cutoff_and_disjoint():
    days = [d for s, e in TEST_WINDOWS for d in range(s, e + 1)]
    assert len(days) == len(set(days)) and max(days) <= 135


def test_grid_complete(result):
    n = 3 * len(TEST_WINDOWS) * len(TARGET_HISTORY_DAYS) * len(METHODS)
    assert len(result["cells"]) == n
    assert all(c["n_test"] == 21 for c in result["cells"])       # 7 days x 3 products
    k7 = [c for c in result["cells"] if c["k"] == 7]
    assert all(c["n_train_target"] == 18 for c in k7)            # 6 usable days x 3 products


def test_results_deterministic(result):
    again = experiment.run(DATA)
    assert json.dumps(again["table"]) == json.dumps(result["table"])


def test_results_file_equals_code(result):
    """Gate: the number the UI reads (results.json) equals the number the code computes."""
    saved = json.loads(RESULTS.read_text())
    assert saved["meta"]["data_sha256_16"] == result["meta"]["data_sha256_16"]
    for a, b in zip(saved["table"], result["table"]):
        assert a["method"] == b["method"] and a["k"] == b["k"]
        assert abs(a["wape"] - b["wape"]) < 1e-12


def test_domains_are_near_identical(result):
    """Documented property of this data: limits how much any transfer method can show."""
    assert min(result["meta"]["domain_correlation"].values()) > 0.98


def test_main_finding_regression(result):
    """Shared representation + domain term beats independent training when the target has 14 days."""
    p = {(x["k"], x["method"]): x for x in result["paired_vs_independent"]}
    assert p[(14, "Pooled + domain")]["verdict"] == "better"
    assert p[("all", "Pooled + domain")]["verdict"] == "no significant difference"
