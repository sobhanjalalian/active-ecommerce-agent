"""Day-3 gates: API returns the same table as the code; the notebook reproduces it."""

import contextlib
import io
import json
import os
from pathlib import Path

import pytest

from api import service
from core import experiment

ROOT = Path(__file__).resolve().parents[1]


def test_service_table_equals_experiment():
    api_table = service.results_summary()["table"]
    code_table = experiment.run(service.DATA)["table"]
    # same rows; WAPE equal up to floating-point noise (Windows and Linux differ in the last digit)
    assert [(r["method"], r["k"]) for r in api_table] == [(r["method"], r["k"]) for r in code_table]
    assert [r["wape"] for r in api_table] == pytest.approx([r["wape"] for r in code_table], rel=1e-9)


def test_results_are_fresh():
    assert service.results_status()["fresh"]


def test_cells_filter():
    rows = service.cells(target="ACC-OKALA", window="129-135", k="14")
    assert len(rows) == len(service.METHOD_ORDER)
    assert {r["method"] for r in rows} == set(service.METHOD_ORDER)


def test_domains_match_day1_numbers():
    d = service.domains()
    assert d["total_realization"]["sales"] == 56802
    assert abs(d["total_realization"]["realization"] * 100 - 88.8) < 0.1
    assert [a["rows"] for a in d["accounts"]] == [405, 405, 405]
    assert d["cutoff"]["scenario_hour"] == 3234


def test_notebook_reproduces_results_json():
    """Executes the notebook's code cells (no Jupyter needed); its last cell is the gate."""
    nb = json.loads((ROOT / "notebooks" / "results.ipynb").read_text(encoding="utf-8"))
    ns, buf, cwd = {}, io.StringIO(), os.getcwd()
    os.chdir(ROOT / "notebooks")
    try:
        with contextlib.redirect_stdout(buf):
            for c in nb["cells"]:
                if c["cell_type"] == "code":
                    exec("".join(c["source"]), ns)
    finally:
        os.chdir(cwd)
    assert "GATE OK" in buf.getvalue()


def test_fastapi_routes():
    """Runs only where fastapi + httpx are installed (the real environment)."""
    pytest.importorskip("fastapi")
    pytest.importorskip("httpx")
    from fastapi.testclient import TestClient

    from api import auth
    from api.main import app
    c = TestClient(app)
    assert c.get("/api/health").json() == {"ok": True}
    assert c.get("/api/results").status_code == 401  # gated without a session
    assert c.post("/api/auth/login", json={"email": auth.admin_email(),
                                           "password": auth.DEFAULT_PASSWORD}).status_code == 200
    r = c.get("/api/results").json()
    assert r["status"]["fresh"] and len(r["table"]) == 24
    assert len(c.get("/api/cells", params={"target": "ACC-DIGI", "k": "7"}).json()) == 3 * 6
    assert c.get("/api/domains").status_code == 200
    assert c.get("/").status_code == 200
