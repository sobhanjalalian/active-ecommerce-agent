"""Operational API logic (plain functions; FastAPI routes in api/main.py are thin wrappers).

State: one workbook (read-only sample) + one SQLite case store at data/runtime/cases.db.
The store is rebuilt from the Excel case history on first start or on /api/ops/reset.
Every external effect (price, budget, order, publish, message) stays a draft or a simulated referral.
"""

from __future__ import annotations

import json
import math
import os
import threading
from pathlib import Path

import numpy as np
import pandas as pd

from core import acceptance, agent, brief, budget, cases, ingest, matching, monitor, pipeline, rules, scenarios
from core.llm import LLMError

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "active_sample.xlsx"
RUNTIME = ROOT / "data" / "runtime"
DB = RUNTIME / "cases.db"
ACCEPTANCE = ROOT / "results" / "acceptance.json"

_lock = threading.RLock()
_state: dict = {}



def clean(x):
    """Make anything JSON-safe (numpy scalars, NaN, pandas NA)."""
    if isinstance(x, dict):
        return {str(k): clean(v) for k, v in x.items()}
    if isinstance(x, (list, tuple, set)):
        return [clean(v) for v in x]
    if isinstance(x, (np.integer,)):
        return int(x)
    if isinstance(x, (np.floating, float)):
        f = float(x)
        return None if math.isnan(f) or math.isinf(f) else f
    if isinstance(x, (np.bool_,)):
        return bool(x)
    if x is pd.NA or x is pd.NaT:
        return None
    return x


def wb():
    if "wb" not in _state:
        _state["wb"] = ingest.load(DATA)
    return _state["wb"]


def cutoff() -> float:
    return float(wb().config.cutoff_hours)


def store(reset: bool = False) -> cases.CaseStore:
    with _lock:
        if reset or "store" not in _state:
            if "store" in _state:
                _state["store"].db.close()
                del _state["store"]
            RUNTIME.mkdir(parents=True, exist_ok=True)
            if reset and DB.exists():
                DB.unlink()
            fresh = not DB.exists()
            st = cases.CaseStore(DB)
            _state["store"] = st
            if fresh:
                st.replay_history(wb())
                run_pipeline(trigger="startup")
        return _state["store"]


def reset() -> dict:
    with _lock:
        st = store(reset=True)
        return {"ok": True, "counts": st.counts(),
                "note": "پایگاه پرونده از سابقه اکسل بازسازی شد و زنجیره پردازش یک بار اجرا شد"}


# ------------------------------------------------------------------ unified account view

def overview(account: str | None = None, month: str | None = None) -> dict:
    w = wb()
    real = rules.realization(w)
    du = rules.discount_budget_usage(w)[["account_id", "month", "discount_budget_toman", "usage"]]
    mu = rules.media_budget_usage(w)[["account_id", "month", "media_budget_toman", "reported_cost_toman", "usage"]]
    x = real.merge(du, on=["account_id", "month"]).merge(mu.rename(columns={"usage": "media_usage"}),
                                                          on=["account_id", "month"])
    months = list(x.sort_values("month_order")["month"].unique())
    if month is None:
        month = x[x["days_elapsed"] > 0].sort_values("month_order")["month"].iloc[-1]
    x = x[x["month"] == month]
    if account:
        x = x[x["account_id"] == account]
    obs = rules.observation_status(w["observations"], w.config)
    latest = obs.sort_values(["observed_hour", "observation_id"]).groupby("offer_id").tail(1)
    with _lock:
        open_cases = store().cases(only_open=True)
    accounts = []
    for _, r in x.iterrows():
        acc = r["account_id"]
        lo = latest[latest["account_id"] == acc]
        fresh_counts = lo["time_status"].value_counts().to_dict()
        avail = lo[lo["time_status"] == rules.FRESH]["availability"].value_counts().to_dict()
        last_obs = float(lo["observed_hour"].max()) if len(lo) else None
        stock = w["stock"][w["stock"]["account_id"] == acc].sort_values("report_hour")
        accounts.append({
            "account_id": acc, "month": month, "brand": "اکتیو", "category": "مایع دستشویی",
            "month_target": r["month_target"], "target_to_date": r["target_to_date"], "sales_to_date": r["sales_to_date"],
            "realization": r["realization_to_date"], "realization_status": r["realization_status"],
            "gap_to_plan": r["gap_to_plan"], "required_daily_rate": r["required_daily_rate"],
            "days_elapsed": r["days_elapsed"], "days_in_month": r["days_in_month"],
            "discount_budget": r["discount_budget_toman"], "discount_spent": r["brand_discount_support_toman"],
            "discount_usage": r["usage"], "media_budget": r["media_budget_toman"],
            "media_spent": r["reported_cost_toman"], "media_usage": r["media_usage"],
            "offers_latest": {"by_time_status": fresh_counts, "fresh_availability": avail, "n": int(len(lo))},
            "stock_units": float(stock.iloc[-1]["available_units"]) if len(stock) else None,
            "stock_hour": float(stock.iloc[-1]["report_hour"]) if len(stock) else None,
            "open_cases": sum(c["account_id"] == acc for c in open_cases),
            "sources": [
                {"name": "فروش روزانه اکانت", "level": "اکانت × محصول × روز", "unit": "عدد (فروش خالص)",
                 "as_of": f"تا پایان روز {w.config.last_sales_day}"},
                {"name": "مشاهده قیمت و موجودی", "level": "عرضه × فروشگاه/لوکیشن", "unit": "تومان / وضعیت",
                 "as_of": f"آخرین مشاهده ساعت {last_obs:g}" if last_obs is not None else "بدون مشاهده",
                 "freshness": f"آستانه تازگی {w.config.max_observation_age_h:g} ساعت"},
                {"name": "موجودی اکانت", "level": "جمع کل اکانت (نه فروشگاه)", "unit": "عدد",
                 "as_of": f"گزارش ساعت {float(stock.iloc[-1]['report_hour']):g}" if len(stock) else "—"},
                {"name": "گزارش اجرای رسانه", "level": "تعهد رسانه", "unit": "تومان / نمایش",
                 "as_of": "گزارش اکانت + شاهد مستقل"},
            ]})
    return clean({"as_of_hour": cutoff(), "cutoff_day": w.config.cutoff_day, "cutoff_hour_of_day": w.config.cutoff_hour_of_day,
                  "month": month, "months": months, "accounts": accounts, "brands": ["اکتیو"],
                  "account_ids": list(cases.OWNERS.keys())})


# ------------------------------------------------------------------ monitoring & cases

def run_monitoring(hour: float | None = None) -> dict:
    with _lock:
        h = cutoff() if hour is None else min(float(hour), cutoff())
        view = monitor.at(wb(), h)
        st = store()
        f = monitor.findings(view)
        res = st.apply_findings(f, h)
        follow = st.follow_up(view, h)
        return clean({"hour": h, "findings": len(f), **res, "follow_up": follow, "counts": st.counts()})


def list_cases(status: str | None = None, account: str | None = None, only_open: bool = False) -> list[dict]:
    with _lock:
        out = store().cases(status=status, only_open=only_open)
    if account:
        out = [c for c in out if c["account_id"] == account]
    return clean(out)


def case_detail(case_id: str) -> dict:
    with _lock:
        st = store()
        c = st.case(case_id)
        c["drafts"] = [st._draft_row(d) for d in st.db.execute(
            "SELECT * FROM drafts WHERE case_id=? ORDER BY hour, draft_id", (case_id,))]
        c["referrals"] = [dict(r) for r in st.db.execute("SELECT * FROM referrals WHERE case_id=?", (case_id,))]
        return clean(c)


def counts() -> dict:
    with _lock:
        st = store()
        by_status = {r[0]: r[1] for r in st.db.execute("SELECT status, COUNT(*) FROM cases GROUP BY status")}
        pending = st.db.execute("SELECT COUNT(*) FROM drafts WHERE approval_status=?", (cases.PENDING,)).fetchone()[0]
        return clean({**st.counts(), "by_status": by_status, "pending": pending})


def referrals() -> list[dict]:
    with _lock:
        return clean([dict(r) for r in store().db.execute("SELECT * FROM referrals ORDER BY referral_id")])


# ------------------------------------------------------------------ agent & approval

def run_agent(case_ids: list[str] | None = None, broken_tools: list[str] | None = None) -> dict:
    """Agent on selected cases only (the full run goes through the pipeline)."""
    with _lock:
        res = agent.run_agent(store(), wb(), cutoff(), case_ids=case_ids, broken_tools=set(broken_tools or []))
        return clean(res)


def llm_status() -> dict:
    """Language-model settings as the panel may show them (never the key) and the latest run's numbers."""
    from core import llm
    s = llm.settings()
    last = None
    with _lock:
        row = store().db.execute("SELECT llm FROM drafts WHERE llm IS NOT NULL ORDER BY draft_id DESC LIMIT 1").fetchone()
        if row:
            last = json.loads(row["llm"])
    return {**s.public(), "last_case": clean(last)}


def ask(question: str, history: list | None = None) -> dict:
    """'Ask the agent': a manager's question answered with the read-only tools. Read-only; changes nothing."""
    from core import llm, llm_agent
    s = llm.settings()
    if not s.enabled:
        raise LLMError("مدل زبانی تنظیم نشده است. در فایل .env مقدارهای LLM_PROVIDER و LLM_API_KEY را بگذارید.")
    hist = [{"role": h["role"], "content": str(h["content"])[:4000]} for h in (history or [])[-8:]
            if isinstance(h, dict) and h.get("role") in ("user", "assistant") and h.get("content")]
    with _lock:
        return clean(llm_agent.ask(question, store(), wb(), cutoff(), llm.Client(s), hist))


def approve(draft_id: str, actor: str, edited_action: str | None = None) -> dict:
    """`actor` comes from the manager's session on the server, never from the browser."""
    with _lock:
        ref = store().approve(draft_id, actor, cutoff(), edited_action=edited_action or None)
        return {"ok": True, "referral_id": ref}


def reject(draft_id: str, actor: str, reason: str = "") -> dict:
    with _lock:
        store().reject(draft_id, actor, cutoff(), reason)
        return {"ok": True}


def close(case_id: str, actor: str) -> dict:
    with _lock:
        store().close(case_id, actor, cutoff())
        return {"ok": True}


def pending_drafts() -> list[dict]:
    with _lock:
        st = store()
        rows = st.db.execute(
            "SELECT d.*, c.issue_type, c.account_id, c.scope_id, c.location, c.owner, c.status AS case_status "
            "FROM drafts d JOIN cases c ON c.case_id = d.case_id WHERE d.approval_status=? AND c.status != ? "
            "ORDER BY d.priority DESC", (cases.PENDING, cases.CLOSED)).fetchall()
        out = []
        for r in rows:
            d = st._draft_row(r)
            for k in ("issue_type", "account_id", "scope_id", "location", "owner", "case_status"):
                d[k] = r[k]
            d.pop("trace", None)
            out.append(d)
        return clean(out)


# ------------------------------------------------------------------ pipeline (agent is a stage)

def run_pipeline(trigger: str = "manual", actor: str = "", broken_tools: list[str] | None = None,
                 fail_stage: str | None = None) -> dict:
    with _lock:
        st = _state["store"] if "store" in _state else store()
        rec = pipeline.run(st, DATA, trigger=trigger, actor=actor, broken_tools=set(broken_tools or []),
                           fail_stage=fail_stage)
        if rec.get("wb") is not None:
            _state["wb"] = rec["wb"]
        rec.pop("wb", None)
        return clean(rec)


def pipeline_runs(limit: int = 20) -> list[dict]:
    with _lock:
        return clean(pipeline.runs(store(), limit))


def last_agent_run() -> dict | None:
    """The agent's current recommendation per case (latest draft of each case) + the latest pipeline run."""
    with _lock:
        st = store()
        runs_ = pipeline.runs(st, 1)
        if not runs_:
            return None
        rows = st.db.execute(
            "SELECT d.*, c.issue_type, c.account_id, c.scope_id FROM drafts d JOIN cases c ON c.case_id=d.case_id "
            "WHERE d.draft_id IN (SELECT MAX(draft_id) FROM drafts GROUP BY case_id) AND c.status != ? "
            "ORDER BY d.priority DESC", (cases.CLOSED,)).fetchall()
        res = []
        for i, r in enumerate(rows, 1):
            d = st._draft_row(r)
            d.update({"issue_type": r["issue_type"], "account_id": r["account_id"], "scope_id": r["scope_id"],
                      "rank": i, "tools": [t["tool"] for t in d["trace"]]})
            res.append(d)
        return clean({"pipeline": runs_[0], "results": res})


# ------------------------------------------------------------------ dashboard

def dashboard(days: int = 14) -> dict:
    w = wb()
    ov = overview()
    sales = w["sales"]
    t = rules.daily_targets(w)
    last = int(w.config.last_sales_day)
    rng = list(range(last - days + 1, last + 1))
    s_day = sales.groupby("day")["net_units"].sum()
    t_day = t.groupby("day")["day_target"].sum()
    series = [{"day": d, "sales": float(s_day.get(d, 0.0)), "target": float(t_day.get(d, 0.0))} for d in rng]
    by_acc = []
    for acc in cases.OWNERS:
        sd = sales[sales["account_id"] == acc].groupby("day")["net_units"].sum()
        by_acc.append({"account_id": acc, "values": [float(sd.get(d, 0.0)) for d in rng]})
    with _lock:
        st = store()
        by_status = {r[0]: r[1] for r in st.db.execute("SELECT status, COUNT(*) FROM cases GROUP BY status")}
        open_by_type = {r[0]: r[1] for r in st.db.execute(
            "SELECT issue_type, COUNT(*) FROM cases WHERE status != ? GROUP BY issue_type", (cases.CLOSED,))}
        open_by_acc = {r[0]: r[1] for r in st.db.execute(
            "SELECT account_id, COUNT(*) FROM cases WHERE status != ? GROUP BY account_id", (cases.CLOSED,))}
        counts_ = st.counts()
        last_run = (pipeline.runs(st, 1) or [None])[0]
    pending = pending_drafts()
    return clean({"overview": ov, "daily": series, "daily_by_account": by_acc, "case_status": by_status,
                  "open_by_type": open_by_type, "open_by_account": open_by_acc, "counts": counts_,
                  "pending": pending[:8], "brief": brief.build(pending, cutoff()), "last_run": last_run})


# ------------------------------------------------------------------ demo, comparison, acceptance

def scenario(name: str) -> dict:
    if name == "main":
        return clean(scenarios.main_scenario(wb()))
    if name == "error":
        return clean(scenarios.error_scenario(wb()))
    raise KeyError(name)


def comparison() -> dict:
    return clean(scenarios.compare(wb(), wb()))


_acceptance_lock = threading.Lock()


def write_json_atomic(path: Path, data) -> None:
    """Write to a temp file next to `path`, then swap it in: readers never see a half-written file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def acceptance_results(rerun: bool = False) -> dict:
    # one rerun at a time (it is slow and rewrites the file); concurrent callers wait and get its result
    with _acceptance_lock:
        if rerun or not ACCEPTANCE.exists():
            res = acceptance.run(DATA)
            write_json_atomic(ACCEPTANCE, res)
            return res
        return json.loads(ACCEPTANCE.read_text(encoding="utf-8"))


# ------------------------------------------------------------------ budget & matching

def budget_view() -> dict:
    with _lock:
        st = store()
        a = budget.analyse(wb(), st)
        return clean({**a, "proposals": budget.proposals(st)})


def budget_draft() -> dict:
    with _lock:
        st = store()
        a = budget.analyse(wb(), st)
        return {"proposal_id": budget.save_proposal(st, a["proposal"], cutoff())}


def budget_decide(proposal_id: str, actor: str, approve_: bool, note: str = "") -> dict:
    with _lock:
        return budget.decide_proposal(store(), proposal_id, actor, approve_, note)


def matching_view(status: str | None = None) -> dict:
    m = matching.match_all(wb())
    summary = m["status"].value_counts().to_dict()
    if status:
        m = m[m["status"] == status]
    return clean({"summary": summary, "rows": m.to_dict(orient="records")})
