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
        out = []
        for p in tb.list_active_promotions():
            fresh = p["freshness"]
            ev = [{"type": "promotion", "promotion_id": p["promotion_id"], "observation_id": p["last_observation_id"],
                   "discount_pct": p["discount_pct"], "last_seen_at": str(p["last_seen_at"])}]
            entity = f"{p['platform']}:{p['platform_product_id']}"
            key = f"{p['last_observation_id']}"
            if fresh == "STALE":
                out.append(Recommendation(
                    self.name, "offer", entity,
                    f"Last observation of this promotion is older than {settings.stale_after_hours:g} h",
                    "medium", 1.5, ev, "promotions", 0.9, "STALE",
                    "Collect or import a fresh observation of this offer before any decision",
                    "Avoids acting on outdated prices", "Low", p["origin"], key + ":stale", list(tb.trace)))
                continue
            cap = tb.read_policy_cap(p["platform"], p["product_id"], p["last_seen_at"].date())
            if p["product_id"] is None:
                out.append(Recommendation(
                    self.name, "offer", entity, "Offer is not matched to an internal product, so its cap is unknown",
                    "low", 0.8, ev, "promotions", 0.9, fresh,
                    "Match this offer to the Active catalogue (product_id) so the discount can be checked",
                    None, "Low", p["origin"], key + ":unmatched", list(tb.trace)))
            elif cap is None:
                out.append(Recommendation(
                    self.name, "offer", entity, "No approved discount policy covers this product and date",
                    "medium", 1.0, ev, "promotions + discount_policies", 0.9, fresh,
                    "Ask the e-commerce manager to set or import the applicable discount cap",
                    None, "Low", p["origin"], key + ":nopolicy", list(tb.trace)))
            elif p["discount_pct"] > cap["max_discount"] + 1e-9:
                excess = p["discount_pct"] - cap["max_discount"]
                ev.append({"type": "policy", "policy_id": cap["policy_id"], "max_discount": cap["max_discount"]})
                out.append(Recommendation(
                    self.name, "offer", entity,
                    f"Displayed discount {p['discount_pct']:.1%} exceeds approved cap {cap['max_discount']:.1%} "
                    f"({cap['policy_id']})",
                    "high", round(2.0 + 10 * excess, 3), ev, "promotions + discount_policies", 0.95, fresh,
                    f"Internal review with the {p['platform']} account owner of this offer's price; "
                    "no price is changed by the system",
                    f"Removes a {excess:.1%} over-cap discount", "Medium: price change affects sales",
                    p["origin"], key + f":breach:{cap['policy_id']}", list(tb.trace)))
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
                self.name, "budget_run", opt_id, f"Optimisation returned {status}: {'; '.join(chosen.get('reasons', []))}",
                "medium", 1.0, [{"type": "optimization_run", "opt_id": opt_id}], "budget_optimizer", 1.0,
                "N/A", "Provide the missing data (spend, attributed revenue with method, margin) or relax constraints",
                None, None, run["origin"], "status", list(tb.trace))]
        alloc = ", ".join(f"{p}: {v:,.0f}" for p, v in chosen["by_platform"].items())
        t = chosen["totals"]
        return [Recommendation(
            self.name, "budget_run", opt_id,
            f"Scenario '{chosen['scenario']}' allocates {t['allocated']:,.0f} of {chosen['total_budget']:,.0f}",
            "medium", 1.2, [{"type": "optimization_run", "opt_id": opt_id, "by_platform": chosen["by_platform"]}],
            "budget_optimizer", chosen["forecast_confidence"],
            f"data window ending {as_utc(run['created_at']).date()}",
            f"Adopt draft allocation ({alloc}) — draft only, no budget is changed by the system",
            (f"Expected attributed revenue {t['expected_attributed_revenue']:,.0f}, contribution "
             f"{t['expected_attributed_contribution']:,.0f}") if t["expected_attributed_revenue"] is not None else None,
            chosen["risk_level"], run["origin"], "allocation", list(tb.trace))]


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
        sim = " (rate card is SIMULATED: estimates only)" if run["origin"] == "SIMULATED" else ""
        if p["status"] != "OPTIMAL":
            return [Recommendation(
                self.name, "media_plan", plan_id, f"Media plan {p['status']}: {'; '.join(p['reasons'])}",
                "medium", 1.0, ev, "media_planner", 1.0, "N/A",
                "Raise the budget, drop a must-include item, or update the rate card", None, None,
                run["origin"], "status", list(tb.trace))]
        t = p["totals"]
        names = ", ".join(f"{x['title']} ({x['platform']})" for x in p["selected"][:6])
        more = f" and {len(p['selected']) - 6} more" if len(p["selected"]) > 6 else ""
        return [Recommendation(
            self.name, "media_plan", plan_id,
            f"Scenario '{p['scenario']}': {len(p['selected'])} placements for {t['spend']:,.0f} of "
            f"{p['budget']:,.0f} toman{sim}",
            "medium", 1.1, ev, "media_planner", 0.5 if run["origin"] == "SIMULATED" else 0.7,
            f"rate card {run['inputs'].get('rate_card_version', 'custom')}",
            f"Book draft media plan: {names}{more} — draft only, nothing is booked by the system",
            f"Expected revenue {t['revenue']:,.0f}, contribution {t['contribution']:,.0f}, ROAS {t['roas']}",
            "Medium: rates are assumptions until measured", run["origin"], "plan", list(tb.trace))]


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
