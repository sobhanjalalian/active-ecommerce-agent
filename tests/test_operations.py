"""Operational half: matching, case store, agent, scenarios, budget, acceptance."""

import json
from pathlib import Path

import pytest

from core import agent, budget, cases, ingest, matching, monitor, pipeline, scenarios

DATA = Path(__file__).resolve().parents[1] / "data" / "active_sample.xlsx"


@pytest.fixture(scope="module")
def wb():
    return ingest.load(DATA)


@pytest.fixture()
def store(wb):
    st = cases.CaseStore()
    st.replay_history(wb)
    st.apply_findings(monitor.findings(wb), wb.config.cutoff_hours)
    return st


# ---- product matching ----------------------------------------------------------------------

def test_reordered_title_is_still_a_match():
    r = matching.match_offer("پودر ماشین لباسشویی اکتیو ۵۰۰ گرمی مدل شفاف", "شفاف", 500, 1, None)
    assert r["status"] == matching.MATCH


@pytest.mark.parametrize("title,why", [
    ("پودر ماشین لباسشویی اکتیو مدل شفاف ۱۰۰۰ گرمی", "وزن"),
    ("پودر ماشین لباسشویی اکتیو مدل شفاف ۵۰۰ گرمی بسته دوعددی", "تعداد"),
])
def test_different_product_is_not_a_match(title, why):
    r = matching.match_offer(title, "شفاف", 500, 1, None)
    assert r["status"] != matching.MATCH
    assert any(why in i for i in r["issues"] + r["missing"])


def test_sample_match_counts(wb):
    st = matching.match_all(wb)["status"].value_counts().to_dict()
    assert st.get(matching.MATCH) == 42 and st.get(matching.MISMATCH, 0) + st.get(matching.AMBIGUOUS, 0) == 12


# ---- case store ----------------------------------------------------------------------------

def test_replay_matches_excel_history(wb):
    rep = cases.CaseStore().replay_history(wb)
    assert len(rep) == 8
    assert all(r["rebuilt_status"] == r["sheet_status"] and not r["violations"] for r in rep)


def test_monitoring_is_idempotent(wb, store):
    before = store.counts()
    res = store.apply_findings(monitor.findings(wb), wb.config.cutoff_hours)
    assert res["created"] == [] and store.counts() == before


def test_rejection_creates_no_referral(wb, store):
    c = store.open_case_for((monitor.ISSUE_OOS, "ACC-DIGI", "OFFER-013"))
    d = agent.run_agent(store, wb, wb.config.cutoff_hours, case_ids=[c["case_id"]])["results"][0]
    n_ref = store.counts()["referrals"]
    store.reject(d["draft_id"], "کارشناس دیجی‌کالا", wb.config.cutoff_hours, "شاهد کافی نیست")
    assert store.counts()["referrals"] == n_ref


def test_approval_creates_referral_and_agent_cannot_close(wb, store):
    c = store.open_case_for((monitor.ISSUE_OOS, "ACC-DIGI", "OFFER-013"))
    d = agent.run_agent(store, wb, wb.config.cutoff_hours, case_ids=[c["case_id"]])["results"][0]
    n_ref = store.counts()["referrals"]
    store.approve(d["draft_id"], "کارشناس دیجی‌کالا", wb.config.cutoff_hours)
    assert store.counts()["referrals"] == n_ref + 1
    with pytest.raises(cases.CaseError):
        store.close(c["case_id"], "عامل", wb.config.cutoff_hours)


# ---- agent ---------------------------------------------------------------------------------

def test_agent_uses_only_read_tools_and_no_llm(wb, store):
    run = agent.run_agent(store, wb, wb.config.cutoff_hours)
    assert run["results"] and run["llm_tokens"] == 0
    used = {t for r in run["results"] for t in r["tools"]}
    assert used <= {n for n in dir(agent.Tools) if n.startswith(("read_", "write_draft"))}
    assert all(r["decision"] in (agent.ACTION, agent.CHECK, agent.HUMAN) for r in run["results"])


def test_agent_does_not_duplicate_drafts(wb, store):
    agent.run_agent(store, wb, wb.config.cutoff_hours)
    n = store.counts()["drafts"]
    agent.run_agent(store, wb, wb.config.cutoff_hours)
    assert store.counts()["drafts"] == n


def test_broken_tool_degrades_to_check(wb, store):
    c = store.open_case_for((monitor.ISSUE_OOS, "ACC-DIGI", "OFFER-013"))
    r = agent.run_agent(store, wb, wb.config.cutoff_hours, case_ids=[c["case_id"]],
                        broken_tools={"read_account_stock"})["results"][0]
    assert r["decision"] != agent.ACTION


# ---- scenarios, comparison, budget, acceptance ---------------------------------------------

def test_main_and_error_scenarios_pass(wb):
    for sc in (scenarios.main_scenario(wb), scenarios.error_scenario(wb)):
        assert all(s["pass"] for s in sc["steps"]), [s["title"] for s in sc["steps"] if not s["pass"]]


def test_agent_beats_fixed_queue(wb):
    c = scenarios.compare(wb, wb)
    assert c["agent_correct"] == c["n"] and c["agent_correct"] > c["fixed_correct"]


def test_budget_needs_manager(wb, store):
    a = budget.analyse(wb, store)
    assert a["attribution_limit"] and all(h["missing"] for h in a["accounts"])
    pid = budget.save_proposal(store, a["proposal"], wb.config.cutoff_hours)
    assert budget.save_proposal(store, a["proposal"], wb.config.cutoff_hours) == pid
    with pytest.raises(cases.CaseError):
        budget.decide_proposal(store, pid, "کارشناس اکالا", True)
    assert budget.decide_proposal(store, pid, budget.MANAGER, False)["status"] == "ردشده"


def _bare_case(st, cid="CASE-T1", status=cases.OPEN):
    st.db.execute("INSERT INTO cases VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                  (cid, "ناموجودی", "ACC-DIGI", "P1", "OFFER-T", None, 1.0, status, "کارشناس دیجی‌کالا",
                   None, "test", "{}"))
    st.db.commit()
    return cid


def _draft(st, cid, action="a", hour=2.0):
    return st.save_draft(cid, hour, agent.ACTION, action, "r", 1.0, [], [], [], "RUN-T")


def test_approving_a_review_case_keeps_it_closable():
    st = cases.CaseStore()
    cid = _bare_case(st, status=cases.REVIEW)
    st.db.execute("INSERT INTO events VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                  ("EV-R", cid, 1.5, cases.EV_RESOLVED, cases.REVIEW, None, "OBS-R", "پایش خودکار", "", "", 0))
    st.approve(_draft(st, cid), "مدیر ایکامرس (x)", 3.0)
    assert st.case(cid)["status"] == cases.REVIEW
    st.close(cid, "مدیر ایکامرس (x)", 4.0)
    assert st.case(cid)["status"] == cases.CLOSED


def test_newer_draft_supersedes_pending_and_closed_case_drafts_cannot_be_approved():
    st = cases.CaseStore()
    cid = _bare_case(st)
    old, new = _draft(st, cid, "old"), _draft(st, cid, "new", 3.0)
    with pytest.raises(cases.CaseError):
        st.approve(old, "مدیر ایکامرس (x)", 4.0)
    assert st.db.execute("SELECT COUNT(*) FROM drafts WHERE approval_status=?", (cases.PENDING,)).fetchone()[0] == 1
    st.db.execute("UPDATE cases SET status=? WHERE case_id=?", (cases.CLOSED, cid))
    with pytest.raises(cases.CaseError):
        st.approve(new, "مدیر ایکامرس (x)", 4.0)
    assert st.case(cid)["status"] == cases.CLOSED and not st.case(cid)["referrals"]


def test_budget_tolerates_missing_realization(wb, store, monkeypatch):
    view = budget.account_month_view(wb)
    for a in view:
        a.update(realization=None, discount_usage=None, media_usage=None)
    monkeypatch.setattr(budget, "account_month_view", lambda _wb: view)
    a = budget.analyse(wb, store)
    assert all("نامشخص" in a["accounts"][0]["evidence"][i] for i in range(3))
    assert a["proposal"]["account_id"] is None
    with pytest.raises(cases.CaseError):
        budget.save_proposal(store, a["proposal"], wb.config.cutoff_hours)


def test_all_18_acceptance_tests_pass():
    from core import acceptance
    res = acceptance.run(DATA)
    assert res["total"] == 18
    assert res["passed"] == 18, [(t["n"], t["actual"]) for t in res["tests"] if not t["pass"]]


# ---- HTTP layer (runs on a machine with fastapi + httpx installed, e.g. via run.sh) ----------

def test_ops_http_flow(tmp_path, monkeypatch):
    pytest.importorskip("fastapi")
    pytest.importorskip("httpx")
    from fastapi.testclient import TestClient

    from api import auth, main, ops
    monkeypatch.setattr(ops, "RUNTIME", tmp_path)
    monkeypatch.setattr(ops, "DB", tmp_path / "cases.db")
    ops._state.pop("store", None)
    auth._fail.clear()
    c = TestClient(main.app)
    assert c.get("/api/ops/counts").status_code == 401                       # no session, no data
    assert c.post("/api/auth/login", json={"email": auth.admin_email(), "password": "x"}).status_code == 401
    assert c.post("/api/auth/login", json={"email": auth.admin_email(), "password": auth.DEFAULT_PASSWORD}).status_code == 200
    counts = c.post("/api/ops/reset").json()["counts"]                      # reset = history + one pipeline run
    assert counts["open"] == 21 and counts["drafts"] == 21
    run = c.post("/api/ops/pipeline/run", json={}).json()
    assert run["stages"][5]["id"] == "agent" and run["stages"][5]["metrics"]["new_drafts"] == 0
    draft = c.get("/api/ops/cases/CASE-007").json()["drafts"][-1]["draft_id"]
    assert c.post("/api/ops/cases/CASE-007/close").status_code == 409        # no resolution evidence
    refs = c.get("/api/ops/counts").json()["referrals"]
    r = c.post(f"/api/ops/drafts/{draft}/approve", json={"actor": "عامل"})     # a body 'actor' is ignored
    assert r.status_code == 200
    assert c.get("/api/ops/cases/CASE-007").json()["drafts"][-1]["decided_by"] == f"مدیر ایکامرس ({auth.admin_email()})"
    assert c.get("/api/ops/counts").json()["referrals"] == refs + 1
    assert all(s["pass"] for s in c.get("/api/ops/scenario/error").json()["steps"])
    assert c.get("/api/ops/scenario/nope").status_code == 404
    c.post("/api/auth/logout")
    assert c.get("/api/ops/counts").status_code == 401
    ops._state.pop("store", None)


def test_brief_sums_what_loses_money_and_counts_what_waits():
    from core import brief
    p = [{"case_id": "C1", "draft_id": "D1", "decision": agent.ACTION, "reason": "مشکل: x",
          "impact": {"toman_per_day": 1_800_000, "kind": "فروش در خطر", "title": "ناموجودی «الف» در اکالا"}},
         {"case_id": "C2", "draft_id": "D2", "decision": agent.ACTION, "reason": "مشکل: y ارتباط: C3",
          "impact": {"toman_per_day": 65_000, "kind": "هزینه‌ی تخفیف اضافه", "title": "تخفیف ۲۵٪ «ب»"}},
         {"case_id": "C3", "draft_id": "D3", "decision": agent.HUMAN, "reason": "z", "impact": None}]
    b = brief.build(p, 3234.0)
    assert b["sized"] == 2 and b["total_toman_per_day"] == 1_865_000 and [t["case_id"] for t in b["top"]] == ["C1", "C2"]
    assert "۱٫۹ میلیون تومان" in b["headline"] and "۳ پیش‌نویس" in b["waiting"] and b["linked_note"]
    assert b["as_of_label"] == "روز ۱۳۵، ساعت ۱۸:۰۰"
    assert brief.build([], 3234.0)["top"] == []


def test_queue_puts_money_losing_problems_first_with_a_stated_estimate():
    st = cases.CaseStore()
    st.replay_history(ingest.load(DATA))
    pipeline.run(st, DATA)
    rows = st.db.execute("SELECT decision, impact, reason FROM drafts WHERE approval_status=? ORDER BY priority DESC",
                         (cases.PENDING,)).fetchall()
    sized = [r for r in rows if r["impact"]]
    assert sized and rows[:len(sized)] == sized                       # every sized problem ranks above the rest
    vals = [json.loads(r["impact"])["toman_per_day"] for r in sized]
    assert vals == sorted(vals, reverse=True)
    assert all("فرض: فروشگاه‌ها سهم برابر دارند" in r["reason"] for r in sized)
