"""End-to-end through HTTP: login → import → promotions → agent → approval → optimizer → audit."""

import pytest
from fastapi.testclient import TestClient

from api import auth
from api.main import app
from app import api_v2

from datetime import datetime, timedelta, timezone

NOW = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
OLD = (datetime.now(timezone.utc) - timedelta(days=10)).isoformat()
OBS = ("platform,platform_product_id,product_id,list_price,sale_price,observed_at\n"
       f"digikala,dkp-1,P1,100000,70000,{NOW}\n"
       f"digikala,dkp-2,P2,100000,-1,{NOW}\n").encode()
POL = ("policy_id,platform,product_id,max_discount,valid_from,valid_to\n"
       "POL-1,*,*,0.20,2026-01-01,2026-12-31\n").encode()
PERF = ("platform,campaign_id,date,spend,impressions,clicks,attributed_revenue,attribution_method,gross_margin\n"
        + "".join(f"{p},C-{p},2026-10-{d:02d},100,10000,{c},{r},platform_reported,0.4\n"
                  for p, c, r in (("digikala", 80, 600), ("okala", 50, 300)) for d in range(1, 29))).encode()


@pytest.fixture()
def client(v2_engine, tmp_path, monkeypatch):
    monkeypatch.setattr(auth, "REVOKED", tmp_path / "revoked.json")
    auth._fail.clear()
    app.dependency_overrides[api_v2.engine] = lambda: v2_engine
    c = TestClient(app)
    yield c
    app.dependency_overrides.clear()


def login(c):
    r = c.post("/api/auth/login", json={"email": auth.admin_email(), "password": auth.DEFAULT_PASSWORD})
    assert r.status_code == 200


def upload(c, content, name, dataset, origin="IMPORTED"):
    return c.post("/api/v2/ingestion/import", data={"dataset": dataset, "origin": origin},
                  files={"file": (name, content, "text/csv")})


def test_v2_requires_login(client):
    assert client.get("/api/v2/connectors").status_code == 401


def test_full_flow(client):
    login(client)
    cons = client.get("/api/v2/connectors").json()
    assert {c["platform"] for c in cons} == {"digikala", "snappmarket", "okala"}

    assert upload(client, POL, "p.csv", "discount_policies").json()["valid"] == 1
    r = upload(client, OBS, "o.csv", "product_observations").json()
    assert (r["valid"], r["rejected"]) == (1, 1)
    q = client.get("/api/v2/data-quality/quarantine", params={"run_id": r["run_id"]}).json()
    assert q["total"] == 1 and q["items"][0]["payload"]["platform_product_id"] == "dkp-2"

    promos = client.get("/api/v2/promotions", params={"breach_only": True}).json()
    assert promos["total"] == 1 and promos["items"][0]["compliance"] == "BREACH"

    run = client.post("/api/v2/agents/run", json={}).json()
    assert run["agents"]["promotion"]["created"] == 1 and run["llm_tokens"] == 0
    again = client.post("/api/v2/agents/run", json={}).json()
    assert again["agents"]["promotion"]["created"] == 0                 # no duplicate recommendation

    rec = client.get("/api/v2/recommendations", params={"status": "PENDING"}).json()["items"][0]
    assert rec["severity"] == "high" and rec["evidence"]
    ok = client.post(f"/api/v2/recommendations/{rec['recommendation_id']}/approve",
                     json={"edited_action": "Ask the Digikala owner to review dkp-1", "note": "ok"}).json()
    assert ok["approval_status"] == "EDITED" and ok["decided_by"].endswith(f"({auth.admin_email()})")
    assert client.post(f"/api/v2/recommendations/{rec['recommendation_id']}/reject", json={}).status_code == 409

    assert upload(client, PERF, "m.csv", "media_performance").json()["valid"] == 56
    k = {x["platform"]: x for x in client.get("/api/v2/analytics/media-kpis").json()}
    assert k["digikala"]["roas"] == pytest.approx(6.0) and k["okala"]["ctr"] == pytest.approx(0.005)

    opt = client.post("/api/v2/budgets/optimize", json={"total_budget": 5000}).json()
    bal = opt["scenarios"]["balanced"]
    assert bal["status"] == "OPTIMAL" and bal["totals"]["allocated"] <= 5000 + 1e-6
    lines = {x["line_id"]: x for x in bal["lines"]}
    assert lines["snappmarket"]["status"] == "INSUFFICIENT_DATA"        # no history: no invented numbers
    assert bal["origin"] == "IMPORTED" and opt["recommendation_ids"]

    actions = {a["action"] for a in client.get("/api/v2/audit", params={"limit": 200}).json()}
    assert {"ingestion.run", "recommendation.created", "recommendation.edited", "budget.optimize"} <= actions


def test_stale_promotion_asks_for_fresh_data_instead_of_judging(client):
    login(client)
    upload(client, POL, "p.csv", "discount_policies")
    old = f"platform,platform_product_id,product_id,list_price,sale_price,observed_at\nokala,ok-9,P1,100000,50000,{OLD}\n"
    upload(client, old.encode(), "o.csv", "product_observations")
    client.post("/api/v2/agents/run", json={})
    rec = client.get("/api/v2/recommendations").json()["items"][0]
    assert rec["data_freshness"] == "STALE" and rec["severity"] == "medium" and "مشاهده‌ی تازه" in rec["suggested_action"]


def test_upload_limits(client, monkeypatch):
    login(client)
    assert upload(client, b"x", "evil.exe", "product_observations").status_code == 415
    monkeypatch.setenv("UPLOAD_MAX_MB", "0.000001")
    assert upload(client, OBS, "o.csv", "product_observations").status_code == 413
    assert upload(client, OBS, "o.csv", "product_observations", origin="LIVE").status_code == 422


def test_production_refuses_the_default_password(client, monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.delenv("ACTIVE_ADMIN_PASSWORD", raising=False)
    r = client.post("/api/auth/login", json={"email": auth.admin_email(), "password": auth.DEFAULT_PASSWORD})
    assert r.status_code == 403 and r.json()["detail"] == "default_password_disabled"
