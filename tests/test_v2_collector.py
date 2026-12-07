"""The collector decides on its own when the daily web scraping runs: slots, catch-up, retries, cut-off runs,
the panel request, the weekly backup, and copying the database into PostgreSQL."""

import json
import os
import socket
import zipfile
from datetime import datetime, timedelta, timezone

import pytest

from app.connectors import collector as col
from app.connectors import daily_all as da

TZ = timezone(timedelta(hours=1))
S = {"times": [col.parse_time(t) for t in ("08:30", "13:00", "19:00")], "retries": 2, "retry_after_min": 30,
     "count_from_min": 90}


def at(h, m=0, day=4):
    return datetime(2026, 12, day, h, m, tzinfo=TZ)


def run(start, status="ok", end=None):
    return {"run_id": f"RUN-{start:%Y%m%d-%H%M%S}", "started_at": start.isoformat(), "status": status,
            "finished_at": (end or start + timedelta(minutes=20)).isoformat()}


@pytest.fixture
def snap(tmp_path, monkeypatch):
    monkeypatch.setattr(da, "SNAP_DIR", tmp_path)
    monkeypatch.setattr(da, "LOCK", tmp_path / ".run.lock")
    monkeypatch.delenv("COLLECT_TIMES", raising=False)
    return tmp_path


def save_run(snap, doc):
    d = snap / doc["started_at"][:10] / "runs"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{doc['run_id']}.json").write_text(json.dumps(doc), encoding="utf-8")


# ---------------------------------------------------------------- the decision
def test_slots_look_back_over_yesterday():
    assert col.last_slot(at(7), S["times"]) == (at(19, day=3), at(13, day=3))
    assert col.next_slot(at(7), S["times"]) == at(8, 30) and col.next_slot(at(20), S["times"]) == at(8, 30, day=5)
    assert col.last_slot(at(8, 30), S["times"])[0] == at(8, 30)
    assert col.last_slot(at(21), S["times"]) == (at(19), at(13))


def test_a_slot_with_a_complete_run_is_done_and_a_missed_one_is_made_up():
    assert not col.decide(at(13, 30), [run(at(13, 1))], S)["run"]
    d = col.decide(at(14, 27), [run(at(8, 31))], S)                 # the computer was off at 13:00
    assert d["run"] and d["trigger"] == "schedule" and "missed" in d["why"] and "جبران" in d["why_fa"]
    d = col.decide(at(7), [], S)                                    # nothing since yesterday 19:00
    assert d["run"] and d["slot"].startswith("2026-12-03T19:00")


def test_a_late_catch_up_run_counts_for_the_next_slot_too():
    """A run at 12:40 (making up 08:30) is not followed by another at 13:00."""
    assert not col.decide(at(13, 1), [run(at(12, 40))], S)["run"]
    assert not col.decide(at(8, 31), [run(at(7, 5))], S)["run"]     # 07:05 made up yesterday's 19:00
    assert col.decide(at(13, 1), [run(at(11, 0))], S)["run"]         # earlier than 90 minutes before: not counted


def test_a_run_with_problems_is_tried_again_after_30_minutes_at_most_twice():
    first = run(at(13), "partial", at(13, 20))
    d = col.decide(at(13, 30), [first], S)
    assert not d["run"] and d["next_try"].startswith("2026-12-04T13:50")
    d = col.decide(at(13, 51), [first], S)
    assert d["run"] and d["trigger"] == "retry" and "try 2 of 3" in d["why"]
    three = [first, run(at(13, 51), "failed", at(14, 5)), run(at(14, 36), "interrupted", at(14, 40))]
    d = col.decide(at(16), three, S)
    assert not d["run"] and "failed 3 times" in d["why"]
    assert col.decide(at(19, 1), three, S)["run"]                    # the next slot starts afresh


def test_a_running_run_and_a_panel_request():
    assert not col.decide(at(13, 5), [], S, running=True)["run"]
    d = col.decide(at(13, 30), [run(at(13, 1))], S, requested={"by": "manager"})
    assert d["run"] and d["trigger"] == "panel"


def test_times_from_env(snap, monkeypatch):
    (snap / "daily.json").write_text(json.dumps({"schedule": {"times": ["13:00"], "retries": 1}}), encoding="utf-8")
    s = col.settings()
    assert [t.strftime("%H:%M") for t in s["times"]] == ["13:00"] and s["retries"] == 1 and s["retry_after_min"] == 30
    monkeypatch.setenv("COLLECT_TIMES", "19:00, 8:30")
    assert [t.strftime("%H:%M") for t in col.settings()["times"]] == ["08:30", "19:00"]


# ---------------------------------------------------------------- lock and cut-off runs
def test_lock_of_a_finished_process_on_this_host_is_stale(snap):
    if os.name != "posix":
        pytest.skip("process check is for the Linux service")
    da.LOCK.write_text(json.dumps({"pid": 999999, "host": socket.gethostname(), "started": at(9).isoformat()}))
    assert not da.lock_alive()
    da.LOCK.write_text(json.dumps({"pid": os.getpid(), "host": socket.gethostname(), "started": at(9).isoformat()}))
    assert da.lock_alive()
    da.LOCK.write_text(json.dumps({"pid": 1, "host": "windows-pc", "started": at(9).isoformat()}))
    assert da.lock_alive()                                          # another host: trusted until LOCK_HOURS
    old = da.LOCK.stat().st_mtime - da.LOCK_HOURS * 3600 - 5
    os.utime(da.LOCK, (old, old))
    assert not da.lock_alive()
    da.LOCK.write_text("2026-12-04T09:39:30+01:00")                  # a lock from before the owner was recorded
    assert da.lock_info()["started"].startswith("2026-12-04") and da.lock_alive()


def test_a_run_left_running_without_a_lock_is_marked_interrupted(snap):
    doc = {**run(at(13, 5), "running"), "finished_at": None, "database": False, "steps": [], "issues": []}
    save_run(snap, doc)
    assert col.sweep(at(14)) == [doc["run_id"]]
    saved = json.loads((snap / "2026-12-04" / "runs" / f"{doc['run_id']}.json").read_text(encoding="utf-8"))
    assert saved["status"] == "interrupted" and saved["issues"][0]["code"] == "INTERRUPTED"
    assert "13:05" in saved["issues"][0]["title"]
    d = col.decide(at(14), [saved], S)                               # tried again: 30 minutes have passed
    assert d["run"] and d["trigger"] == "retry"


def test_the_run_holding_the_lock_is_left_alone(snap):
    doc = {**run(at(13, 1), "running"), "finished_at": None, "database": False}
    save_run(snap, doc)
    da.LOCK.write_text(json.dumps({"pid": os.getpid(), "host": socket.gethostname(), "started": at(13).isoformat()}))
    assert col.sweep(at(13, 10)) == []


def test_previous_run_skips_runs_that_never_finished(snap):
    save_run(snap, {**run(at(8, 31)), "counts": {"brands:okala": 2300}})
    save_run(snap, {**run(at(13, 1), "running")})
    assert da.previous_run("2026-12-04")["counts"] == {"brands:okala": 2300}


# ---------------------------------------------------------------- one look
def test_check_runs_once_when_due_and_answers_a_request(snap):
    calls = []
    assert col.check(lambda trig: calls.append(trig) or 0, at=at(13, 5), log=lambda m: None) == 0
    assert calls == ["schedule"]
    save_run(snap, run(at(13, 5)))
    assert col.check(lambda trig: calls.append(trig) or 0, at=at(13, 40), log=lambda m: None) is None
    col.request("manager")
    assert col.check(lambda trig: calls.append(trig) or 0, at=at(13, 41), log=lambda m: None) == 0
    assert calls == ["schedule", "panel"] and col.pending_request() is None
    beat = col.heartbeat()
    assert beat["alive"] and beat["decision"]["trigger"] == "panel"


def test_daily_all_marks_its_run_running_before_scraping(snap):
    seen = {}

    def brands(platforms, report):
        files = list((snap / "2026-12-04" / "runs").glob("*.json"))
        seen["status"] = json.loads(files[0].read_text(encoding="utf-8"))["status"]
        return 0
    parts = {"brands": (brands, ["okala"]), "banners": (lambda p, r: 0, ["okala"]),
             "active_site": (lambda p, r: 0, ["active"])}
    da.run("2026-12-04", ["brands"], db=False, parts=parts, sleep=lambda s: None)
    assert seen["status"] == "running"
    files = list((snap / "2026-12-04" / "runs").glob("*.json"))
    assert len(files) == 1 and json.loads(files[0].read_text(encoding="utf-8"))["status"] != "running"


# ---------------------------------------------------------------- backup and database copy
def _engine_with_a_run(path):
    from app.db import make_engine, migrate
    from app.intelligence import run_store
    eng = make_engine(f"sqlite:///{path.as_posix()}")
    migrate(eng)
    with eng.begin() as c:
        run_store.record(c, {**run(at(13, 1)), "date": "2026-12-04", "trigger": "schedule", "steps": [],
                             "outcomes": [], "issues": [], "counts": {}})
    return eng


def test_weekly_backup_zips_the_files_and_the_tables_and_keeps_the_newest(snap, tmp_path):
    (snap / "daily.json").write_text("{}", encoding="utf-8")
    save_run(snap, run(at(13, 1)))
    (snap / "2026-12-04" / "brands-okala.json").write_text("{}", encoding="utf-8")
    eng = _engine_with_a_run(tmp_path / "v2.db")
    dest = tmp_path / "backups"
    outs = [col.backup(dest, engine=eng, keep=2, at=at(h)) for h in (9, 10, 11)]
    assert sorted(p.name for p in dest.glob("*.zip")) == [outs[1].name, outs[2].name]
    with zipfile.ZipFile(outs[2]) as z:
        names = z.namelist()
        rows = z.read("database/scrape_runs.jsonl").decode("utf-8").splitlines()
    assert "market_checks/daily.json" in names and "market_checks/2026-12-04/brands-okala.json" in names
    assert json.loads(rows[0])["run_id"] == "RUN-20261204-130100"


def test_copy_db_moves_every_row_once(tmp_path):
    from sqlalchemy import func, select

    from app import db_copy
    from app.db import make_engine, scrape_runs
    src = _engine_with_a_run(tmp_path / "a.db")
    dst = make_engine(f"sqlite:///{(tmp_path / 'b.db').as_posix()}")
    assert db_copy.copy(src, dst)["scrape_runs"] == 1
    assert db_copy.copy(src, dst)["scrape_runs"] == 0                # twice is harmless
    with dst.connect() as c:
        assert c.execute(select(func.count()).select_from(scrape_runs)).scalar_one() == 1


# ---------------------------------------------------------------- panel button
def test_api_collect_now_leaves_the_request_for_the_collector(snap, v2_engine, monkeypatch, tmp_path):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from api import auth
    from api.main import app
    from app import api_v2
    monkeypatch.setattr(auth, "REVOKED", tmp_path / "revoked.json")
    auth._fail.clear()
    app.dependency_overrides[api_v2.engine] = lambda: v2_engine
    try:
        cl = TestClient(app)
        assert cl.post("/api/v2/market/collect").status_code == 401
        cl.post("/api/auth/login", json={"email": auth.admin_email(), "password": auth.DEFAULT_PASSWORD})
        st = cl.get("/api/v2/market/collect").json()
        assert st["times"] and st["running"] is None and st["collector"] is None
        col._beat(decision={})                                       # the collector service is alive
        r = cl.post("/api/v2/market/collect").json()
        assert r["how"] == "collector" and col.pending_request()["by"].endswith(f"({auth.admin_email()})")
        da.LOCK.write_text(json.dumps({"pid": os.getpid(), "host": socket.gethostname(), "started": at(9).isoformat()}))
        assert cl.post("/api/v2/market/collect").status_code == 409
        assert cl.get("/api/v2/market/collect").json()["running"]["host"] == socket.gethostname()
    finally:
        app.dependency_overrides.clear()
