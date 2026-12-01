"""Specialised agents and the orchestrator.

Each agent: one job, an explicit read-only tool set, deterministic rules, a tool-call trace, and one
write permission — creating recommendations. No LLM is used for any number. When data is missing the
agent says so (a CHECK recommendation) instead of guessing.

Implemented in V2: PromotionAgent, BudgetAgent, MediaPlanAgent (banners + search keywords from a rate card).
Matching/Performance agents need their data sources (catalogue, measured placement results) first —
see docs/V2_AGENT_DESIGN.md.
"""

from __future__ import annotations

import time

from sqlalchemy import select
from sqlalchemy.engine import Connection

from app.agents.recommendations import Recommendation, save
from app.agents.wording import RISK_FA, SCENARIO_FA, STATUS_FA, day, fa, money, pct, pf, points
from app.config import Settings
from app.db import as_utc, budget_optimization_runs
from app.intelligence import promotions as promo_mod


class ToolBox:
    """Read-only tools; every call is traced. Agents get only the tools they list in TOOLS."""

    def __init__(self, conn: Connection, settings: Settings, allowed: set[str]):
        self.conn, self.s, self.allowed = conn, settings, allowed
        self.trace: list[dict] = []

    def _call(self, name, fn, **args):
        if name not in self.allowed:
            raise PermissionError(f"tool {name} is not granted to this agent")
        t0 = time.perf_counter()
        out = fn(**args)
        self.trace.append({"tool": name, "args": {k: str(v) for k, v in args.items()},
                           "ms": round((time.perf_counter() - t0) * 1000, 2)})
        return out

    def list_active_promotions(self):
        return self._call("list_active_promotions",
                          lambda: promo_mod.list_promotions(self.conn, self.s, status="ACTIVE", limit=10_000)["items"])

    def read_policy_cap(self, platform, product_id, on):
        return self._call("read_policy_cap", lambda platform, product_id, on:
                          promo_mod.applicable_cap(self.conn, platform, product_id, on),
                          platform=platform, product_id=product_id, on=on)

    def read_optimization_run(self, opt_id):
        def f(opt_id):
            r = self.conn.execute(select(budget_optimization_runs).where(
                budget_optimization_runs.c.opt_id == opt_id)).mappings().first()
            return dict(r) if r else None
        return self._call("read_optimization_run", f, opt_id=opt_id)


class PromotionAgent:
    name = "promotion"
    TOOLS = {"list_active_promotions", "read_policy_cap"}

    def run(self, conn, settings) -> list[Recommendation]:
        tb = ToolBox(conn, settings, self.TOOLS)
        out, breaches = [], []
        for p in tb.list_active_promotions():
            fresh = p["freshness"]
            ev = [{"type": "promotion", "promotion_id": p["promotion_id"], "observation_id": p["last_observation_id"],
                   "discount_pct": p["discount_pct"], "last_seen_at": str(p["last_seen_at"])}]
            entity = f"{p['platform']}:{p['platform_product_id']}"
            key = f"{p['last_observation_id']}"
            what = f"«{p.get('title') or p['platform_product_id']}» در {pf(p['platform'])} (عرضه‌ی {p['platform_product_id']})"
            seen = f"آخرین مشاهده {day(p['last_seen_at'])} (مشاهده‌ی {p['last_observation_id']})"
            if fresh == "STALE":
                out.append(Recommendation(
                    self.name, "offer", entity,
                    f"مشکل: آخرین اطلاعات تخفیف {what} قدیمی‌تر از {fa(settings.stale_after_hours)} ساعت است؛ "
                    f"ممکن است قیمت عوض شده باشد. شاهد: {seen}.",
                    "medium", 1.5, ev, "promotions", 0.9, "STALE",
                    "قبل از هر تصمیم، مشاهده‌ی تازه‌ای از همین عرضه جمع‌آوری یا وارد شود.",
                    "جلوگیری از تصمیم‌گیری روی قیمت قدیمی", "کم", p["origin"], key + ":stale", list(tb.trace)))
                continue
            cap = tb.read_policy_cap(p["platform"], p["product_id"], p["last_seen_at"].date())
            if p["product_id"] is None:
                out.append(Recommendation(
                    self.name, "offer", entity,
                    f"مشکل: {what} به هیچ کالای اکتیو وصل نشده، پس سقف تخفیفش معلوم نیست. شاهد: {seen}، "
                    f"تخفیف {pct(p['discount_pct'])}.",
                    "low", 0.8, ev, "promotions", 0.9, fresh,
                    "این عرضه به کد کالای اکتیو (product_id) وصل شود تا تخفیفش با سقف مصوب سنجیده شود.",
                    None, "کم", p["origin"], key + ":unmatched", list(tb.trace)))
            elif cap is None:
                out.append(Recommendation(
                    self.name, "offer", entity,
                    f"مشکل: برای {what} در این تاریخ هیچ سقف تخفیف مصوبی ثبت نشده، پس نمی‌شود گفت تخفیف "
                    f"{pct(p['discount_pct'])} مجاز است یا نه. شاهد: {seen}.",
                    "medium", 1.0, ev, "promotions + discount_policies", 0.9, fresh,
                    "مدیر ایکامرس سقف تخفیف این کالا را تعیین یا وارد کند.",
                    None, "کم", p["origin"], key + ":nopolicy", list(tb.trace)))
            elif p["discount_pct"] > cap["max_discount"] + 1e-9:
                excess = p["discount_pct"] - cap["max_discount"]
                ev.append({"type": "policy", "policy_id": cap["policy_id"], "max_discount": cap["max_discount"]})
                floor = p["original_price"] * (1 - cap["max_discount"]) if p.get("original_price") else None
                r = Recommendation(
                    self.name, "offer", entity,
                    f"مشکل: تخفیف {what} {pct(p['discount_pct'])} است، در حالی که سقف مصوب ({cap['policy_id']}) "
                    f"{pct(cap['max_discount'])} است ({points(excess)} بیشتر از مجاز). شاهد: {seen}"
                    + (f"، قیمت {money(p['displayed_price'])} به جای {money(p['original_price'])}" if p.get("original_price") else "")
                    + ".",
                    "high", round(2.0 + 10 * excess, 3), ev, "promotions + discount_policies", 0.95, fresh,
                    f"کارشناس {pf(p['platform'])} قیمت این عرضه را بررسی کند"
                    + (f" (کمترین قیمت مجاز: {money(floor)})" if floor else "") + ". سامانه خودش هیچ قیمتی را تغییر نمی‌دهد.",
                    f"حذف {points(excess)} تخفیف بیش از سقف", "متوسط: تغییر قیمت روی فروش اثر دارد",
                    p["origin"], key + f":breach:{cap['policy_id']}", list(tb.trace))
                out.append(r)
                breaches.append((p, r))
        # the same product over its cap on several platforms: one coordinated decision, not several separate ones
        by_product: dict = {}
        for p, r in breaches:
            if p["product_id"]:
                by_product.setdefault(p["product_id"], []).append((p, r))
        for group in by_product.values():
            if len({p["platform"] for p, _ in group}) < 2:
                continue
            for p, r in group:
                others = "، ".join(f"{pf(q['platform'])} ({pct(q['discount_pct'])})" for q, _ in group if q is not p)
                r.finding += (f" ارتباط: همین کالا در {others} هم بیش از سقف تخفیف دارد؛ احتمالاً یک کمپین مشترک است، "
                              "پس بهتر است یک‌جا با مسئول قیمت برند هماهنگ شود.")
        return out


class BudgetAgent:
    name = "budget"
    TOOLS = {"read_optimization_run"}

    def run_for(self, conn, settings, opt_id: str) -> list[Recommendation]:
        tb = ToolBox(conn, settings, self.TOOLS)
        run = tb.read_optimization_run(opt_id)
        if run is None:
            return []
        res = run["result"]
        chosen = res.get("chosen") or res
        status = chosen["status"]
        if status != "OPTIMAL":
            return [Recommendation(
                self.name, "budget_run", opt_id,
                f"مشکل: بهینه‌ساز بودجه به نتیجه نرسید ({STATUS_FA.get(status, status)}). "
                f"دلیل‌ها: {'؛ '.join(chosen.get('reasons', [])) or 'نامشخص'}.",
                "medium", 1.0, [{"type": "optimization_run", "opt_id": opt_id}], "budget_optimizer", 1.0,
                "N/A", "داده‌ی کم‌وکسر (هزینه، فروش منتسب با روش انتساب، حاشیه‌ی سود) وارد شود یا محدودیت‌ها کمتر شوند.",
                None, None, run["origin"], "status", list(tb.trace))]
        alloc = "، ".join(f"{pf(p)} {money(v)}" for p, v in chosen["by_platform"].items())
        t = chosen["totals"]
        sim = " (فروش منتسب نمونه با بازده فرضی است)" if run["origin"] == "SIMULATED" else ""
        return [Recommendation(
            self.name, "budget_run", opt_id,
            f"سناریوی «{SCENARIO_FA.get(chosen['scenario'], chosen['scenario'])}»: {money(t['allocated'])} از "
            f"{money(chosen['total_budget'])} بودجه خرج می‌شود ({pct(t.get('utilization'))}){sim}. شاهد: اجرای {opt_id}.",
            "medium", 1.2, [{"type": "optimization_run", "opt_id": opt_id, "by_platform": chosen["by_platform"]}],
            "budget_optimizer", chosen["forecast_confidence"],
            f"داده تا {day(as_utc(run['created_at']).date())}",
            f"تقسیم پیشنهادی پذیرفته شود: {alloc}. فقط پیش‌نویس است؛ سامانه هیچ بودجه‌ای را تغییر نمی‌دهد.",
            (f"فروش منتسب موردانتظار {money(t['expected_attributed_revenue'])}، سود موردانتظار "
             f"{money(t['expected_attributed_contribution'])}") if t["expected_attributed_revenue"] is not None else None,
            RISK_FA.get(chosen["risk_level"], chosen["risk_level"]), run["origin"], "allocation", list(tb.trace))]


class MediaPlanAgent:
    """Turns a stored media plan (banners + keywords) into one PENDING recommendation for the manager."""
    name = "media"
    TOOLS = {"read_optimization_run"}

    def run_for(self, conn, settings, plan_id: str) -> list[Recommendation]:
        tb = ToolBox(conn, settings, self.TOOLS)
        run = tb.read_optimization_run(plan_id)
        if run is None:
            return []
        p = run["result"]["chosen"]
        ev = [{"type": "media_plan", "plan_id": plan_id, "scenario": p["scenario"],
               "items": [x["item_id"] for x in p["selected"]]}]
        sim = " (تعرفه نمونه است؛ عددها برآوردند)" if run["origin"] == "SIMULATED" else ""
        if p["status"] != "OPTIMAL":
            return [Recommendation(
                self.name, "media_plan", plan_id,
                f"مشکل: برنامه‌ی رسانه به نتیجه نرسید ({STATUS_FA.get(p['status'], p['status'])}). "
                f"دلیل‌ها: {'؛ '.join(p['reasons']) or 'نامشخص'}.",
                "medium", 1.0, ev, "media_planner", 1.0, "N/A",
                "بودجه بیشتر شود، یکی از جایگاه‌های اجباری حذف شود یا تعرفه به‌روز شود.", None, None,
                run["origin"], "status", list(tb.trace))]
        t = p["totals"]
        names = "، ".join(f"{x['title']} ({pf(x['platform'])})" for x in p["selected"][:6])
        more = f" و {fa(len(p['selected']) - 6)} مورد دیگر" if len(p["selected"]) > 6 else ""
        return [Recommendation(
            self.name, "media_plan", plan_id,
            f"سناریوی «{SCENARIO_FA.get(p['scenario'], p['scenario'])}»: {fa(len(p['selected']))} جایگاه با "
            f"{money(t['spend'])} از {money(p['budget'])}{sim}. شاهد: برنامه‌ی {plan_id}.",
            "medium", 1.1, ev, "media_planner", 0.5 if run["origin"] == "SIMULATED" else 0.7,
            f"تعرفه {run['inputs'].get('rate_card_version', 'سفارشی')}",
            f"این جایگاه‌ها رزرو شوند: {names}{more}. فقط پیش‌نویس است؛ سامانه چیزی رزرو نمی‌کند.",
            f"فروش موردانتظار {money(t['revenue'])}، سود {money(t['contribution'])}، ROAS {fa(t['roas'], 2) if t.get('roas') is not None else 'نامشخص'}",
            "متوسط: نرخ‌ها تا اندازه‌گیری واقعی فرضی‌اند", run["origin"], "plan", list(tb.trace))]


def orchestrate(conn: Connection, settings: Settings, *, agents=("promotion",)) -> dict:
    """Run the requested agents; store their recommendations (deduplicated). Returns a run summary."""
    t0 = time.perf_counter()
    summary = {}
    for a in agents:
        if a != "promotion":
            summary[a] = {"status": "skipped", "reason": "runs on demand (budget) or not implemented yet"}
            continue
        recs = PromotionAgent().run(conn, settings)
        created = sum(save(conn, r)[1] for r in recs)
        summary[a] = {"status": "ok", "findings": len(recs), "created": created, "unchanged": len(recs) - created}
    return {"agents": summary, "elapsed_ms": round((time.perf_counter() - t0) * 1000, 1), "llm_tokens": 0}
