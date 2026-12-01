"""Processing pipeline: ingest -> quality checks -> rules -> monitoring -> cases -> agent -> manager approval queue.

Every run is recorded (stage status, duration, counts, notes) in the `pipeline_runs` table of the case store.
The agent is a stage of the pipeline: it runs on the cases that the earlier stages produced and only writes
drafts. The last stage never acts: it stops at "waiting for the manager".
A failing stage stops the run; later stages are marked skipped. Re-running on the same data is a no-op
for cases, evidence and drafts (idempotent).
"""

from __future__ import annotations

import hashlib
import json
import time
import uuid
from pathlib import Path

from . import agent, ingest, monitor, rules
from .cases import PENDING, CaseStore

STAGES = [
    ("ingest", "ورود داده", "Ingest"),
    ("quality", "کنترل کیفیت داده", "Data quality"),
    ("rules", "محاسبه قواعد", "Business rules"),
    ("monitor", "پایش و یافته‌ها", "Monitoring"),
    ("cases", "به‌روزرسانی پرونده‌ها", "Case update"),
    ("agent", "عامل اولویت‌بندی", "Prioritisation agent"),
    ("approval", "صف تأیید مدیر", "Manager approval queue"),
]

SCHEMA = """CREATE TABLE IF NOT EXISTS pipeline_runs (
  run_id TEXT PRIMARY KEY, started REAL, finished REAL, trigger TEXT, actor TEXT, as_of REAL,
  status TEXT, data_hash TEXT, stages TEXT, agent_run_id TEXT)"""


class StageFailed(Exception):
    pass


def _hash(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()[:16]


def run(store: CaseStore, data_path: Path, *, trigger: str = "manual", actor: str = "",
        broken_tools: set[str] | None = None, fail_stage: str | None = None) -> dict:
    """Run all stages. `fail_stage` simulates a stage failure (for the error demo and tests)."""
    store.db.execute(SCHEMA)
    run_id = "PIPE-" + uuid.uuid4().hex[:8]
    started = time.time()
    stages = [{"id": s, "fa": fa, "en": en, "status": "pending", "ms": None, "metrics": {}, "notes": []}
              for s, fa, en in STAGES]
    ctx: dict = {}
    status = "ok"

    def stage(i):
        return stages[i]

    steps = [_ingest, _quality, _rules, _monitor, _cases, _agent, _approval]
    for i, fn in enumerate(steps):
        st = stage(i)
        st["status"] = "running"
        t0 = time.perf_counter()
        try:
            if fail_stage == st["id"]:
                raise StageFailed("simulated")
            fn(st, ctx, store=store, data_path=data_path, broken_tools=broken_tools)
            if st["status"] == "running":
                st["status"] = "ok"
        except Exception as e:                 # stop here; never pretend later stages ran
            st["status"] = "failed"
            msg = "خطای شبیه‌سازی‌شده در این مرحله" if isinstance(e, StageFailed) else f"{type(e).__name__}: {e}"
            msg_en = "Simulated failure at this stage" if isinstance(e, StageFailed) else f"{type(e).__name__}: {e}"
            st["notes"].append({"fa": msg, "en": msg_en})
            status = "failed"
            for later in stages[i + 1:]:
                later["status"] = "skipped"
            st["ms"] = round((time.perf_counter() - t0) * 1000, 1)
            break
        st["ms"] = round((time.perf_counter() - t0) * 1000, 1)

    if status == "ok" and stages[-1]["status"] == "waiting":
        status = "waiting_approval"
    rec = {"run_id": run_id, "started": started, "finished": time.time(), "trigger": trigger, "actor": actor,
           "as_of": ctx.get("as_of"), "status": status, "data_hash": ctx.get("hash"), "stages": stages,
           "agent_run_id": ctx.get("agent_run", {}).get("run_id")}
    store.db.execute("INSERT INTO pipeline_runs VALUES (?,?,?,?,?,?,?,?,?,?)",
                     (run_id, started, rec["finished"], trigger, actor, rec["as_of"], status, rec["data_hash"],
                      json.dumps(stages, ensure_ascii=False, default=str), rec["agent_run_id"]))
    store.db.commit()
    rec["agent_run"] = ctx.get("agent_run")
    rec["wb"] = ctx.get("wb")
    return rec


def runs(store: CaseStore, limit: int = 20) -> list[dict]:
    store.db.execute(SCHEMA)
    out = []
    for r in store.db.execute("SELECT * FROM pipeline_runs ORDER BY started DESC LIMIT ?", (limit,)):
        d = dict(r)
        d["stages"] = json.loads(d["stages"])
        out.append(d)
    return out


# ------------------------------------------------------------------ stages

def _ingest(st, ctx, *, data_path, **_):
    wb = ingest.load(data_path)
    ctx["wb"], ctx["hash"], ctx["as_of"] = wb, _hash(data_path), float(wb.config.cutoff_hours)
    st["metrics"] = {"tables": len(ingest.SHEETS) - 2, "sales_rows": int(len(wb["sales"])),
                     "observations": int(len(wb["observations"])), "evidence_visible": int(len(wb["evidence"])),
                     "rejected_rows": int(len(wb.rejected))}
    st["notes"] = [{"fa": f"مقطع: روز {wb.config.cutoff_day}، ساعت {wb.config.cutoff_hour_of_day:g}",
                    "en": f"Cut-off: day {wb.config.cutoff_day}, {wb.config.cutoff_hour_of_day:g}:00"},
                   {"fa": "شیت «ورودی آزمون» قرنطینه و شیت «مرجع محاسبات» جدا ماند",
                    "en": "The test-input sheet stays quarantined; the calculation-reference sheet stays separate"}]


def _quality(st, ctx, **_):
    wb = ctx["wb"]
    obs = rules.observation_status(wb["observations"], wb.config)
    latest = obs.sort_values(["observed_hour", "observation_id"]).groupby("offer_id").tail(1)
    ts = latest["time_status"].value_counts().to_dict()
    unknown_disc = int((obs["discount_status"] == rules.UNKNOWN).sum()) if "discount_status" in obs else 0
    st["metrics"] = {"offers_latest": int(len(latest)), "fresh": int(ts.get(rules.FRESH, 0)),
                     "stale": int(ts.get(rules.STALE, 0)), "fetch_error": int(ts.get(rules.FETCH_ERROR, 0)),
                     "discount_unknown": unknown_disc, "rejected_rows": int(len(wb.rejected))}
    if ts.get(rules.STALE, 0) or ts.get(rules.FETCH_ERROR, 0):
        st["status"] = "warning"
        st["notes"].append({"fa": "بخشی از آخرین مشاهده‌ها کهنه یا خطادار است؛ روی آن‌ها اقدام قطعی پیشنهاد نمی‌شود", "en": "Some latest observations are stale or failed to fetch; no firm action is proposed on them"})


def _rules(st, ctx, **_):
    wb = ctx["wb"]
    r = rules.realization(wb)
    cur = r[r["days_elapsed"] > 0]
    cur = cur[cur["month_order"] == cur["month_order"].max()]
    d = rules.discount_checks(wb)
    st["metrics"] = {"month": str(cur["month"].iloc[0]),
                     "realization": {a: round(float(v), 4) for a, v in zip(cur["account_id"], cur["realization_to_date"])},
                     "discount_checks": int(len(d)), "discount_breaches": int(d["breach"].fillna(False).astype(bool).sum())}


def _monitor(st, ctx, **_):
    f = monitor.findings(ctx["wb"])
    ctx["findings"] = f
    by = {}
    for x in f:
        by[x.issue_type] = by.get(x.issue_type, 0) + 1
    st["metrics"] = {"findings": len(f), "by_type": by}


def _cases(st, ctx, *, store, **_):
    res = store.apply_findings(ctx["findings"], ctx["as_of"])
    fu = store.follow_up(ctx["wb"], ctx["as_of"])
    st["metrics"] = {"created": len(res["created"]), "evidence_attached": len(res["attached"]),
                     "unchanged": len(res["unchanged"]), "follow_up_events": len(fu), **store.counts()}


def _agent(st, ctx, *, store, broken_tools=None, **_):
    run_ = agent.run_agent(store, ctx["wb"], ctx["as_of"], broken_tools=set(broken_tools or []))
    ctx["agent_run"] = run_
    dec = {}
    for r in run_["results"]:
        dec[r["decision"]] = dec.get(r["decision"], 0) + 1
    st["metrics"] = {"cases_reviewed": len(run_["results"]), "new_drafts": sum(not r["reused_draft"] for r in run_["results"]),
                     "reused_drafts": sum(r["reused_draft"] for r in run_["results"]), "decisions": dec,
                     "tool_calls": run_["tool_calls"], "llm_tokens": run_["llm_tokens"], "agent_ms": run_["elapsed_ms"]}
    m = run_.get("llm") or {}
    if m.get("enabled"):
        st["metrics"].update({"model_reviewed": m["reviewed"], "model_drafts": m["used"],
                              "model_overruled": m["overruled"], "model_errors": m["errors"]})
        if m["errors"]:
            st["notes"].append({"fa": f"مدل زبانی برای {m['errors']} پرونده جواب نداد؛ پیش‌نویس قاعده‌ای جایش ماند.",
                                "en": f"Language model failed on {m['errors']} cases; rule drafts kept."})
    if broken_tools:
        st["status"] = "warning"
        st["notes"].append({"fa": "ابزارهای از کار افتاده: " + "، ".join(sorted(broken_tools)), "en": "Unavailable tools: " + ", ".join(sorted(broken_tools))})


def _approval(st, ctx, *, store, **_):
    n = store.db.execute("SELECT COUNT(*) FROM drafts WHERE approval_status=?", (PENDING,)).fetchone()[0]
    st["metrics"] = {"pending": int(n)}
    st["status"] = "waiting" if n else "ok"
    st["notes"].append({"fa": "هیچ اقدامی بدون تأیید مدیر انجام نمی‌شود؛ تأیید فقط ارجاع داخلی شبیه‌سازی‌شده می‌سازد", "en": "Nothing happens without the manager's approval; approval only creates a simulated internal referral"})
