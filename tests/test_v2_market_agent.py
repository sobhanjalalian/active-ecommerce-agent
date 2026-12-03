"""The daily run as one pipeline: problems found and retried (run_health), the run stored (scrape_runs), and the
market agent's recommendations in the approval queue, with the manager's decisions fed back."""

import json
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.agents import market_agent as ma
from app.agents import recommendations as reco
from app.connectors import daily_all
from app.connectors.http import CollectionError
from app.db import recommendations, scrape_runs
from app.intelligence import daily_compare as dc
from app.intelligence import run_health as rh
from app.intelligence import run_store
from tests.test_v2_daily_compare import D1, D2, two_days  # noqa: F401 - fixture

NOW = datetime(2026, 12, 4, 10, 0, tzinfo=timezone.utc)


# ---------------------------------------------------------------- problems, in plain words
def test_failures_are_classified():
    assert rh.classify(CollectionError("TEMPORARILY_UNAVAILABLE", "timeout"))[0] == "TEMPORARILY_UNAVAILABLE"
    assert rh.classify(KeyError("data"))[0] == "PARSE_ERROR"
    assert rh.classify(RuntimeError("x"))[0] == "ERROR"


def test_issues_say_who_fixes_what():
    got = {(i["part"], i["platform"]): i for i in rh.issues([
        rh.outcome("brands", "okala", "TEMPORARILY_UNAVAILABLE", "timeout"),
        rh.outcome("banners", "snappmarket", "AUTH_REQUIRED", "HTTP 401"),
        rh.outcome("banners", "digikala", "AUTH_REQUIRED", "HTTP 403"),
        rh.outcome("brands", "digikala", "PARSE_ERROR", "KeyError: products"),
        rh.outcome("brands", "snappmarket", rows=40),
        rh.outcome("banners", "okala", rows=0),
    ], previous_counts={"brands:snappmarket": 200})}
    down = got[("brands", "okala")]
    assert (down["code"], down["severity"], down["auto_fix"]) == ("SITE_DOWN", "medium", "retry")
    assert "دیگر امتحان" in down["fix"]
    assert (got[("banners", "snappmarket")]["code"], got[("banners", "snappmarket")]["severity"]) == ("LOGIN_NEEDED", "low")
    assert got[("banners", "digikala")]["severity"] == "high" and got[("banners", "digikala")]["auto_fix"] is None
    assert got[("brands", "digikala")]["code"] == "SITE_CHANGED"
    assert got[("brands", "snappmarket")]["code"] == "LOW_VOLUME" and "200" in got[("brands", "snappmarket")]["detail"]
    assert got[("banners", "okala")]["code"] == "EMPTY"
    order = [i["severity"] for i in rh.issues([rh.outcome("banners", "snappmarket", "AUTH_REQUIRED"),
                                               rh.outcome("brands", "okala", "PARSE_ERROR")])]
    assert order == ["high", "low"]


def test_unknown_banner_brands_and_retry_result():
    i = rh.issues([rh.outcome("banners", "okala", rows=12, brand_banners=10, unknown_brand_banners=5)])[0]
    assert i["code"] == "UNKNOWN_BRANDS" and i["severity"] == "low"
    down = rh.issues([rh.outcome("brands", "okala", "TEMPORARILY_UNAVAILABLE")])[0]
    fixed = rh.after_retry(down, rh.outcome("brands", "okala", rows=300))
    assert fixed["resolved"] and fixed["attempts"] == 1 and "300" in fixed["resolution"]
    still = rh.after_retry(down, rh.outcome("brands", "okala", "TEMPORARILY_UNAVAILABLE"))
    assert not still["resolved"] and still["fix"].startswith("تلاش دوباره هم جواب نداد")


def test_no_fresh_run_is_a_problem():
    assert rh.stale(NOW - timedelta(hours=5), NOW) is None
    late = rh.stale(NOW - timedelta(hours=50), NOW)
    assert late["code"] == "NO_FRESH_RUN" and late["severity"] == "high" and "50" in late["title"]
    assert rh.stale(None, NOW)["title"] == "جمع‌آوری روزانه اجرا نشده است"


def test_run_status():
    ok = [rh.outcome("brands", "okala", rows=10), rh.outcome("banners", "snappmarket", "AUTH_REQUIRED")]
    assert rh.status(ok, rh.issues(ok)) == "ok"                      # the known Snapp Market gap does not count
    bad = [rh.outcome("brands", "okala", "TEMPORARILY_UNAVAILABLE"), rh.outcome("banners", "okala", "ERROR")]
    assert rh.status(bad, rh.issues(bad)) == "failed"
    part = [rh.outcome("brands", "okala", rows=10), rh.outcome("brands", "digikala", "PARSE_ERROR")]
    assert rh.status(part, rh.issues(part)) == "partial"


# ---------------------------------------------------------------- the daily run with fake sites
class FakeSites:
    """parts for daily_all.run: each (part, platform) answers from a list, one answer per call."""

    def __init__(self, plan):
        self.plan, self.calls = plan, []

    def parts(self):
        def make(part, default):
            def fn(platforms, report):
                bad = 0
                for p in platforms:
                    self.calls.append((part, p))
                    answers = self.plan[(part, p)]
                    a = answers.pop(0) if len(answers) > 1 else answers[0]
                    if isinstance(a, Exception):
                        if isinstance(a, ZeroDivisionError):
                            raise a                                   # the whole step breaks
                        report.append(rh.outcome(part, p, *rh.classify(a)))
                        bad += 1
                    else:
                        report.append(rh.outcome(part, p, rows=a))
                return 1 if bad else 0
            return fn, default
        return {"brands": make("brands", ["okala", "digikala"]), "banners": make("banners", ["okala"]),
                "active_site": make("active_site", ["active"])}


@pytest.fixture()
def snap(tmp_path, monkeypatch):
    monkeypatch.setattr(daily_all, "SNAP_DIR", tmp_path)
    monkeypatch.setattr(dc, "SNAP_DIR", tmp_path)
    return tmp_path


def test_a_site_that_was_down_is_tried_again_and_the_run_is_ok(snap):
    sites = FakeSites({("brands", "okala"): [CollectionError("TEMPORARILY_UNAVAILABLE", "timeout"), 300],
                       ("brands", "digikala"): [500], ("banners", "okala"): [20], ("active_site", "active"): [1]})
    waited = []
    code = daily_all.run(D2, ["brands", "banners", "active_site"], db=False, parts=sites.parts(),
                         retry_wait=7, sleep=waited.append)
    assert code == 0 and waited == [7]
    assert sites.calls.count(("brands", "okala")) == 2 and sites.calls.count(("brands", "digikala")) == 1
    run = json.loads((snap / D2 / "run.json").read_text(encoding="utf-8"))
    assert run["status"] == "ok" and run["run_id"].startswith("RUN-")
    assert (snap / D2 / "runs" / f"{run['run_id']}.json").exists()
    i = run["issues"][0]
    assert (i["code"], i["resolved"]) == ("SITE_DOWN", True)
    assert {r["step"]: r["ok"] for r in run["steps"]}["brands"] is True
    assert run["counts"]["brands:okala"] == 300


def test_a_changed_site_is_not_retried_and_the_run_is_partial(snap):
    sites = FakeSites({("brands", "okala"): [KeyError("products")], ("brands", "digikala"): [500],
                       ("banners", "okala"): [20], ("active_site", "active"): [1]})
    waited = []
    code = daily_all.run(D2, ["brands", "banners", "active_site"], db=False, parts=sites.parts(), sleep=waited.append)
    run = json.loads((snap / D2 / "run.json").read_text(encoding="utf-8"))
    assert code == 2 and waited == [] and run["status"] == "partial"
    assert run["issues"][0]["code"] == "SITE_CHANGED" and not run["issues"][0]["resolved"]


def test_a_step_that_breaks_as_a_whole_is_retried(snap):
    sites = FakeSites({("brands", "okala"): [ZeroDivisionError(), 100], ("brands", "digikala"): [200],
                       ("banners", "okala"): [20], ("active_site", "active"): [1]})
    code = daily_all.run(D2, ["brands", "banners", "active_site"], db=False, parts=sites.parts(), sleep=lambda s: None)
    run = json.loads((snap / D2 / "run.json").read_text(encoding="utf-8"))
    assert code == 0, run["issues"]
    assert run["issues"][0]["platform"] == "all" and run["issues"][0]["resolved"]
    assert {o["platform"] for o in run["outcomes"] if o["part"] == "brands"} == {"okala", "digikala"}


def test_volume_is_compared_with_the_previous_run(snap):
    plan = {("brands", "okala"): [300], ("brands", "digikala"): [500], ("banners", "okala"): [20], ("active_site", "active"): [1]}
    daily_all.run(D1, ["brands", "banners", "active_site"], db=False, parts=FakeSites(plan).parts(), sleep=lambda s: None)
    plan[("brands", "okala")] = [40]
    code = daily_all.run(D2, ["brands", "banners", "active_site"], db=False, parts=FakeSites(plan).parts(), sleep=lambda s: None)
    run = json.loads((snap / D2 / "run.json").read_text(encoding="utf-8"))
    assert code == 2 and run["issues"][0]["code"] == "LOW_VOLUME"


# ---------------------------------------------------------------- the market agent
def _run_doc(issues=None):
    return {"run_id": "RUN-20261204-100000", "date": D2, "trigger": "schedule", "started_at": "2026-12-04T10:00:00+03:30",
            "finished_at": "2026-12-04T10:15:00+03:30", "status": "partial", "steps": [], "outcomes": [], "counts": {},
            "issues": issues if issues is not None else rh.issues([rh.outcome("brands", "digikala", "PARSE_ERROR", "KeyError"),
                                                                   rh.outcome("banners", "snappmarket", "AUTH_REQUIRED")])}


def _pending(c):
    return {(r["entity_type"], r["entity_id"]): r for r in reco.list_recommendations(c, status="PENDING", agent="market")["items"]}


def test_agent_turns_the_day_into_decisions(two_days, v2_engine):  # noqa: F811
    rep = dc.report(D2, two_days)
    with v2_engine.begin() as c:
        brief = ma.run(c, rep, _run_doc(), now=NOW)
        got = _pending(c)
    assert got[("banner", "okala:اکتیو")]["severity"] == "high"                      # Active's banner is gone
    assert ("banner", "okala:سافتلن") in got                                         # a direct rival's new banner
    assert ("featured", "digikala:search:مایع لباسشویی") in got
    kw = got[("keyword", "digikala:مایع لباسشویی")]
    assert "از جایگاه 2 به 9" in kw["finding"] and kw["severity"] == "medium"
    assert got[("keyword", "digikala:نرم کننده")]["severity"] == "medium"            # not there yesterday either
    assert ("keyword_buy", "digikala:مایع لباسشویی") in got
    issue = got[("data_issue", "digikala:brands:SITE_CHANGED")]
    assert issue["severity"] == "high" and "پارسر" in issue["suggested_action"]
    assert not any(k[1].startswith("snappmarket:banners") for k in got)              # the known gap is not news
    assert all(r["origin"] == "LIVE" and r["approval_status"] == "PENDING" for r in got.values())
    assert any(e.get("type") == "tool_trace" for e in kw["evidence"])
    assert brief["headline"].startswith(f"{len(brief['created'])} مورد تازه برای تصمیم شما")
    assert len(brief["issues_open"]) == 2 and brief["llm"] is None


def test_two_runs_a_day_do_not_repeat(two_days, v2_engine):  # noqa: F811
    rep = dc.report(D2, two_days)
    with v2_engine.begin() as c:
        first = ma.run(c, rep, _run_doc(), now=NOW)
        second = ma.run(c, rep, _run_doc(), now=NOW + timedelta(hours=7))
        n = c.execute(select(recommendations.c.recommendation_id)).all()
    assert second["created"] == [] and second["unchanged"] == len(first["created"]) == len(n)
    assert second["headline"].startswith("مورد تازه‌ای برای تصمیم نیست")


def test_the_managers_decisions_are_respected(two_days, v2_engine):  # noqa: F811
    rep = dc.report(D2, two_days)
    with v2_engine.begin() as c:
        ma.run(c, rep, _run_doc([]), now=NOW)
        got = _pending(c)
        with pytest.raises(reco.DecisionError):
            reco.decide(c, got[("keyword", "digikala:مایع لباسشویی")]["recommendation_id"], "agent:market", approve=True)
        reco.decide(c, got[("keyword", "digikala:مایع لباسشویی")]["recommendation_id"], "manager@active", approve=False,
                    note="این کلمه برای ما مهم نیست")
        reco.decide(c, got[("banner", "okala:اکتیو")]["recommendation_id"], "manager@active", approve=True,
                    edited_action="با اکالا تماس گرفته شود")
    later = json.loads(json.dumps(rep))
    later["date"] = "2026-12-05"                                                      # the same findings, a day later
    with v2_engine.begin() as c:
        brief = ma.run(c, later, _run_doc([]), now=datetime.now(timezone.utc) + timedelta(days=1))
        got = _pending(c)
    why = {s["entity"]: s["why"] for s in brief["suppressed"]}
    assert why["keyword:digikala:مایع لباسشویی"] == "rejected"
    assert why["banner:okala:اکتیو"] == "approved"
    assert ("keyword", "digikala:مایع لباسشویی") not in got and ("banner", "okala:اکتیو") not in got
    fol = {f["entity"]: f for f in brief["followups"]}
    assert fol["banner:okala:اکتیو"]["action"] == "با اکالا تماس گرفته شود"
    assert fol["banner:okala:اکتیو"]["today"] == "اکالا: امروز اکتیو 0 بنر دارد (0.0% از دیده‌شدن بنرها)."


def test_rejection_cools_down_for_a_week_only(two_days, v2_engine):  # noqa: F811
    rep = dc.report(D2, two_days)
    with v2_engine.begin() as c:
        ma.run(c, rep, _run_doc([]), now=NOW)
        rid = _pending(c)[("keyword", "digikala:مایع لباسشویی")]["recommendation_id"]
        reco.decide(c, rid, "manager@active", approve=False)
    later = json.loads(json.dumps(rep))
    later["date"] = "2026-12-20"
    with v2_engine.begin() as c:
        brief = ma.run(c, later, _run_doc([]), now=datetime.now(timezone.utc) + timedelta(days=ma.COOLDOWN_DAYS + 1))
    assert "keyword:digikala:مایع لباسشویی" not in {s["entity"] for s in brief["suppressed"]}


def test_language_model_text_with_invented_numbers_is_dropped(monkeypatch):
    from core import llm

    class Fake:
        def __init__(self, s):
            pass

        def chat(self, *a, **k):
            return llm.Reply(text="اکتیو 12 بنر دارد.")
    monkeypatch.setattr(llm, "settings", lambda: llm.Settings(provider="anthropic", api_key="k", model="m"))
    monkeypatch.setattr(llm, "Client", Fake)
    brief = {"headline": "2 مورد تازه برای تصمیم شما.", "created": [{"finding": "اکالا: اکتیو 3 بنر دارد."}], "good": [],
             "issues_open": [], "followups": []}
    out = ma._polish(brief)
    assert out["text"] is None and "12" in out["dropped"]
    monkeypatch.setattr(Fake, "chat", lambda self, *a, **k: llm.Reply(text="اکالا: اکتیو 3 بنر دارد؛ 2 مورد منتظر شماست."))
    assert ma._polish(brief)["text"].startswith("اکالا")


# ---------------------------------------------------------------- end to end: run -> database -> agent
def test_daily_run_stores_itself_and_feeds_the_agent(two_days, v2_engine, monkeypatch):  # noqa: F811
    import app.db
    monkeypatch.setattr(daily_all, "SNAP_DIR", two_days)
    monkeypatch.setattr(dc, "SNAP_DIR", two_days)
    monkeypatch.setattr(app.db, "get_engine", lambda: v2_engine)
    sites = FakeSites({("brands", "okala"): [300], ("brands", "digikala"): [KeyError("x")],
                       ("banners", "okala"): [20], ("active_site", "active"): [1]})
    code = daily_all.run(D2, daily_all.STEPS, db=True, parts=sites.parts(), sleep=lambda s: None, trigger="schedule")
    assert code == 2
    with v2_engine.connect() as c:
        runs = run_store.latest(c)
        rows = c.execute(select(scrape_runs.c.status, scrape_runs.c.trigger)).all()
        pend = _pending(c)
    assert [tuple(r) for r in rows] == [("partial", "schedule")]
    assert run_store.brief(runs[0], "market")["created"] and ("data_issue", "digikala:brands:SITE_CHANGED") in pend
    assert ("banner", "okala:سافتلن") in pend
    brief = json.loads((two_days / D2 / "brief.json").read_text(encoding="utf-8"))
    assert brief["run_id"] == runs[0]["run_id"]
    with v2_engine.connect() as c:
        assert run_store.last_ok_at(c) is not None


def test_api_shows_the_agent_and_runs_it_again(two_days, v2_engine, monkeypatch, tmp_path):  # noqa: F811
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from api import auth
    from api.main import app
    from app import api_v2
    monkeypatch.setattr(dc, "SNAP_DIR", two_days)
    monkeypatch.setattr(auth, "REVOKED", tmp_path / "revoked.json")
    auth._fail.clear()
    with v2_engine.begin() as c:
        run_store.record(c, {**_run_doc(), "date": D2})
    app.dependency_overrides[api_v2.engine] = lambda: v2_engine
    try:
        cl = TestClient(app)
        assert cl.get("/api/v2/market/agent").status_code == 401
        cl.post("/api/auth/login", json={"email": auth.admin_email(), "password": auth.DEFAULT_PASSWORD})
        st = cl.get("/api/v2/market/agent").json()
        assert st["brief"] is None and st["runs"][0]["issues_open"] == 2 and st["pending"] == []
        brief = cl.post("/api/v2/market/agent/run").json()
        assert brief["created"]
        st = cl.get("/api/v2/market/agent").json()
        assert st["brief"]["run_id"] == "RUN-20261204-100000" and len(st["pending"]) == len(brief["created"])
        rid = st["pending"][0]["recommendation_id"]
        assert cl.post(f"/api/v2/recommendations/{rid}/reject", json={"note": "no"}).status_code == 200
        assert cl.get("/api/v2/market/agent").json()["decided"][0]["recommendation_id"] == rid
    finally:
        app.dependency_overrides.clear()
