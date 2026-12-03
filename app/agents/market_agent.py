"""Market agent: reads one run of the daily web scraping and tells the manager what needs a decision.

Input (read-only tools, every call traced): the day's comparison report (app.intelligence.daily_compare), the run's
record (scrape_runs: outcomes and issues) and the manager's earlier decisions on market recommendations.
Output: recommendations in the same approval queue as the other agents (status PENDING; nothing is executed), and a
short brief for the run (stored on the run and in market_checks/<day>/brief.json).

What becomes a recommendation (fixed rules; every number comes from the report, never from a language model):
  banner        Active's banners seen the day before are gone · a direct rival has a new banner
  banner_share  a direct rival's view share rose by SHARE_MOVE points or more
  featured      a rival took Digikala's «featured brand» row of a category or search
  keyword       Active's first product dropped MOVE places or more · Active is not in the results at all
  keyword_buy   a free word where Active is low (ask its price) · a word a rival bought
  data_issue    a collection problem the run could not fix by itself (severity medium or high)

Feedback from the manager's decisions:
  rejected within COOLDOWN_DAYS -> the same subject is not proposed again (counted as «suppressed»)
  approved within FOLLOW_DAYS   -> not proposed again; instead the brief follows it up with today's numbers
A pending recommendation on the same subject is replaced (SUPERSEDED) by the newer evidence, so the queue holds at
most one item per subject however many runs a day there are.

Optional: with a language model configured (LLM_PROVIDER, and MARKET_AGENT_LLM not «off»), the brief also gets a
short summary written by the model from the brief's own facts; it is dropped if it contains a number that is not in
those facts.
"""

from __future__ import annotations

import json
import re
import time
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.engine import Connection

from app.agents.recommendations import APPROVED, EDITED, REJECTED, Recommendation, save
from app.db import as_utc, recommendations
from app.intelligence import brand_market as bm

NAME = "market"
OWN = "اکتیو"
SITE = {"okala": "اکالا", "digikala": "دیجی‌کالا", "snappmarket": "اسنپ‌مارکت", "active": "سایت اکتیو", "all": "همه‌ی سایت‌ها"}
PAGE = {"home": "صفحه‌ی اصلی", "store": "صفحه‌ی فروشگاه", "search": "صفحه‌ی جست‌وجو"}
TYPE = {"slider_a": "بنر A", "slider_b": "بنر B", "slider_c": "بنر C", "carousel": "ردیف برندها",
        "store_banner": "بنر صفحه‌ی فروشگاه", "keyword": "کلمه‌ی جست‌وجو", "other": "جای دیگر"}
MOVE = 3
SHARE_MOVE = 10
TOP = 10
COOLDOWN_DAYS = 7
FOLLOW_DAYS = 14
SEV_PRIORITY = {"high": 3.0, "medium": 2.0, "low": 1.0}


def _rivals() -> set[str]:
    return {c for c, _ in bm.BRANDS} - {OWN}


def _where(b: dict) -> str:
    return f"{TYPE.get(b.get('placement_type'), b.get('placement_type'))} در {PAGE.get(b.get('page'), b.get('page'))}"


def _week(day: str) -> str:
    y, w, _ = datetime.fromisoformat(day).isocalendar()
    return f"{y}-W{w:02d}"


class _Trace:
    def __init__(self):
        self.calls: list[dict] = []

    def __call__(self, tool: str, fn, **args):
        t0 = time.perf_counter()
        out = fn()
        self.calls.append({"tool": tool, "args": {k: str(v) for k, v in args.items()},
                           "ms": round((time.perf_counter() - t0) * 1000, 2)})
        return out


# ---------------------------------------------------------------- the manager's earlier decisions
def decisions(conn: Connection, now: datetime, agent: str = NAME) -> dict[tuple[str, str], dict]:
    """Latest decision per (entity_type, entity_id) of this agent within FOLLOW_DAYS."""
    since = now - timedelta(days=max(COOLDOWN_DAYS, FOLLOW_DAYS))
    q = (select(recommendations).where(recommendations.c.agent == agent,
                                       recommendations.c.approval_status.in_((APPROVED, EDITED, REJECTED)))
         .order_by(recommendations.c.decided_at.desc()))
    out: dict[tuple[str, str], dict] = {}
    for r in conn.execute(q).mappings():
        at = as_utc(r["decided_at"])
        if at is None or at < since:
            continue
        out.setdefault((r["entity_type"], r["entity_id"]), {**dict(r), "decided_at": at})
    return out


# ---------------------------------------------------------------- findings
def _rec(entity_type, entity_id, finding, severity, evidence, action, key, *, impact=None, risk=None,
         confidence=0.9, freshness="FRESH", source="daily web scraping (market_checks)", trace=None) -> Recommendation:
    return Recommendation(NAME, entity_type, entity_id, finding, severity, SEV_PRIORITY[severity], evidence, source,
                          confidence, freshness, action, impact, risk, "LIVE", key, list(trace or []))


def findings(report: dict, run: dict | None, trace: list | None = None) -> list[Recommendation]:
    day = report["date"]
    rivals = _rivals()
    out: list[Recommendation] = []
    for p, x in (report.get("banners") or {}).items():
        site = SITE.get(p, p)
        if x.get("status") != "ok" or not x.get("compared"):
            continue
        own = x.get("own") or {}
        if own.get("banners_before") and not own.get("banners"):
            out.append(_rec("banner", f"{p}:{OWN}",
                            f"{site}: بنرهای اکتیو که روز قبل دیده می‌شدند ({own['banners_before']} بنر) امروز دیده نشدند.",
                            "high", [{"type": "banners", "platform": p, "day": day, "before": own["banners_before"], "now": 0,
                                      "gone": x.get("gone", [])[:10]}],
                            f"از مسئول تبلیغات {site} بپرسید قرارداد بنر اکتیو تمام شده یا بنر جابه‌جا شده است. "
                            "اگر قرارداد هنوز برقرار است، نبودن بنر گزارش شود.",
                            f"gone:{day}", impact="برگرداندن دیده‌شدن اکتیو در صفحه‌ی اصلی", risk="کم", trace=trace))
        by_adv: dict[str, list[dict]] = {}
        for b in x.get("new") or []:
            if b.get("advertiser") and b["advertiser"] in rivals:
                by_adv.setdefault(b["advertiser"], []).append(b)
        for adv, bans in by_adv.items():
            sure = all(b.get("brand_source") != "label, unsure" for b in bans)
            where = "، ".join(dict.fromkeys(_where(b) for b in bans))
            out.append(_rec("banner", f"{p}:{adv}",
                            f"{site}: {adv} امروز {len(bans)} بنر تازه دارد ({where}).",
                            "medium", [{"type": "banners", "platform": p, "day": day, "advertiser": adv,
                                        "banners": [{k: b.get(k) for k in ("title", "placement_type", "page", "end", "seen", "loads")}
                                                    for b in bans]}],
                            f"قیمت همین جایگاه ({where}) از {site} پرسیده شود تا تصمیم بگیرید اکتیو هم در آن بنر داشته باشد یا نه.",
                            "new:" + ",".join(sorted(b.get("key") or b.get("title") or "" for b in bans)),
                            impact="هم‌پا ماندن با رقیب در دیده‌شدن", risk="هزینه‌ی بنر", confidence=0.9 if sure else 0.6,
                            trace=trace))
        for r in x.get("brands") or []:
            if r.get("own") or r.get("brand") not in rivals or r.get("brand") in by_adv:
                continue
            if r.get("share_before") is not None and r.get("share") is not None and r["share"] - r["share_before"] >= SHARE_MOVE:
                out.append(_rec("banner_share", f"{p}:{r['brand']}",
                                f"{site}: سهم دیده‌شدن بنرهای {r['brand']} از {r['share_before']}% به {r['share']}% رسید.",
                                "medium", [{"type": "banner_share", "platform": p, "day": day, "brand": r["brand"],
                                            "before": r["share_before"], "now": r["share"]}],
                                f"بنرهای {r['brand']} در {site} دیده شوند و اگر لازم است برای اکتیو جایگاه هم‌اندازه قیمت گرفته شود.",
                                f"share:{day}", trace=trace))
        for s in x.get("sponsored") or []:
            if s.get("changed") and s.get("brand") and s["brand"] != OWN:
                page = s["page"]
                where = f"جست‌وجوی «{page[7:]}»" if page.startswith("search:") else f"دسته‌ی {page[9:]}"
                out.append(_rec("featured", f"{p}:{page}",
                                f"{site}: ردیف «برند ویژه»ی {where} از «{s.get('before') or 'هیچ‌کس'}» به «{s['brand']}» رسید.",
                                "medium", [{"type": "featured", "platform": p, "day": day, **s}],
                                f"قیمت ردیف «برند ویژه»ی {where} از {site} پرسیده شود.",
                                f"{s.get('before')}->{s['brand']}", trace=trace))
    for p, x in (report.get("keywords") or {}).items():
        site = SITE.get(p, p)
        for r in x.get("rows") or []:
            kw, now, bef = r["keyword"], r["now"], r.get("before")
            if not now.get("results"):
                continue
            ev = [{"type": "keyword", "platform": p, "day": day, "keyword": kw, "now": now.get("own_best"),
                   "before": (bef or {}).get("own_best"), "leader": now.get("leader"), "sponsored": now.get("sponsored"),
                   "above": now.get("above", [])[:6], "results": now.get("results")}]
            if now.get("own_best") is None:
                out.append(_rec("keyword", f"{p}:{kw}",
                                f"{site}، جست‌وجوی «{kw}»: در {now['results']} نتیجه‌ی اول هیچ محصول اکتیوی نیست"
                                + (f" (نفر اول: {now['leader']})." if now.get("leader") else "."),
                                "high" if bef and bef.get("own_best") is not None else "medium", ev,
                                f"بررسی شود کالای اکتیو در {site} موجود است و عنوانش کلمه‌ی «{kw}» را دارد؛ "
                                f"اگر این کلمه برای اکتیو مهم است، قیمت خرید آن از {site} پرسیده شود.",
                                f"absent:{_week(day)}", trace=trace))
                continue
            if r.get("move") is not None and r["move"] <= -MOVE:
                out.append(_rec("keyword", f"{p}:{kw}",
                                f"{site}، جست‌وجوی «{kw}»: اولین محصول اکتیو از جایگاه {bef['own_best']} به {now['own_best']} پایین رفت"
                                + (f"؛ بالاتر از اکتیو: {'، '.join(now['above'][:4])}." if now.get("above") else "."),
                                "high" if now["own_best"] > TOP else "medium", ev,
                                f"علت بررسی شود: موجودی، قیمت یا تبلیغ رقیب. اگر «{kw}» برای اکتیو مهم است، قیمت خرید کلمه از {site} پرسیده شود.",
                                f"{bef['own_best']}->{now['own_best']}:{day}", trace=trace))
            opp = r.get("opportunity")
            if opp == "free_and_weak":
                out.append(_rec("keyword_buy", f"{p}:{kw}",
                                f"{site}، کلمه‌ی «{kw}»: هیچ برندی آن را نخریده و اولین محصول اکتیو در جایگاه {now['own_best']} است.",
                                "low", ev,
                                f"قیمت خرید کلمه‌ی «{kw}» از {site} پرسیده شود؛ با خریدن آن، محصول اکتیو بالای نتیجه‌ها می‌آید.",
                                f"free_and_weak:{_week(day)}", impact="آمدن اکتیو به بالای نتیجه‌های این کلمه",
                                risk="هزینه‌ی کلمه؛ قیمت آن در سایت عمومی نیست", trace=trace))
            elif opp == "rival_sponsor" and (not bef or bef.get("sponsored") != now.get("sponsored")):
                out.append(_rec("keyword_buy", f"{p}:{kw}",
                                f"{site}، کلمه‌ی «{kw}»: {now['sponsored']} این کلمه را خریده است؛ اولین محصول اکتیو در جایگاه {now['own_best']}.",
                                "medium", ev,
                                f"قیمت همین کلمه از {site} پرسیده شود و با اهمیت «{kw}» برای اکتیو سنجیده شود.",
                                f"rival:{now.get('sponsored')}", risk="هزینه‌ی کلمه", trace=trace))
    for i in (run or {}).get("issues") or []:
        if i.get("resolved") or i.get("severity") not in ("high", "medium"):
            continue
        site = SITE.get(i["platform"], i["platform"])
        out.append(_rec("data_issue", f"{i['platform']}:{i['part']}:{i['code']}",
                        f"مشکل جمع‌آوری — {i['title']}. {i['detail']}",
                        i["severity"], [{"type": "scrape_issue", "run_id": (run or {}).get("run_id"), **i}],
                        i["fix"], f"{i['code']}:{day}", source=f"scrape_runs {(run or {}).get('run_id')}",
                        confidence=1.0, freshness="FRESH", risk=f"تا حل نشود، عددهای {site} قدیمی‌اند", trace=trace))
    return out


# ---------------------------------------------------------------- follow-up of approved items
def _now_of(report: dict, entity_type: str, entity_id: str) -> str | None:
    p, _, rest = entity_id.partition(":")
    site = SITE.get(p, p)
    if entity_type in ("keyword", "keyword_buy"):
        row = next((r for r in ((report.get("keywords") or {}).get(p) or {}).get("rows", []) if r["keyword"] == rest), None)
        if not row:
            return None
        best = row["now"].get("own_best")
        return f"{site}، «{rest}»: امروز اکتیو " + (f"در جایگاه {best} است" if best else "در نتیجه‌ها نیست") + \
            (f"؛ کلمه را {row['now']['sponsored']} خریده است." if row["now"].get("sponsored") else ".")
    if entity_type in ("banner", "banner_share"):
        x = (report.get("banners") or {}).get(p) or {}
        if x.get("status") != "ok":
            return None
        r = next((b for b in x.get("brands") or [] if b["brand"] == rest), None)
        n = (r or {}).get("banners", 0)
        return f"{site}: امروز {rest} {n} بنر دارد" + (f" ({r['share']}% از دیده‌شدن بنرها)." if r else ".")
    return None


def followups(report: dict, decided: dict[tuple[str, str], dict], now: datetime) -> list[dict]:
    out = []
    for (et, eid), d in decided.items():
        if d["approval_status"] == REJECTED or now - d["decided_at"] > timedelta(days=FOLLOW_DAYS):
            continue
        today = _now_of(report, et, eid)
        out.append({"recommendation_id": d["recommendation_id"], "entity": f"{et}:{eid}",
                    "decided_at": d["decided_at"].isoformat(), "action": d.get("final_action") or d["suggested_action"],
                    "note": d.get("decision_note"), "today": today})
    return out


# ---------------------------------------------------------------- the run
def run(conn: Connection, report: dict, run_doc: dict | None, *, now: datetime | None = None) -> dict:
    """Store the recommendations of one run; return the brief (also what the panel shows)."""
    now = now or datetime.now(timezone.utc)
    tr = _Trace()
    tr("read_daily_report", lambda: report, day=report["date"])
    tr("read_run", lambda: run_doc, run_id=(run_doc or {}).get("run_id"))
    decided = tr("read_decisions", lambda: decisions(conn, now), days=max(COOLDOWN_DAYS, FOLLOW_DAYS))
    recs = findings(report, run_doc, tr.calls)
    created, unchanged, suppressed = [], [], []
    for r in recs:
        d = decided.get((r.entity_type, r.entity_id))
        if d and d["approval_status"] == REJECTED and now - d["decided_at"] <= timedelta(days=COOLDOWN_DAYS):
            suppressed.append({"entity": f"{r.entity_type}:{r.entity_id}", "why": "rejected", "decided_at": d["decided_at"].isoformat()})
            continue
        if d and d["approval_status"] in (APPROVED, EDITED) and r.entity_type != "data_issue":
            suppressed.append({"entity": f"{r.entity_type}:{r.entity_id}", "why": "approved", "decided_at": d["decided_at"].isoformat()})
            continue
        rid, new = save(conn, r)
        (created if new else unchanged).append({"recommendation_id": rid, "entity_type": r.entity_type,
                                                "severity": r.severity, "finding": r.finding})
    issues = (run_doc or {}).get("issues") or []
    good = [i["text"] for i in report.get("insights") or [] if i.get("tone") == "good"]
    fol = followups(report, decided, now)
    open_issues = [i for i in issues if not i.get("resolved")]
    fixed = [i for i in issues if i.get("resolved")]
    head = []
    if created:
        hi = sum(1 for c in created if c["severity"] == "high")
        head.append(f"{len(created)} مورد تازه برای تصمیم شما" + (f" ({hi} مورد مهم)" if hi else ""))
    else:
        head.append("مورد تازه‌ای برای تصمیم نیست")
    if open_issues:
        head.append(f"{len(open_issues)} مشکل جمع‌آوری حل‌نشده")
    if fixed:
        head.append(f"{len(fixed)} مشکل را خود سامانه با تلاش دوباره حل کرد")
    brief = {
        "agent": NAME, "day": report["date"], "run_id": (run_doc or {}).get("run_id"), "at": now.isoformat(),
        "run_status": (run_doc or {}).get("status"), "headline": "؛ ".join(head) + ".",
        "created": created, "unchanged": len(unchanged), "suppressed": suppressed, "good": good[:6],
        "issues_open": open_issues, "issues_fixed": fixed, "followups": fol, "kpi": report.get("kpi"),
        "tool_calls": tr.calls, "llm": None,
    }
    brief["llm"] = _polish(brief)
    return brief


# ---------------------------------------------------------------- optional wording by a language model
_NUM = re.compile(r"\d+(?:[.,]\d+)?")


def _facts(brief: dict) -> str:
    lines = [brief["headline"]] + [c["finding"] for c in brief["created"]] + brief["good"] \
        + [f"{i['title']}. {i['fix']}" for i in brief["issues_open"]] + [f["today"] for f in brief["followups"] if f.get("today")]
    return "\n".join(f"- {x}" for x in lines if x)


def _polish(brief: dict) -> dict | None:
    return ask_llm(_facts(brief), "تو دستیار مدیر بازاریابی برند اکتیو هستی. فقط از روی فهرست واقعیت‌هایی که می‌آید، یک خلاصه‌ی کوتاه "
                   "(حداکثر 5 جمله) به فارسی بسیار ساده برای مدیر بنویس: اول چیزهایی که تصمیم می‌خواهند. هیچ عدد، نام یا ادعایی "
                   "اضافه نکن که در فهرست نیست. عددها را با رقم انگلیسی بنویس.")


def ask_llm(facts: str, system: str, max_tokens: int = 600) -> dict | None:
    """Optional wording by the configured language model; None when off. Dropped if it brings a number not in the facts."""
    import os
    if os.environ.get("MARKET_AGENT_LLM", "on").lower() in ("off", "0", "false"):
        return None
    try:
        from core import llm
        s = llm.settings()
        if not s.enabled:
            return None
        rep = llm.Client(s).chat(system, [{"role": "user", "content": facts}], max_tokens=max_tokens)
        text = (rep.text or "").strip()
        allowed = set(_NUM.findall(facts))
        extra = [n for n in _NUM.findall(text) if n not in allowed]
        if not text or extra:
            return {"text": None, "dropped": f"numbers not in the facts: {extra[:5]}" if extra else "empty answer"}
        return {"text": text, "model": getattr(rep, "model", None) or s.model, "cached": rep.cached}
    except Exception as e:                                   # noqa: BLE001 - the rule-based brief stands on its own
        return {"text": None, "dropped": f"{type(e).__name__}: {e}"[:200]}


def dumps(brief: dict) -> str:
    return json.dumps(brief, ensure_ascii=False, indent=1, default=str)
