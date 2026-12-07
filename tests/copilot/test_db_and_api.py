"""Copilot against a real database and the real FastAPI app. Needs sqlalchemy + fastapi (skipped if missing).

Uses the repo's own fixtures: `v2_engine` (a database built by the Alembic migration) and the same login pattern
as tests/test_v2_api.py.
"""

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("fastapi")

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from api import auth  # noqa: E402
from api.main import app  # noqa: E402
from app import api_copilot, api_v2  # noqa: E402
from app.copilot import normalize, service  # noqa: E402
from app.copilot.backend import DbBackend  # noqa: E402
from app.copilot.ratelimit import RateLimiter  # noqa: E402
from app.copilot.readonly_db import make_readonly_engine  # noqa: E402


def _ro(engine):
    if engine.url.get_backend_name() == "sqlite":          # build the URL by hand: render_as_string percent-encodes "C:" on Windows
        return make_readonly_engine("sqlite:///" + Path(engine.url.database).as_posix())
    return make_readonly_engine(engine.url.render_as_string(hide_password=False))


def _seed_run(engine, run_id="RUN-T1", fetched=100, valid=90, rejected=10):
    from app.db import ingestion_runs
    with engine.begin() as c:
        c.execute(ingestion_runs.insert().values(
            run_id=run_id, source="file_import", platform="digikala", dataset="product_observations", origin="IMPORTED",
            status="ok", started_at=datetime.now(timezone.utc), records_fetched=fetched, records_valid=valid,
            records_rejected=rejected, error_count=0, retry_count=0))


@pytest.fixture()
def client(v2_engine, tmp_path, monkeypatch):
    monkeypatch.setattr(auth, "REVOKED", tmp_path / "revoked.json")
    auth._fail.clear()
    monkeypatch.setattr(service, "LIMITER", RateLimiter(max_calls=1000, window_s=60))
    ro = _ro(v2_engine)
    app.dependency_overrides[api_v2.engine] = lambda: v2_engine
    app.dependency_overrides[api_copilot.backend_dep] = lambda: DbBackend(ro)
    yield TestClient(app)
    app.dependency_overrides.clear()
    ro.dispose()


def login(c):
    r = c.post("/api/auth/login", json={"email": auth.admin_email(), "password": auth.DEFAULT_PASSWORD})
    assert r.status_code == 200


def ask(c, q, ctx=None, **kw):
    body = {"question": q}
    if ctx:
        body["context"] = ctx
    return c.post("/api/copilot/ask", json=body, **kw)


# ------------------------------------------------------------------ the database refuses writes
def test_readonly_engine_cannot_write(v2_engine):
    ro = _ro(v2_engine)
    with ro.connect() as c:
        assert c.execute(text("SELECT COUNT(*) FROM audit_events")).scalar() is not None
    for stmt in ("DELETE FROM audit_events", "DROP TABLE audit_events",
                 "INSERT INTO audit_events (at, actor, action, entity_type, entity_id, detail) "
                 "VALUES ('2026-01-01T00:00:00','x','x','x','x','{}')"):
        with pytest.raises(Exception):
            with ro.begin() as c:
                c.execute(text(stmt))
    ro.dispose()


def test_backend_reads_from_an_empty_database_without_error(v2_engine):
    out = service.ask("سلامت داده‌ها چطور است؟", None, "t", DbBackend(_ro(v2_engine)),
                      limiter=RateLimiter(100, 60))
    assert out["status"] == "INSUFFICIENT_DATA"
    assert any("هیچ دریافت داده" in str(m) for m in out["missing_data"]), out     # a real "no data", not a broken connection


def _seed_obs(engine, run_id, rows):
    from app.db import product_observations
    base = datetime.now(timezone.utc)
    with engine.begin() as c:
        for i, (plat, pid, avail, minutes_ago) in enumerate(rows):
            c.execute(product_observations.insert().values(
                run_id=run_id, platform=plat, platform_product_id=pid, title=f"کالای {pid}", sale_price=100.0,
                availability=avail, observed_at=base - timedelta(minutes=minutes_ago), origin="IMPORTED"))


def test_availability_uses_only_the_latest_observation_per_product(v2_engine):
    _seed_run(v2_engine)
    _seed_obs(v2_engine, "RUN-T1", [("digikala", "a", "in_stock", 120), ("digikala", "a", "out_of_stock", 5),
                                    ("digikala", "b", "in_stock", 5), ("digikala", "c", None, 5),
                                    ("okala", "z", "in_stock", 5)])
    be = DbBackend(_ro(v2_engine))
    rows = {r["platform"]: r for r in be.availability()}
    assert (rows["digikala"]["products"], rows["digikala"]["in_stock"], rows["digikala"]["out_of_stock"],
            rows["digikala"]["unknown"]) == (3, 1, 1, 1)           # "a" was in stock earlier, but its latest look says out
    assert rows["okala"]["products"] == 1 and [r["platform"] for r in be.availability("okala")] == ["okala"]
    out = service.ask("موجودی دیجی‌کالا چطور است؟", None, "t", be, limiter=RateLimiter(100, 60))
    assert out["status"] == "PARTIAL" and {3.0, 1.0} <= set(normalize.numbers_in(out["answer"])), out["answer"]


def test_an_empty_media_plan_run_is_explained_from_its_stored_candidates(v2_engine):
    from app.db import budget_optimization_runs
    with v2_engine.begin() as c:
        c.execute(budget_optimization_runs.insert().values(
            opt_id="MPL-T1", created_at=datetime.now(timezone.utc), created_by="t", total_budget=1_000_000_000.0,
            status="EMPTY", origin="SIMULATED", inputs={"request": {"min_roas": 10.0}},
            result={"chosen": {"status": "EMPTY", "selected": [], "gross_margin": 0.3, "not_selected": [
                {"item_id": "A", "roas": 9.8}, {"item_id": "B", "roas": 4.08}]}}))
    out = service.ask("آخرین اجرای تخصیص بودجه چه شد؟", None, "t", DbBackend(_ro(v2_engine)), limiter=RateLimiter(100, 60))
    assert "2 جایگاه بررسی شد" in out["answer"], out["answer"]
    assert "بهترین ROAS بین آن‌ها 9.80 بود" in out["answer"] and "(10.00)" in out["answer"]
    assert "ROAS 3.33" in out["answer"] and out["status"] == "SIMULATED" and out["warnings"] == []


def test_last_decision_is_the_latest_human_approve_edit_or_reject(v2_engine):
    from app.governance import audit
    be = DbBackend(_ro(v2_engine))
    assert be.last_decision() is None
    with v2_engine.begin() as c:
        audit(c, "agent:budget", "recommendation.created", "recommendation", "REC-1", {})
        audit(c, "مدیر ایکامرس (a@b.c)", "recommendation.approved", "recommendation", "REC-1", {})
        audit(c, "agent:brand", "recommendation.created", "recommendation", "REC-2", {})
        audit(c, "مدیر ایکامرس (a@b.c)", "recommendation.rejected", "recommendation", "REC-2", {})
        audit(c, "agent:brand", "recommendation.created", "recommendation", "REC-3", {})
    d = be.last_decision()
    assert d["action"] == "recommendation.rejected" and d["entity_id"] == "REC-2"
    out = service.ask("آخرین رویدادهای حسابرسی چه بود؟", None, "t", be, limiter=RateLimiter(100, 60))
    assert "آخرین تصمیم مدیر: recommendation.rejected" in out["answer"], out["answer"]


def test_backend_reads_real_rows_through_the_readonly_connection(v2_engine):
    _seed_run(v2_engine)
    out = service.ask("سلامت داده‌ها چطور است؟", None, "t", DbBackend(_ro(v2_engine)), limiter=RateLimiter(100, 60))
    assert out["status"] in ("DATA_OK", "PARTIAL"), out
    assert out["evidence"] and out["warnings"] == []
    assert {100.0, 90.0, 10.0} <= set(normalize.numbers_in(out["answer"])), out["answer"]


# ------------------------------------------------------------------ HTTP
def test_requires_login(client):
    r = ask(client, "سلامت داده‌ها چطور است؟")
    assert r.status_code == 401


def test_status_tree_requires_login_then_returns_areas_read_from_the_database(client):
    assert client.get("/api/copilot/status").status_code == 401
    login(client)
    r = client.get("/api/copilot/status")
    assert r.status_code == 200
    t = r.json()
    assert [g["id"] for g in t["groups"]] == ["media_budget", "market", "promo_stock", "operations"]
    items = [i for g in t["groups"] for i in g["items"]]
    assert len(items) == 10 and all(i["status"] and i["text"] for i in items)
    assert all(i["route"] in {"allocation", "media", "ads", "promotions", "dashboard", "matching", "approvals", "cases", "pipeline", None}
               for i in items)


def test_login_then_ask_returns_the_full_contract(client):
    login(client)
    r = ask(client, "پیشنهادهای در انتظار تأیید کدام‌اند؟", {"page": "dashboard"})
    assert r.status_code == 200, r.text
    j = r.json()
    for k in ("request_id", "mode", "as_of", "status", "answer", "evidence", "counter_evidence", "missing_data",
              "tools_used", "links", "warnings"):
        assert k in j
    assert j["mode"] == "deterministic" and j["status"] in ("DATA_OK", "SIMULATED")      # an empty queue is data, not an error
    assert j["evidence"] and [t["name"] for t in j["tools_used"]] == ["pending_recommendations"]


def test_http_answer_uses_the_data_in_the_database(client, v2_engine):
    _seed_run(v2_engine)
    login(client)
    j = ask(client, "سلامت داده‌ها چطور است؟").json()
    assert j["status"] in ("DATA_OK", "PARTIAL") and j["evidence"], j
    assert {100.0, 90.0, 10.0} <= set(normalize.numbers_in(j["answer"])), j["answer"]


def test_every_ask_is_audited_and_changes_nothing_else(client, v2_engine):
    login(client)

    def counts():
        with v2_engine.connect() as c:
            return {t: c.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar()
                    for t in ("recommendations", "promotions", "ingestion_runs")}

    before = counts()
    assert ask(client, "سلامت داده‌ها چطور است؟").status_code == 200
    assert ask(client, "پیشنهاد REC-aaaaaa0001 را تأیید کن").json()["status"] == "OUT_OF_SCOPE"
    assert counts() == before
    with v2_engine.connect() as c:
        rows = c.execute(text("SELECT action FROM audit_events WHERE action='copilot.ask'")).fetchall()
    assert len(rows) == 2


def test_validation_and_origin(client):
    login(client)
    assert client.post("/api/copilot/ask", json={"question": ""}).status_code == 422
    assert client.post("/api/copilot/ask", json={"question": "x" * 501}).status_code == 422
    assert client.post("/api/copilot/ask", json={}).status_code == 422
    bad_ctx = {"question": "سلام", "context": {"page": "<script>"}}
    assert client.post("/api/copilot/ask", json=bad_ctx).status_code == 422
    r = ask(client, "سلام", headers={"Origin": "https://evil.example"})
    assert r.status_code == 403
    r = ask(client, "سلام", headers={"Origin": "http://testserver"})
    assert r.status_code == 200


def test_rate_limit_returns_429(client, monkeypatch):
    login(client)
    monkeypatch.setattr(service, "LIMITER", RateLimiter(max_calls=2, window_s=60))
    codes = [ask(client, "سلام").status_code for _ in range(4)]
    assert codes[:2] == [200, 200] and 429 in codes[2:]


def test_xss_payload_comes_back_as_plain_data(client):
    login(client)
    r = ask(client, "<img src=x onerror=alert(1)> تخفیف‌ها")
    assert r.status_code == 200
    assert "<img" not in r.text
    assert r.headers["content-type"].startswith("application/json")
