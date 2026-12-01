"""The V2 pages' backend: sample workbook loader, promotion detail, optimizer platform filter, market snapshots."""

import json

import pytest
from fastapi.testclient import TestClient

from api import auth
from api.main import app
from app import api_v2, sample_data
from app.connectors import market_snapshot as ms


@pytest.fixture()
def client(v2_engine, tmp_path, monkeypatch):
    monkeypatch.setattr(auth, "REVOKED", tmp_path / "revoked.json")
    auth._fail.clear()
    app.dependency_overrides[api_v2.engine] = lambda: v2_engine
    c = TestClient(app)
    c.post("/api/auth/login", json={"email": auth.admin_email(), "password": auth.DEFAULT_PASSWORD})
    yield c
    app.dependency_overrides.clear()


def test_sample_is_built_from_the_operational_sheets_only():
    d = sample_data.build()
    assert len(d["discount_policies"]) == 22 and len(d["media_performance"]) == 45
    obs = d["product_observations"]
    assert len(obs) > 500 and {o["platform"] for o in obs} == {"digikala", "okala", "snappmarket"}
    assert obs == sorted(obs, key=lambda o: o["observed_at"])                 # change detection needs time order
    # the analysis cut-off (day 135, 18:00) holds: nothing observed later is loaded
    assert max(o["observed_at"] for o in obs) <= sample_data.scenario_time(134 * 24 + 18).isoformat()
    m = d["media_performance"]
    assert all(r["attribution_method"] == "manual" and r["is_estimated"] == "true" for r in m)   # assumed, and says so
    assert len({r["campaign_id"] for r in m}) == len(m)                       # cumulative reports never summed


def test_sample_load_is_idempotent_and_feeds_the_pages(client):
    assert client.get("/api/v2/sample/status").json()["promotions"] == 0
    r = client.post("/api/v2/sample/load").json()
    assert r["loaded"] and r["runs"]["product_observations"]["rejected"] == 3      # the workbook's own broken rows
    assert client.post("/api/v2/sample/load").json()["loaded"] is False

    promos = client.get("/api/v2/promotions?limit=200").json()["items"]
    assert len(promos) == 54 and all(p["origin"] == "SIMULATED" and p["title"] for p in promos)
    breaches = [p for p in promos if p["compliance"] == "BREACH"]
    assert len(breaches) == 5 and all(p["discount_pct"] > p["policy_cap"] for p in breaches)
    h = client.get(f"/api/v2/promotions/{breaches[0]['promotion_id']}/history").json()
    assert len(h["observations"]) >= 2 and {e["event_type"] for e in h["events"]} >= {"STARTED"}

    k = client.get("/api/v2/analytics/media-kpis?group_by=platform").json()
    assert {x["platform"] for x in k} == {"digikala", "okala", "snappmarket"}


def test_optimizer_leaves_out_unchecked_platforms_and_out_of_stock(client):
    client.post("/api/v2/sample/load")
    r = client.post("/api/v2/budgets/optimize", json={"total_budget": 6e8, "include_platforms": ["digikala", "okala"],
                                                       "overrides": {"okala": {"inventory_available": False}}}).json()
    b = r["scenarios"]["balanced"]
    lines = {l["line_id"]: l for l in b["lines"]}
    assert set(lines) == {"digikala", "okala"} and lines["okala"]["status"] == "NOT_EXECUTABLE"
    assert lines["okala"]["allocation"] == 0 and b["by_platform"].get("digikala", 0) > 0
    rec = client.get("/api/v2/recommendations?agent=budget&status=PENDING").json()["items"]
    assert any(x["entity_id"] == r["opt_id"] for x in rec)


def test_market_snapshots_are_served_read_only(client, tmp_path, monkeypatch):
    (tmp_path / "2026-12-01").mkdir()
    (tmp_path / "2026-12-01" / "summary.json").write_text(json.dumps({"date": "2026-12-01", "source": "t", "checks": [{"id": "x"}]}))
    monkeypatch.setattr(ms, "SNAP_DIR", tmp_path)
    assert client.get("/api/v2/market/snapshots").json() == [{"date": "2026-12-01", "source": "t", "checks": 1}]
    assert client.get("/api/v2/market/snapshots/2026-12-01").json()["checks"] == [{"id": "x"}]
    assert client.get("/api/v2/market/snapshots/2026-12-02").status_code == 404
    assert client.get("/api/v2/market/snapshots/..%2F..%2Fapp").status_code in (404, 422)


def test_dotenv_is_read_by_command_line_tools_too(tmp_path, monkeypatch):
    from app import config
    (tmp_path / ".env").write_text("﻿# c\nHTTP_CONTACT=me@example.com\nAPP_ENV=x\n", encoding="utf-8")
    monkeypatch.delenv("HTTP_CONTACT", raising=False)
    monkeypatch.setenv("APP_ENV", "dev")                               # the real environment wins
    config._load_dotenv(tmp_path / ".env")
    try:
        s = config.load_settings()
        assert s.http_user_agent.endswith("(+me@example.com)") and config.env("APP_ENV") == "dev"
    finally:
        monkeypatch.delenv("HTTP_CONTACT", raising=False)


def test_promotion_agent_writes_plain_persian_and_joins_platforms(client):
    client.post("/api/v2/sample/load")
    client.post("/api/v2/agents/run", json={"agents": ["promotion"]})
    recs = client.get("/api/v2/recommendations?agent=promotion&limit=200").json()["items"]
    breach = [r for r in recs if r["severity"] == "high"]
    # 5 offers are over their cap; 4 were seen recently, the 5th is stale against the sample's own clock
    # (its last observation is more than 48 h before the sample's latest one), so the agent asks for fresh data
    assert len(breach) == 4 and all(r["finding"].startswith("مشکل: تخفیف «") for r in breach)
    assert sum(r["data_freshness"] == "STALE" for r in recs) == 21
    assert all("کمترین قیمت مجاز" in r["suggested_action"] for r in breach)
    joined = [r for r in breach if "ارتباط:" in r["finding"]]
    assert joined and all("هماهنگ" in r["finding"] for r in joined)      # same product over its cap on 2+ platforms
