"""Budget allocation optimizer (pure; no I/O). Full method and assumptions: docs/V2_BUDGET_OPTIMIZATION.md.

Model per line i (a platform or a campaign) with history: spend S_i, attributed revenue R_i, margin m_i.
Expected attributed revenue at spend s follows diminishing returns

    rev_i(s) = h · R_i · (s / S_i)^β            0 < β < 1   (β, h set by the scenario)

and the objective is the expected contribution  Σ m_i · rev_i(s_i) − s_i  (profit after media cost),
not ROAS. Subject to  Σ s_i ≤ budget,  lo_i ≤ s_i ≤ hi_i, where lo_i = max(min spend, committed spend) and
hi_i = min(max spend, campaign capacity, max_scale · S_i), 0 when inventory is unavailable.

The problem is separable and concave, so the KKT conditions give the exact optimum:
    s_i(λ) = clip( (m_i h R_i β / (S_i^β (1+λ)))^(1/(1−β)), lo_i, hi_i )
with λ = 0 if that fits the budget, else λ > 0 found with scipy.optimize.brentq so Σ s_i(λ) = budget.

Honesty rules: a line without spend history, without reported attributed revenue, with negative revenue
or without a margin gets no optimised budget (only its commitments) and is reported INSUFFICIENT_DATA.
Attributed revenue is not proven incremental, so "contribution" is labelled attributed, not incremental.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field

from scipy.optimize import brentq

SCENARIOS = {
    # haircut on historical revenue, response curvature, how far beyond past spend we trust the curve
    "conservative": {"haircut": 0.8, "beta": 0.5, "max_scale": 1.25},
    "balanced": {"haircut": 1.0, "beta": 0.6, "max_scale": 1.5},
    "aggressive": {"haircut": 1.1, "beta": 0.7, "max_scale": 2.0},
}


@dataclass
class LineInput:
    line_id: str                       # "digikala" or "digikala:CMP-1"
    platform: str
    campaign_id: str | None = None
    historical_spend: float | None = None
    attributed_revenue: float | None = None
    gross_margin: float | None = None
    days_of_data: int = 0
    min_spend: float = 0.0
    max_spend: float | None = None
    committed: float = 0.0             # already contracted: fixed, not part of the free budget decision
    capacity: float | None = None      # campaign capacity (max deliverable spend)
    inventory_available: bool = True
    estimated: bool = False
    mixed_attribution: bool = False
    attribution_methods: list[str] = field(default_factory=list)
    origin: str = "IMPORTED"


@dataclass
class LineResult:
    line_id: str
    platform: str
    campaign_id: str | None
    status: str                        # OPTIMISED | INSUFFICIENT_DATA | NOT_EXECUTABLE
    reasons: list[str]
    lower: float
    upper: float
    allocation: float
    expected_revenue: float | None
    expected_contribution: float | None
    expected_roas: float | None
    marginal_roas: float | None
    confidence: float


def _eligible(x: LineInput) -> list[str]:
    r = []
    if not x.historical_spend or x.historical_spend <= 0:
        r.append("no historical spend")
    if x.attributed_revenue is None:
        r.append("attributed revenue not reported")
    elif x.attributed_revenue < 0:
        r.append("negative attributed revenue (invalid)")
    if x.gross_margin is None:
        r.append("gross margin unknown")
    elif not (0 < x.gross_margin <= 1):
        r.append("gross margin out of range")
    return r


def _confidence(x: LineInput) -> float:
    c = min(1.0, x.days_of_data / 56.0)
    if x.estimated:
        c *= 0.5
    if x.mixed_attribution:
        c *= 0.7
    return round(c, 3)


def optimize(lines: list[LineInput], total_budget: float, scenario: str = "balanced") -> dict:
    if total_budget is None or total_budget < 0 or math.isnan(total_budget):
        raise ValueError("total budget must be a non-negative number")
    if scenario not in SCENARIOS:
        raise ValueError(f"unknown scenario {scenario!r}")
    p = SCENARIOS[scenario]
    h, beta, max_scale = p["haircut"], p["beta"], p["max_scale"]

    prepared = []
    problems = []
    for x in lines:
        reasons = _eligible(x)
        lo = max(x.min_spend or 0.0, x.committed or 0.0)
        caps = [c for c in (x.max_spend, x.capacity) if c is not None]
        hi = min(caps) if caps else math.inf
        status = "OPTIMISED"
        if not x.inventory_available:
            hi = 0.0
            status = "NOT_EXECUTABLE"
            reasons.append("inventory unavailable")
            if lo > 0:
                problems.append(f"{x.line_id}: committed/minimum spend {lo:,.0f} but inventory is unavailable")
        elif reasons:
            status = "INSUFFICIENT_DATA"
            hi = lo                                     # only its commitments; no optimised money
        else:
            hi = min(hi, max_scale * x.historical_spend)
        if hi < lo:
            problems.append(f"{x.line_id}: minimum {lo:,.0f} exceeds maximum {hi:,.0f}")
        prepared.append((x, lo, max(hi, 0.0), status, reasons))

    base = {"scenario": scenario, "assumptions": {**p, "objective": "maximize expected attributed contribution "
                                                  "(margin × attributed revenue − media spend)"},
            "total_budget": total_budget}
    floor = sum(lo for _, lo, _, _, _ in prepared)
    if floor > total_budget + 1e-6:
        problems.append(f"minimum and committed spend {floor:,.0f} exceed the total budget {total_budget:,.0f}")
    if problems:
        return {**base, "status": "INFEASIBLE", "reasons": problems, "lines": [], "totals": None,
                "origin": _origin(lines)}

    elig = [(x, lo, hi) for x, lo, hi, st, _ in prepared if st == "OPTIMISED"]

    def s_of(lam: float):
        out = []
        for x, lo, hi in elig:
            k = x.gross_margin * h * x.attributed_revenue * beta / (x.historical_spend ** beta) / (1 + lam)
            s = k ** (1 / (1 - beta)) if k > 0 else 0.0
            out.append(min(max(s, lo), hi))
        return out

    free = total_budget - sum(lo for x, lo, hi, st, _ in prepared if st != "OPTIMISED")
    alloc = s_of(0.0)
    lam = 0.0
    if elig and sum(lo for _, lo, _ in elig) >= free - 1e-9:
        alloc = [lo for _, lo, _ in elig]          # no free money beyond the minimums (e.g. a zero budget)
    elif elig and sum(alloc) > free + 1e-6:
        f = lambda l: sum(s_of(l)) - free  # noqa: E731
        hi_l = 1.0
        while f(hi_l) > 0 and hi_l < 1e12:
            hi_l *= 10
        lam = brentq(f, 0.0, hi_l, xtol=1e-12)
        alloc = s_of(lam)

    by_id = {x.line_id: a for (x, _, _), a in zip(elig, alloc)}
    results = []
    for x, lo, hi, st, reasons in prepared:
        a = by_id.get(x.line_id, lo if st != "NOT_EXECUTABLE" else 0.0)
        if st == "OPTIMISED":
            rev = h * x.attributed_revenue * (a / x.historical_spend) ** beta if a > 0 else 0.0
            contrib = x.gross_margin * rev - a
            mroas = (h * x.attributed_revenue * beta * a ** (beta - 1) / x.historical_spend ** beta) if a > 0 else None
            res = LineResult(x.line_id, x.platform, x.campaign_id, st, reasons, lo, hi, a, rev, contrib,
                             rev / a if a > 0 else None, mroas, _confidence(x))
        else:
            res = LineResult(x.line_id, x.platform, x.campaign_id, st, reasons, lo, hi, a, None, None, None, None, 0.0)
        results.append(res)

    allocated = sum(r.allocation for r in results)
    opt = [r for r in results if r.status == "OPTIMISED"]
    exp_rev = sum(r.expected_revenue for r in opt) if opt else None
    exp_con = sum(r.expected_contribution for r in opt) if opt else None
    opt_spend = sum(r.allocation for r in opt)
    conf = (sum(r.confidence * r.allocation for r in opt) / opt_spend) if opt_spend > 0 else (
        min((r.confidence for r in opt), default=0.0))
    status = "OPTIMAL" if opt else "INSUFFICIENT_DATA"
    risk = ("high" if scenario == "aggressive" or conf < 0.4 else "medium" if scenario == "balanced" or conf < 0.7
            else "low")
    by_platform: dict[str, float] = {}
    for r in results:
        by_platform[r.platform] = by_platform.get(r.platform, 0.0) + r.allocation
    return {
        **base, "status": status, "reasons": [] if opt else ["no line has enough valid data to optimise"],
        "budget_multiplier": lam,
        "lines": [asdict(r) for r in results],
        "by_platform": by_platform,
        "totals": {"allocated": allocated, "unallocated": total_budget - allocated,
                   "utilization": allocated / total_budget if total_budget > 0 else None,
                   "expected_attributed_revenue": exp_rev, "expected_attributed_contribution": exp_con,
                   "expected_roas": (exp_rev / opt_spend) if exp_rev is not None and opt_spend > 0 else None},
        "forecast_confidence": round(conf, 3), "risk_level": risk,
        "explanation": _explain(results, lam, total_budget, allocated, scenario),
        "origin": _origin(lines),
    }


def _origin(lines) -> str:
    origins = {x.origin for x in lines}
    return "SIMULATED" if "SIMULATED" in origins or not origins else ("LIVE" if origins == {"LIVE"} else "IMPORTED")


def _explain(results, lam, total, allocated, scenario) -> list[str]:
    out = []
    if lam > 0:
        out.append(f"The budget is binding: every optimised line is funded until its marginal contribution per "
                   f"toman equals {lam:.3f} (the same for all lines).")
    elif total > 0:
        out.append(f"Spending more than {allocated:,.0f} of {total:,.0f} would lower expected contribution "
                   "(marginal return below cost), so the rest stays unallocated.")
    for r in results:
        if r.status == "OPTIMISED":
            at = ("at its upper limit" if abs(r.allocation - r.upper) < 1e-6 else
                  "at its minimum" if abs(r.allocation - r.lower) < 1e-6 else "where marginal return meets the budget's")
            out.append(f"{r.line_id}: {r.allocation:,.0f} ({at}); expected ROAS "
                       f"{r.expected_roas:.2f}" if r.expected_roas else f"{r.line_id}: 0")
        else:
            out.append(f"{r.line_id}: {r.status} ({'; '.join(r.reasons)}) — only commitments funded")
    out.append(f"Scenario '{scenario}' assumptions are stated in 'assumptions'; revenue is attributed, "
               "not proven incremental.")
    return out


def compare(lines: list[LineInput], total_budget: float) -> dict:
    return {name: optimize(lines, total_budget, name) for name in SCENARIOS}
