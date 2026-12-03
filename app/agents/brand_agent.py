"""Brand agent: reads the day's brand report and tells the manager where Active is behind its rivals and what to do.

Input (read-only tools, every call traced): the brand report of the run's day (app.intelligence.brand_report), its
analysis (app.intelligence.brand_health: every gap with cause and action, strengths, scorecard, plan, Okala stores) and
the manager's earlier decisions on brand recommendations.
Output: recommendations in the approval queue (agent «brand», status PENDING; nothing is executed) and a brief.

What goes to the queue:
  high and medium gaps   one recommendation each (entity: shop:kind:code, or okala:store:<id> for a store)
  low gaps               one recommendation per shop that lists them all («small fixes»), so nothing is lost and the
                         queue stays short
  search words           not queued here: the market agent proposes them on the banners page (listed in the brief)
The same feedback rules as the market agent: a rejected subject waits COOLDOWN_DAYS, an approved one is followed up
for FOLLOW_DAYS with today's state (still there, or gone), one pending item per subject however many runs a day.
"""

from __future__ import annotations

import hashlib
from datetime import datetime, timedelta, timezone

from sqlalchemy.engine import Connection

from app.agents.market_agent import COOLDOWN_DAYS, FOLLOW_DAYS, SEV_PRIORITY, _Trace, ask_llm, decisions
from app.agents.recommendations import APPROVED, EDITED, REJECTED, Recommendation, save
from app.intelligence import brand_health as bh

NAME = "brand"
SITE = bh.SITE


def _entity(f: dict) -> tuple[str, str]:
    if f["factor"] == "store" and f.get("store"):
        return "store", f"okala:{f['store']}"
    if f["factor"] == "data":
        return "brand_data", f"{f['platform']}:data"
    return "brand", ":".join(x for x in (f["platform"], f.get("kind") or "all", f["code"]))


def _rec(f: dict, trace: list, day: str) -> Recommendation:
    et, eid = _entity(f)
    ev = [{"type": "brand_gap", "factor": f["factor"], "factor_fa": bh.FACTOR_FA[f["factor"]], "cause": f["cause"],
           "day": day, **f["evidence"]}]
    return Recommendation(NAME, et, eid, f["detail"], f["severity"], SEV_PRIORITY[f["severity"]], ev,
                          "daily web scraping (market_checks brands)", 1.0 if f["factor"] == "data" else 0.85, "FRESH",
                          f["action"], f["impact"], None, "LIVE", _key(f["key"]), list(trace))


def _key(k: str) -> str:
    """The evidence key: the numbers that make a finding new; long ones (sentences) are hashed to fit dedup_key."""
    return k if len(k) <= 60 else "h" + hashlib.sha1(k.encode()).hexdigest()[:16]


def _small(p: str, fs: list[dict], trace: list, day: str) -> Recommendation:
    site = SITE.get(p, p)
    key = hashlib.sha1("|".join(sorted(f["id"] for f in fs)).encode()).hexdigest()[:16]
    lines = [f"{f['title']}: {f['action']}" for f in fs]
    ev = [{"type": "brand_small", "cause": "چند کمبود کوچک که هر کدام به‌تنهایی تصمیم بزرگی نمی‌خواهد.", "day": day,
           "items": [{"id": f["id"], "factor": f["factor"], "detail": f["detail"], "action": f["action"]} for f in fs]}]
    by = {}
    for f in fs:
        by[bh.FACTOR_FA[f["factor"]]] = by.get(bh.FACTOR_FA[f["factor"]], 0) + 1
    return Recommendation(NAME, "brand_small", f"{p}:small",
                          f"{site}: {len(fs)} کمبود کوچک (" + "، ".join(f"{k} {v}" for k, v in by.items()) + ").",
                          "low", SEV_PRIORITY["low"], ev, "daily web scraping (market_checks brands)", 0.85, "FRESH",
                          "این کارها به مسئول فروش " + site + " سپرده شود:\n" + "\n".join(f"- {x}" for x in lines[:25])
                          + ("\n- …" if len(lines) > 25 else ""),
                          "رفع کمبودهای کوچک پیش از آن‌که بزرگ شوند", None, "LIVE", key, list(trace))


def recommendations_of(analysis: dict, trace: list) -> list[Recommendation]:
    out, small = [], {}
    for f in analysis["findings"]:
        if not f.get("queue", True):
            continue
        if f["severity"] == "low" and f["factor"] != "store":
            small.setdefault(f["platform"], []).append(f)
            continue
        out.append(_rec(f, trace, analysis["day"]))
    for p, fs in small.items():
        out.append(_small(p, fs, trace, analysis["day"]))
    return out


def followups(analysis: dict, decided: dict, now: datetime) -> list[dict]:
    current = {}
    for f in analysis["findings"]:
        current[_entity(f)] = f
    out = []
    for (et, eid), d in decided.items():
        if d["approval_status"] == REJECTED or now - d["decided_at"] > timedelta(days=FOLLOW_DAYS):
            continue
        if et == "brand_small":
            p = eid.split(":")[0]
            n = sum(1 for f in analysis["findings"] if f["platform"] == p and f["severity"] == "low" and f.get("queue", True))
            today = f"{SITE.get(p, p)}: امروز {n} کمبود کوچک دیده شد."
        else:
            f = current.get((et, eid))
            today = f"هنوز هست: {f['detail']}" if f else "امروز این مشکل دیده نشد."
        out.append({"recommendation_id": d["recommendation_id"], "entity": f"{et}:{eid}", "decided_at": d["decided_at"].isoformat(),
                    "action": d.get("final_action") or d["suggested_action"], "note": d.get("decision_note"), "today": today,
                    "solved": today == "امروز این مشکل دیده نشد."})
    return out


def run(conn: Connection, report: dict, run_doc: dict | None = None, *, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    tr = _Trace()
    tr("read_brand_report", lambda: report, day=report["date"])
    analysis = tr("analyse_brands", lambda: bh.analyse(report), day=report["date"])
    decided = tr("read_decisions", lambda: decisions(conn, now, NAME), days=max(COOLDOWN_DAYS, FOLLOW_DAYS))
    recs = recommendations_of(analysis, tr.calls)
    created, unchanged, suppressed = [], [], []
    for r in recs:
        d = decided.get((r.entity_type, r.entity_id))
        if d and d["approval_status"] == REJECTED and now - d["decided_at"] <= timedelta(days=COOLDOWN_DAYS):
            suppressed.append({"entity": f"{r.entity_type}:{r.entity_id}", "why": "rejected", "decided_at": d["decided_at"].isoformat()})
            continue
        if d and d["approval_status"] in (APPROVED, EDITED) and r.entity_type != "brand_data":
            suppressed.append({"entity": f"{r.entity_type}:{r.entity_id}", "why": "approved", "decided_at": d["decided_at"].isoformat()})
            continue
        rid, new = save(conn, r)
        (created if new else unchanged).append({"recommendation_id": rid, "entity_type": r.entity_type,
                                                "severity": r.severity, "finding": r.finding})
    c = analysis["counts"]
    head = [f"{c['high'] + c['medium'] + c['low']} کمبود نسبت به رقبا ({c['high']} مهم، {c['medium']} متوسط، {c['low']} کوچک)",
            f"در کارنامه اکتیو در {analysis['ahead']} مورد جلوتر و در {analysis['behind']} مورد عقب‌تر از رقیب است"]
    if created:
        head.append(f"{len(created)} مورد تازه برای تصمیم شما")
    elif unchanged:
        head.append(f"مورد تازه‌ای نیست؛ {len(unchanged)} مورد قبلی هنوز منتظر تصمیم شماست")
    else:
        head.append("مورد تازه‌ای برای تصمیم نیست")
    if analysis["plan"]:
        head.append(f"مهم‌ترین کار: {analysis['plan'][0]['title']}")
    fol = followups(analysis, decided, now)
    brief = {"agent": NAME, "day": report["date"], "previous": report.get("previous"), "run_id": (run_doc or {}).get("run_id"),
             "at": now.isoformat(), "headline": "؛ ".join(head) + ".", "created": created, "unchanged": len(unchanged),
             "suppressed": suppressed, "followups": fol, "tool_calls": tr.calls, "llm": None, **analysis}
    brief["llm"] = ask_llm(_facts(brief),
                           "تو دستیار مدیر فروش و بازاریابی برند اکتیو هستی. فقط از روی فهرست واقعیت‌هایی که می‌آید، "
                           "در حداکثر 6 جمله‌ی فارسی بسیار ساده بگو اکتیو کجا از رقبا عقب است و اول کدام کارها را بکنیم تا جلو بزنیم. "
                           "هیچ عدد، نام یا ادعایی اضافه نکن که در فهرست نیست. عددها را با رقم انگلیسی بنویس.")
    return brief


def _facts(brief: dict) -> str:
    lines = [brief["headline"]] + [f"{p['title']}: {'؛ '.join(p['where'][:2])}" for p in brief["plan"]] \
        + [f["detail"] for f in brief["findings"] if f["severity"] != "low"][:15] + brief["strengths"][:5]
    return "\n".join(f"- {x}" for x in lines if x)
