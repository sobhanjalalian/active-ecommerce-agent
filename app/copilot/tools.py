"""Read-only tools. Each takes a backend (anything with the read methods below) and returns a ToolResult.

The ALLOWLIST is the only way the copilot reaches data; a tool that is not in it cannot run.
Backend read methods used here (see backend.py): data_health, promotions, keywords, placements, media_kpis,
budget_runs, budget_whatif, recommendations, recommendation, matching_summary, cases_counts, audit, last_decision,
availability, as_of.
"""

from __future__ import annotations

import inspect
import json
import time
from dataclasses import dataclass, field

from . import evidence as ev
from .fmt import ORIGIN_FA, RUN_STATUS_FA, SEVERITY_FA, STATUS_FA, money, pct, plat
from .normalize import match_form

DATA_OK, PARTIAL, INSUFFICIENT, SIMULATED, OUT_OF_SCOPE = "DATA_OK", "PARTIAL", "INSUFFICIENT_DATA", "SIMULATED", "OUT_OF_SCOPE"
_ORDER = [INSUFFICIENT, SIMULATED, PARTIAL, DATA_OK]


def worst(statuses) -> str:
    s = set(statuses)
    return next((x for x in _ORDER if x in s), DATA_OK)


class ToolNotAllowed(Exception):
    pass


@dataclass
class ToolResult:
    tool: str
    args: dict = field(default_factory=dict)
    status: str = DATA_OK
    data: dict = field(default_factory=dict)
    evidence: list = field(default_factory=list)
    counter: list = field(default_factory=list)
    missing: list = field(default_factory=list)
    links: list = field(default_factory=list)
    ms: float = 0.0


def _link(label: str, route: str) -> dict:
    return {"label": label, "route": route}


def _all_sim(items) -> bool:
    return bool(items) and all((i.get("origin") == "SIMULATED") for i in items)


def _no_data(r: ToolResult, why: str) -> ToolResult:
    r.status = INSUFFICIENT
    r.missing.append(why)
    return r


def _latest(items, key):
    vals = [i.get(key) for i in items if i.get(key) is not None]
    return max(vals) if vals else None


# ------------------------------------------------------------------ data health
def data_health(be) -> ToolResult:
    r = ToolResult("data_health")
    h = be.data_health()
    runs = [x for x in (h.get("runs") or []) if x.get("status") != "running"]
    if not runs:
        return _no_data(r, "هنوز هیچ دریافت داده‌ای ثبت نشده است.")
    mism = [x for x in runs if x["fetched"] != x["valid"] + x["rejected"]]
    bad = [x for x in runs if x["status"] in ("failed", "unavailable")]
    quarantined = sum((h.get("quarantined_by_dataset") or {}).values())
    latest = runs[0]
    r.data = {"runs": len(runs), "records_fetched": sum(x["fetched"] for x in runs),
              "records_valid": sum(x["valid"] for x in runs), "records_rejected": sum(x["rejected"] for x in runs),
              "quarantined": quarantined, "mismatched_runs": len(mism), "failed_runs": len(bad),
              "latest": {"platform": latest.get("platform"), "dataset": latest.get("dataset"),
                         "status": latest["status"], "fetched": latest["fetched"], "valid": latest["valid"],
                         "rejected": latest["rejected"]}}
    r.evidence.append(ev.make("ingestion_runs", latest["run_id"],
                              f"آخرین دریافت: {plat(latest.get('platform'))}، {latest.get('dataset')}، "
                              f"وضعیت {STATUS_FA.get(latest['status'], latest['status'])}؛ دریافت‌شده {latest['fetched']}، "
                              f"معتبر {latest['valid']}، ردشده {latest['rejected']}", latest, as_of=latest.get("started_at")))
    for x in mism[:3]:
        r.counter.append(ev.make("ingestion_runs", x["run_id"],
                                 f"جمع معتبر و ردشده با تعداد دریافت‌شده نمی‌خواند: {x['fetched']} دریافت، "
                                 f"{x['valid']} معتبر، {x['rejected']} ردشده", x, as_of=x.get("started_at")))
    for x in bad[:3]:
        r.counter.append(ev.make("ingestion_runs", x["run_id"],
                                 f"دریافت {plat(x.get('platform'))} / {x.get('dataset')} ناموفق بود",
                                 x, as_of=x.get("started_at")))
    if quarantined:
        r.missing.append(f"{quarantined} رکورد قرنطینه است و در آمار معتبر نیست.")
    r.status = SIMULATED if _all_sim(runs) else (PARTIAL if mism or bad else DATA_OK)
    r.links.append(_link("باز کردن زنجیره پردازش", "pipeline"))
    return r


# ------------------------------------------------------------------ promotions
def promotions(be, platform: str | None = None, breach_only: bool = False) -> ToolResult:
    r = ToolResult("promotions", {"platform": platform, "breach_only": bool(breach_only)})
    items = list(be.promotions(platform=platform))
    if not items:
        return _no_data(r, "تخفیف فعالی ثبت نشده است.")
    breach = [i for i in items if i.get("compliance") == "BREACH"]
    unknown = [i for i in items if i.get("compliance") == "UNKNOWN_NO_POLICY"]
    stale = [i for i in items if i.get("freshness") == "STALE"]
    top = sorted(breach, key=lambda i: -(i.get("discount_pct") or 0))[:3]
    r.data = {"platform": platform, "active": len(items), "breach": len(breach), "unknown_policy": len(unknown),
              "stale": len(stale), "shown": len(top),
              "top": [{"promotion_id": i["promotion_id"], "platform": i["platform"],
                       "title": ev.sanitize_untrusted(i.get("title") or "", 80), "discount_pct": i.get("discount_pct"),
                       "policy_cap": i.get("policy_cap")} for i in top]}
    r.evidence.append(ev.make("promotions", f"active:{platform or 'all'}",
                              f"{len(items)} تخفیف فعال، {len(breach)} مورد بالاتر از سقف مصوب",
                              r.data, as_of=_latest(items, "last_seen_at")))
    for i, t in zip(top, r.data["top"]):
        r.evidence.append(ev.make("promotions", i["promotion_id"],
                                  f"{plat(i['platform'])} · {t['title']}: تخفیف {pct(i['discount_pct'])} "
                                  f"(سقف {pct(i['policy_cap'])})", i, as_of=i.get("last_seen_at"), untrusted=True))
    if unknown:
        r.counter.append(ev.make("promotions", "no_policy", f"{len(unknown)} تخفیف فعال سقف مصوب ندارد و قضاوت نمی‌شود",
                                 [i["promotion_id"] for i in unknown]))
        r.missing.append(f"برای {len(unknown)} تخفیف فعال سقف مصوب ثبت نشده است.")
    if stale:
        r.counter.append(ev.make("promotions", "stale", f"{len(stale)} تخفیف فعال مشاهده‌ی تازه ندارد",
                                 [i["promotion_id"] for i in stale]))
        r.missing.append(f"{len(stale)} مشاهده قدیمی است.")
    r.status = SIMULATED if _all_sim(items) else (PARTIAL if unknown or stale else DATA_OK)
    r.links.append(_link("باز کردن پروموشن‌ها", "promotions"))
    return r


# ------------------------------------------------------------------ keyword rankings
def keyword_rank(be, platform: str | None = None, keyword: str | None = None) -> ToolResult:
    r = ToolResult("keyword_rank", {"platform": platform, "keyword": keyword})
    rows = list(be.keywords(platform=platform))
    if keyword:
        k = match_form(keyword)
        rows = [x for x in rows if k and k in match_form(x.get("keyword", ""))]
    if not rows:
        return _no_data(r, "برای این فروشگاه و کلیدواژه رتبه‌ای ثبت نشده است.")
    absent = [x for x in rows if x.get("own_best") is None]
    present = sorted((x for x in rows if x.get("own_best") is not None), key=lambda x: x["own_best"])
    shown = (absent + present)[:5]
    r.data = {"searches": len(rows), "brand_present": len(present), "brand_absent": len(absent),
              "rows": [{"platform": x["platform"], "keyword": ev.sanitize_untrusted(x["keyword"], 60),
                        "own_best": x.get("own_best"), "own_best_organic": x.get("own_best_organic"),
                        "own_sponsored": bool(x.get("own_sponsored")), "leader_brand": x.get("leader_brand"),
                        "changes": len(x.get("changes") or [])} for x in shown]}
    r.evidence.append(ev.make("keyword_rankings", f"{platform or 'all'}:{len(rows)}",
                              f"{len(rows)} جست‌وجو بررسی شد؛ برند در {len(present)} مورد دیده شد",
                              r.data, as_of=_latest(rows, "observed_at")))
    for x, d in zip(shown[:4], r.data["rows"]):
        where = f"رتبه {x['own_best']}" if x.get("own_best") is not None else "دیده نشد"
        r.evidence.append(ev.make("keyword_rankings", f"{x['platform']}:{x['keyword']}",
                                  f"{plat(x['platform'])} · «{d['keyword']}»: برند {where}", x,
                                  as_of=x.get("observed_at"), untrusted=True))
    for x in absent[:3]:
        r.counter.append(ev.make("keyword_rankings", f"{x['platform']}:{x['keyword']}",
                                 f"در {plat(x['platform'])} برای «{ev.sanitize_untrusted(x['keyword'], 60)}» برند در نتایج نبود",
                                 x, as_of=x.get("observed_at"), untrusted=True))
    once = sum(1 for x in rows if x.get("snapshots") == 1)
    if once:
        r.missing.append(f"برای {once} جست‌وجو فقط یک دریافت هست و مقایسه با دفعه‌ی قبل ممکن نیست.")
    r.missing.append("رتبه، جایگاهی است که فروشگاه همان لحظه نشان داده؛ دلیل تغییر را نمی‌گوید.")
    r.status = SIMULATED if _all_sim(rows) else DATA_OK
    r.links.append(_link("باز کردن بنرها و کلمات جست‌وجو", "ads"))
    return r


# ------------------------------------------------------------------ banners / placements
def placements(be, platform: str | None = None) -> ToolResult:
    r = ToolResult("placements", {"platform": platform})
    rows = list(be.placements(platform=platform))
    if not rows:
        return _no_data(r, "جایگاه رسانه‌ای ثبت نشده است.")
    r.data = {"shops": len(rows), "rows": [
        {"platform": x["platform"], "slots": x.get("slots"), "own": x.get("own"), "own_share": x.get("own_share"),
         "unknown_advertiser": x.get("unknown_advertiser"), "looks": x.get("looks")} for x in rows]}
    r.evidence.append(ev.make("media_placements", f"shops:{platform or 'all'}",
                              f"{len(rows)} فروشگاه بررسی شد", r.data, as_of=_latest(rows, "observed_at")))
    for x in rows:
        r.evidence.append(ev.make("media_placements", x["platform"],
                                  f"{plat(x['platform'])}: {x.get('own')} جایگاه از {x.get('slots')} جایگاه مال برند است",
                                  x, as_of=x.get("observed_at")))
        lost = [c for c in (x.get("changes") or []) if "LOST_TO_RIVAL" in json.dumps(c) or "REMOVED" in json.dumps(c)]
        if lost:
            r.counter.append(ev.make("media_placements", x["platform"],
                                     f"در {plat(x['platform'])} {len(lost)} جایگاه نسبت به دفعه‌ی قبل از برند گرفته شد",
                                     lost, as_of=x.get("observed_at")))
    unk = sum((x.get("unknown_advertiser") or 0) for x in rows)
    if unk:
        r.missing.append(f"تبلیغ‌کننده‌ی {unk} جایگاه خوانده نشده و در شمارش نیامده است.")
    r.missing.append("این‌ها فقط آنچه در جایگاه‌ها دیده شده؛ چیزی درباره‌ی پرداخت یا اجرا نمی‌گویند.")
    r.status = SIMULATED if _all_sim(rows) else (PARTIAL if unk else DATA_OK)
    r.links.append(_link("باز کردن بنرها و کلمات جست‌وجو", "ads"))
    return r


# ------------------------------------------------------------------ media KPIs
def media_kpi(be, platform: str | None = None) -> ToolResult:
    r = ToolResult("media_kpi", {"platform": platform})
    rows = list(be.media_kpis(platform=platform))
    if not rows:
        return _no_data(r, "گزارش عملکرد تبلیغات ثبت نشده است.")
    r.data = {"rows": [{"platform": x["platform"], "spend": x.get("spend"), "attributed_revenue": x.get("attributed_revenue"),
                        "roas": x.get("roas"), "ctr": x.get("ctr"), "cpc": x.get("cpc"), "cpa": x.get("cpa"),
                        "days": f"{x.get('date_from')}..{x.get('date_to')}"} for x in rows]}
    sim = all(x.get("data_origins") == ["SIMULATED"] for x in rows)
    partial = False
    for x in rows:
        r.evidence.append(ev.make("media_performance_daily", x["platform"],
                                  f"{plat(x['platform'])}: هزینه {money(x['spend']) if x.get('spend') is not None else 'نامشخص'}"
                                  + (f"، ROAS {x['roas']:.2f}" if x.get("roas") is not None else "، ROAS نامشخص"),
                                  x, as_of=x.get("date_to")))
        if x.get("roas") is None:
            partial = True
            r.missing.append(f"برای {plat(x['platform'])} درآمد منتسب یا هزینه کامل نیست و ROAS محاسبه نشد.")
        if x.get("mixed_attribution") or (x.get("estimated_rows") or 0) > 0:
            r.counter.append(ev.make("media_performance_daily", x["platform"],
                                     f"داده‌ی {plat(x['platform'])} روش انتساب ترکیبی یا برآوردی دارد", x,
                                     as_of=x.get("date_to")))
    r.missing.append("درآمد منتسب به تبلیغ است و اثبات افزایش فروش نیست.")
    r.status = SIMULATED if sim else (PARTIAL if partial else DATA_OK)
    r.links.append(_link("باز کردن تخصیص بودجه", "allocation"))
    return r


# ------------------------------------------------------------------ budget
def budget_runs(be) -> ToolResult:
    r = ToolResult("budget_runs")
    runs = list(be.budget_runs(limit=3))
    if not runs:
        return _no_data(r, "هنوز اجرایی برای تخصیص بودجه ثبت نشده است.")
    last = runs[0]
    if last["status"] == "EMPTY":                         # the run finished, but nothing was chosen
        from app.media.explain import explain_empty         # the same reading the media agent's recommendation uses
        x = explain_empty((last.get("result") or {}).get("chosen") or {},
                          ((last.get("inputs") or {}).get("request") or {}).get("min_roas"))
        r.data = {"runs": len(runs), "latest": {"opt_id": last["opt_id"], "total_budget": last["total_budget"],
                                                "status": last["status"], "origin": last["origin"], **x}}
        what = (f"{x['candidates']} جایگاه بررسی شد و هیچ‌کدام انتخاب نشد"
                + (f"؛ بهترین ROAS {x['best_roas']:.2f}" if x["best_roas"] is not None else "")
                + (f"، حداقل ROAS تعیین‌شده {x['min_roas']:.2f}" if x["min_roas"] is not None else "")
                if x["candidates"] else "خطی برای تخصیص پیدا نشد")
        r.evidence.append(ev.make("budget_optimization_runs", last["opt_id"],
                                  f"آخرین اجرا: بودجه {money(last['total_budget'])}؛ {what}", last,
                                  as_of=last.get("created_at")))
        r.links.append(_link("باز کردن برنامه‌ی رسانه", "media"))
        if not x["candidates"]:                           # nothing to explain the empty result with
            return _no_data(r, "ورودی بودجه یا داده‌ی عملکرد را بررسی کنید.")
        r.missing.append("نتیجه‌ی بهینه‌ساز پیشنهاد است، نه دستور اجرا؛ تغییر بودجه فقط با تأیید مدیر است.")
        r.status = SIMULATED if last["origin"] == "SIMULATED" else DATA_OK
        return r
    chosen = (last.get("result") or {}).get("chosen") or {}
    totals = chosen.get("totals") or {}
    r.data = {"runs": len(runs), "latest": {
        "opt_id": last["opt_id"], "total_budget": last["total_budget"], "status": last["status"], "origin": last["origin"],
        "scenario": chosen.get("scenario"), "allocated": totals.get("allocated"),
        "expected_roas": totals.get("expected_roas"), "risk_level": chosen.get("risk_level"),
        "forecast_confidence": chosen.get("forecast_confidence")}}
    r.evidence.append(ev.make("budget_optimization_runs", last["opt_id"],
                              f"آخرین اجرا: بودجه {money(last['total_budget'])}، وضعیت {RUN_STATUS_FA.get(last['status'], last['status'])}، "
                              f"منبع داده {ORIGIN_FA.get(last['origin'], last['origin'])}",
                              last, as_of=last.get("created_at")))
    if last["status"] == "INSUFFICIENT_DATA":
        r.missing.extend(chosen.get("reasons") or ["داده‌ی کافی برای بهینه‌سازی نبود."])
        r.missing.append("درآمد منتسب و حاشیه‌ی سود باید برای هر خط ثبت باشد.")
    if chosen.get("risk_level") == "high":
        r.counter.append(ev.make("budget_optimization_runs", last["opt_id"], "سطح ریسک این سناریو زیاد است",
                                 {"risk_level": "high"}, as_of=last.get("created_at")))
    r.missing.append("نتیجه‌ی بهینه‌ساز پیشنهاد است، نه دستور اجرا؛ تغییر بودجه فقط با تأیید مدیر است.")
    r.status = (INSUFFICIENT if last["status"] == "INSUFFICIENT_DATA" else SIMULATED if last["origin"] == "SIMULATED"
                else DATA_OK)
    r.links.append(_link("باز کردن تخصیص بودجه", "allocation"))
    return r


def budget_whatif(be, total_budget: float | None = None, scenario: str = "balanced") -> ToolResult:
    """Runs the pure optimizer in memory on the stored history. Nothing is saved; the result is always a simulation."""
    r = ToolResult("budget_whatif", {"total_budget": total_budget, "scenario": scenario})
    if total_budget is None or total_budget <= 0:
        return _no_data(r, "مبلغ بودجه در سؤال نبود. مثلاً بنویسید: «اگر بودجه ۹ میلیون تومان شود».")
    res = be.budget_whatif(float(total_budget), scenario)
    totals = res.get("totals") or {}
    r.data = {"total_budget": total_budget, "scenario": scenario, "allocated": totals.get("allocated"),
              "unallocated": totals.get("unallocated"), "expected_roas": totals.get("expected_roas"),
              "expected_revenue": totals.get("expected_attributed_revenue"),
              "by_platform": res.get("by_platform") or {}, "risk_level": res.get("risk_level"),
              "forecast_confidence": res.get("forecast_confidence"), "optimizer_status": res.get("status")}
    hist = res.get("history_spend_total") or 0
    if hist > 0:
        pct_of_hist = round(total_budget / hist * 100)
        r.data["history_spend_total"] = hist
        r.data["budget_pct_of_history"] = pct_of_hist
        # the model is a diminishing-returns curve fitted around past spend: far below it, ROAS is inflated
        r.data["out_of_range"] = bool(total_budget < 0.5 * hist or total_budget > 1.5 * hist)
    r.evidence.append(ev.make("budget_optimizer(simulation)", f"whatif:{scenario}:{int(total_budget)}",
                              f"شبیه‌سازی با بودجه {money(total_budget)} و سناریوی {scenario}", r.data))
    if r.data.get("out_of_range"):
        r.counter.append(ev.make("budget_optimizer(simulation)", "out_of_range",
                                 f"بودجه‌ی پرسیده‌شده {r.data['budget_pct_of_history']}٪ هزینه‌ی تاریخی است؛ "
                                 "برآورد خارج از دامنه‌ی داده‌ی مشاهده‌شده است", r.data))
    for ln in res.get("lines") or []:
        if ln.get("status") != "OPTIMISED":
            r.missing.append(f"{plat(ln.get('platform'))}: {'، '.join(ln.get('reasons') or [])} (فقط تعهدها در نظر گرفته شد)")
    r.counter.append(ev.make("budget_optimizer(simulation)", f"risk:{scenario}",
                             f"سطح ریسک {res.get('risk_level')}؛ درآمد منتسب است و اثبات افزایشی نیست", r.data))
    r.missing.append("این یک شبیه‌سازی است؛ چیزی ذخیره یا اجرا نشد.")
    r.status = INSUFFICIENT if res.get("status") == "INSUFFICIENT_DATA" else SIMULATED
    r.links.append(_link("باز کردن تخصیص بودجه", "allocation"))
    return r


# ------------------------------------------------------------------ recommendations
_ROUTE_BY_AGENT = {"budget": "allocation", "media": "media"}


def pending_recommendations(be) -> ToolResult:
    r = ToolResult("pending_recommendations")
    p = be.recommendations(status="PENDING", limit=5)
    items = p.get("items") or []
    r.data = {"total": p.get("total", len(items)), "shown": len(items), "items": [
        {"id": i["recommendation_id"], "agent": i["agent"], "severity": i["severity"],
         "finding": ev.sanitize_untrusted(i["finding"], 140), "origin": i["origin"]} for i in items]}
    r.evidence.append(ev.make("recommendations", "status=PENDING", f"{r.data['total']} پیشنهاد در انتظار تأیید است",
                              r.data))
    for i, d in zip(items, r.data["items"]):
        r.evidence.append(ev.make("recommendations", i["recommendation_id"],
                                  f"{d['id']}: {d['finding']} (اهمیت {SEVERITY_FA.get(i['severity'], i['severity'])})",
                                  i, as_of=i.get("created_at"), untrusted=True))
    r.status = SIMULATED if _all_sim(items) else DATA_OK
    r.links.append(_link("باز کردن داشبورد", "dashboard"))
    return r


def explain_recommendation(be, rid: str | None = None) -> ToolResult:
    r = ToolResult("explain_recommendation", {"rid": rid})
    if not rid:
        return _no_data(r, "شناسه‌ی پیشنهاد در سؤال نبود (مثلاً REC-0123456789).")
    try:
        x = be.recommendation(rid)
    except KeyError:
        return _no_data(r, f"پیشنهادی با شناسه‌ی {rid} پیدا نشد.")
    r.data = {"id": x["recommendation_id"], "agent": x["agent"], "finding": ev.sanitize_untrusted(x["finding"], 300),
              "severity": x["severity"], "suggested_action": ev.sanitize_untrusted(x["suggested_action"], 300),
              "expected_impact": ev.sanitize_untrusted(x.get("expected_impact") or "", 200) or None,
              "approval_status": x["approval_status"], "origin": x["origin"], "data_freshness": x["data_freshness"],
              "decision_note": x.get("decision_note")}
    r.evidence.append(ev.make("recommendations", rid, r.data["finding"], x, as_of=x.get("created_at"), untrusted=True))
    for item in [e for e in (x.get("evidence") or []) if e.get("type") != "tool_trace"][:5]:
        r.evidence.append(ev.make("recommendations.evidence", rid, json.dumps(item, ensure_ascii=False, default=str)[:240],
                                  item, as_of=x.get("created_at"), untrusted=True))
    if x.get("risk"):
        r.counter.append(ev.make("recommendations", rid, f"ریسک ثبت‌شده: {x['risk']}", {"risk": x["risk"]},
                                 as_of=x.get("created_at"), untrusted=True))
    if x["origin"] == "SIMULATED":
        r.missing.append("این پیشنهاد روی داده‌ی نمونه (شبیه‌سازی) ساخته شده است.")
    if x["approval_status"] != "PENDING":
        r.missing.append("درباره‌ی این پیشنهاد قبلاً تصمیم گرفته شده است.")
    if "STALE" in str(x["data_freshness"]).upper():
        r.missing.append("داده‌ی پشت این پیشنهاد قدیمی است.")
    r.status = SIMULATED if x["origin"] == "SIMULATED" else DATA_OK
    r.links.append(_link("باز کردن صفحه‌ی مربوط", _ROUTE_BY_AGENT.get(x["agent"], "dashboard")))
    return r


# ------------------------------------------------------------------ V1 views and audit
def matching_summary(be) -> ToolResult:
    r = ToolResult("matching_summary")
    s = dict(be.matching_summary() or {})
    if not s:
        return _no_data(r, "نتیجه‌ی تطبیق کالا موجود نیست.")
    r.data = {"total": sum(s.values()), "by_status": {str(k): int(v) for k, v in s.items()}}
    r.evidence.append(ev.make("matching", "all", f"{r.data['total']} پیشنهاد فروشگاهی تطبیق داده شده است", r.data))
    r.links.append(_link("باز کردن تطبیق کالا", "matching"))
    return r


def cases_summary(be) -> ToolResult:
    r = ToolResult("cases_summary")
    c = be.cases_counts() or {}
    by = c.get("by_status") or {}
    if not by and c.get("pending") is None:
        return _no_data(r, "اطلاعات پرونده‌ها موجود نیست.")
    r.data = {"by_status": {str(k): int(v) for k, v in by.items()}, "pending_drafts": c.get("pending")}
    r.evidence.append(ev.make("cases", "all", f"{sum(by.values())} پرونده؛ {c.get('pending')} پیش‌نویس منتظر تصمیم", r.data))
    r.links.append(_link("باز کردن پرونده‌ها", "cases"))
    return r


def audit_trail(be) -> ToolResult:
    r = ToolResult("audit_trail")
    rows = list(be.audit(limit=20))
    if not rows:
        return _no_data(r, "رویدادی در گزارش حسابرسی ثبت نشده است.")
    groups: list[dict] = []                               # newest first; neighbours with the same action and actor are one line
    for x in rows:
        if groups and (groups[-1]["action"], groups[-1]["actor"]) == (x.get("action"), x.get("actor")):
            groups[-1]["count"] += 1
            groups[-1]["rows"].append(x)
        else:
            groups.append({"at": ev.iso(x.get("at")), "actor": x.get("actor"), "action": x.get("action"), "count": 1,
                           "rows": [x]})
    dec = be.last_decision()
    r.data = {"checked": len(rows), "events": [{k: g[k] for k in ("at", "actor", "action", "count")} for g in groups[:8]],
              "last_decision": ({"at": ev.iso(dec.get("at")), "actor": dec.get("actor"), "action": dec.get("action"),
                                 "entity_id": dec.get("entity_id")} if dec else None)}
    if dec:
        r.evidence.append(ev.make("audit_events", dec.get("audit_id", ""),
                                  f"آخرین تصمیم: {dec.get('action')} توسط {dec.get('actor')}", dec, as_of=dec.get("at")))
    for g in groups[:8]:
        r.evidence.append(ev.make("audit_events", g["rows"][0].get("audit_id", ""),
                                  f"{g['action']} توسط {g['actor']}" + (f" ({g['count']} بار پشت‌سرهم)" if g["count"] > 1 else ""),
                                  g["rows"], as_of=g["rows"][0].get("at")))
    return r


# ------------------------------------------------------------------ availability (inventory status)
def availability(be, platform: str | None = None) -> ToolResult:
    r = ToolResult("availability", {"platform": platform})
    shops = list(be.availability(platform=platform))
    if not shops:
        return _no_data(r, "وضعیت موجودی هیچ کالایی ثبت نشده است.")
    tot = {k: sum(x[k] for x in shops) for k in ("products", "in_stock", "out_of_stock", "unknown")}
    stale = [x for x in shops if x.get("freshness") == "STALE"]
    r.data = {"platform": platform, **tot, "shops": [
        {"platform": x["platform"], "products": x["products"], "in_stock": x["in_stock"],
         "out_of_stock": x["out_of_stock"], "unknown": x["unknown"],
         "out_titles": [ev.sanitize_untrusted(t, 80) for t in x["out_titles"]]} for x in shops]}
    r.evidence.append(ev.make("product_observations", f"availability:{platform or 'all'}",
                              f"{tot['products']} کالا: {tot['in_stock']} موجود، {tot['out_of_stock']} ناموجود، "
                              f"{tot['unknown']} نامعلوم", r.data, as_of=_latest(shops, "observed_at")))
    for x, d in zip(shops, r.data["shops"]):
        if x["out_of_stock"]:
            r.evidence.append(ev.make("product_observations", f"out_of_stock:{x['platform']}",
                                      f"{plat(x['platform'])}: {x['out_of_stock']} کالا ناموجود"
                                      + (f"، مثل {'، '.join(d['out_titles'][:3])}" if d["out_titles"] else ""),
                                      x["out_titles"], as_of=x.get("observed_at"), untrusted=True))
    if tot["unknown"]:
        r.counter.append(ev.make("product_observations", "unknown_availability",
                                 f"برای {tot['unknown']} کالا وضعیت موجودی معلوم نیست و در شمار «ناموجود» نیامده",
                                 {"unknown": tot["unknown"]}))
        r.missing.append(f"وضعیت موجودی {tot['unknown']} کالا نامعلوم است.")
    if stale:
        r.counter.append(ev.make("product_observations", "stale",
                                 f"مشاهده‌ی {len(stale)} فروشگاه قدیمی است", [x["platform"] for x in stale]))
        r.missing.append(f"مشاهده‌ی موجودی {len(stale)} فروشگاه تازه نیست.")
    r.status = SIMULATED if all(x.get("origin") == "SIMULATED" for x in shops) else (PARTIAL if tot["unknown"] or stale else DATA_OK)
    r.links.append(_link("باز کردن داشبورد", "dashboard"))
    return r


ALLOWLIST = {f.__name__: f for f in (data_health, promotions, keyword_rank, placements, media_kpi, budget_runs,
                                     budget_whatif, pending_recommendations, explain_recommendation, matching_summary,
                                     cases_summary, audit_trail, availability)}


def run_tool(name: str, be, **args) -> ToolResult:
    fn = ALLOWLIST.get(name)
    if fn is None:
        raise ToolNotAllowed(name)
    params = set(inspect.signature(fn).parameters) - {"be"}
    extra = set(args) - params
    if extra:
        raise ToolNotAllowed(f"{name}: unexpected arguments {sorted(extra)}")
    t0 = time.perf_counter()
    res = fn(be, **args)
    res.args = {k: v for k, v in args.items()}
    res.ms = round((time.perf_counter() - t0) * 1000, 1)
    return res
