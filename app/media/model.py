"""Media placements and search keywords: expected reach, cost efficiency and a budget-constrained plan.

Pure functions, no I/O. Method and assumptions: docs/V2_MEDIA_PLANNING.md.

Placement types (per platform, bought for a period, at a fixed price):
  slider_a / slider_b / slider_c   home or category slider; the banner appears on a page load with
                                   probability 1 / 0.5 / 0.25 (it shares the slot with other banners),
                                   so on average 1/p page loads are needed before a visitor sees it
  carousel                         product carousel (e.g. special-offer row)
  store_banner                     banner on a specific store / brand page
  keyword                          a search keyword; the first brand that buys it is shown first in the
                                   results for the period, so a keyword already bought is unavailable

For each item and scenario:
  impressions = daily_page_views × show_probability × period_days               (banners)
              = monthly_searches × period_days / 30 × relevance                  (keywords)
  clicks      = impressions × ctr × scenario.ctr
  orders      = clicks × cvr × scenario.cvr × incrementality
  revenue     = orders × average_order_value
  contribution = revenue × gross_margin − price                                   (toman, before overheads)
`incrementality` is the share of those orders that would NOT have happened anyway (≈1 for generic
banners/keywords, low for the brand's own name, whose searchers would buy Active regardless).

The plan chooses the subset of available items that maximises total expected contribution within the
budget (multiple-choice knapsack, solved exactly by dynamic programming on a 100 000-toman grid; one
slider per page, since A, B and C are shares of the same slot). Items with non-positive expected
contribution are never chosen; `must_include` items are forced in.
Every number here is an estimate from the rate card's assumptions, not a measurement.
"""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, field
from pathlib import Path

SAMPLE_RATE_CARD = Path(__file__).resolve().parents[2] / "data" / "media_rate_card.sample.json"

PLACEMENT_TYPES = {
    "slider_a": {"fa": "اسلایدر نوع A", "en": "Slider type A", "show_probability": 1.0},
    "slider_b": {"fa": "اسلایدر نوع B", "en": "Slider type B", "show_probability": 0.5},
    "slider_c": {"fa": "اسلایدر نوع C", "en": "Slider type C", "show_probability": 0.25},
    "carousel": {"fa": "کاروسل", "en": "Carousel", "show_probability": 1.0},
    "store_banner": {"fa": "بنر فروشگاه خاص", "en": "Store banner", "show_probability": 1.0},
    "keyword": {"fa": "کلمه کلیدی جست‌وجو", "en": "Search keyword", "show_probability": 1.0},
}
PLATFORMS = ("digikala", "snappmarket", "okala")

SCENARIOS = {
    "conservative": {"ctr": 0.7, "cvr": 0.8},
    "balanced": {"ctr": 1.0, "cvr": 1.0},
    "optimistic": {"ctr": 1.2, "cvr": 1.1},
}
GRID = 100_000          # toman; costs are rounded UP to this grid for the knapsack (never under-counted)


class RateCardError(ValueError):
    pass


@dataclass
class MediaItem:
    item_id: str
    platform: str
    placement: str
    title: str
    price: float                       # toman for the whole period
    period_days: int
    ctr: float
    cvr: float
    average_order_value: float
    daily_page_views: float | None = None      # banners
    monthly_searches: float | None = None      # keywords
    relevance: float = 1.0                     # keywords: share of searches that fit Active's products
    incrementality: float = 1.0
    available: bool = True
    page: str | None = None
    note: str | None = None
    title_en: str | None = None

    @property
    def show_probability(self) -> float:
        return PLACEMENT_TYPES[self.placement]["show_probability"]


def _num(d, k, *, required=True, lo=None, hi=None, default=None):
    v = d.get(k, default)
    if v is None:
        if required:
            raise RateCardError(f"{d.get('item_id', '?')}: '{k}' is required")
        return None
    try:
        v = float(v)
    except (TypeError, ValueError):
        raise RateCardError(f"{d.get('item_id', '?')}: '{k}' must be a number") from None
    if not math.isfinite(v) or (lo is not None and v < lo) or (hi is not None and v > hi):
        raise RateCardError(f"{d.get('item_id', '?')}: '{k}'={v} out of range [{lo}, {hi}]")
    return v


def parse_item(d: dict) -> MediaItem:
    if not isinstance(d, dict) or not str(d.get("item_id") or "").strip():
        raise RateCardError("every item needs an item_id")
    iid = str(d["item_id"]).strip()
    placement, platform = d.get("placement"), d.get("platform")
    if placement not in PLACEMENT_TYPES:
        raise RateCardError(f"{iid}: placement must be one of {', '.join(PLACEMENT_TYPES)}")
    if platform not in PLATFORMS:
        raise RateCardError(f"{iid}: platform must be one of {', '.join(PLATFORMS)}")
    kw = placement == "keyword"
    item = MediaItem(
        item_id=iid, platform=platform, placement=placement, title=str(d.get("title") or iid),
        price=_num(d, "price", lo=1), period_days=int(_num(d, "period_days", lo=1, hi=366)),
        ctr=_num(d, "ctr", lo=0, hi=1), cvr=_num(d, "cvr", lo=0, hi=1),
        average_order_value=_num(d, "average_order_value", lo=1),
        daily_page_views=None if kw else _num(d, "daily_page_views", lo=0),
        monthly_searches=_num(d, "monthly_searches", lo=0) if kw else None,
        relevance=_num(d, "relevance", required=False, lo=0, hi=1, default=1.0),
        incrementality=_num(d, "incrementality", required=False, lo=0, hi=1, default=1.0),
        available=bool(d.get("available", True)), page=d.get("page"), note=d.get("note"),
        title_en=(str(d["title_en"]) if d.get("title_en") else None))
    return item


def parse_items(rows: list[dict]) -> list[MediaItem]:
    items = [parse_item(r) for r in rows]
    ids = [i.item_id for i in items]
    dup = {x for x in ids if ids.count(x) > 1}
    if dup:
        raise RateCardError(f"duplicate item_id: {', '.join(sorted(dup))}")
    return items


def load_sample() -> dict:
    doc = json.loads(SAMPLE_RATE_CARD.read_text(encoding="utf-8"))
    return {**doc, "items": parse_items(doc["items"])}


# ---------------------------------------------------------------- evaluation
def evaluate(item: MediaItem, *, gross_margin: float, scenario: str = "balanced") -> dict:
    s = SCENARIOS[scenario]
    if item.placement == "keyword":
        impressions = item.monthly_searches * item.period_days / 30 * item.relevance
    else:
        impressions = item.daily_page_views * item.show_probability * item.period_days
    clicks = impressions * item.ctr * s["ctr"]
    orders = clicks * item.cvr * s["cvr"] * item.incrementality
    revenue = orders * item.average_order_value
    contribution = revenue * gross_margin - item.price
    # CTR at which the item just pays for itself, everything else unchanged
    per_ctr = impressions * s["ctr"] * item.cvr * s["cvr"] * item.incrementality * item.average_order_value * gross_margin
    return {
        "item_id": item.item_id, "platform": item.platform, "placement": item.placement,
        "placement_fa": PLACEMENT_TYPES[item.placement]["fa"], "title": item.title, "title_en": item.title_en,
        "page": item.page,
        "available": item.available, "price": item.price, "period_days": item.period_days,
        "show_probability": item.show_probability,
        "loads_to_first_view": round(1 / item.show_probability, 2),
        "impressions": round(impressions), "clicks": round(clicks, 1), "orders": round(orders, 1),
        "revenue": round(revenue), "contribution": round(contribution),
        "roas": round(revenue / item.price, 3), "cpm": round(item.price / impressions * 1000, 1) if impressions else None,
        "cpc": round(item.price / clicks) if clicks else None,
        "cost_per_order": round(item.price / orders) if orders else None,
        "break_even_ctr": round(item.price / per_ctr, 8) if per_ctr else None,
        "incrementality": item.incrementality, "note": item.note,
    }


# ---------------------------------------------------------------- plan
@dataclass
class PlanResult:
    scenario: str
    status: str                         # OPTIMAL | INFEASIBLE | EMPTY
    budget: float
    gross_margin: float
    selected: list[dict] = field(default_factory=list)
    not_selected: list[dict] = field(default_factory=list)
    totals: dict = field(default_factory=dict)
    by_platform: dict = field(default_factory=dict)
    by_placement: dict = field(default_factory=dict)
    reasons: list[str] = field(default_factory=list)
    origin: str = "SIMULATED"


def _slot(i: MediaItem) -> tuple:
    if i.placement.startswith("slider_"):
        return (i.platform, i.page or "?", "slider")
    return (i.item_id,)


def _units(price: float) -> int:
    return max(1, math.ceil(price / GRID))


def plan(items: list[MediaItem], budget: float, *, gross_margin: float, scenario: str = "balanced",
         platforms=None, must_include=(), exclude=(), min_roas: float = 0.0, origin: str = "SIMULATED") -> dict:
    if scenario not in SCENARIOS:
        raise ValueError(f"scenario must be one of {', '.join(SCENARIOS)}")
    if not 0 < gross_margin <= 1:
        raise ValueError("gross_margin must be in (0, 1]")
    if budget <= 0:
        raise ValueError("budget must be positive")
    known = {i.item_id for i in items}
    unknown = (set(must_include) | set(exclude)) - known
    if unknown:
        raise ValueError(f"unknown item_id: {', '.join(sorted(unknown))}")
    res = PlanResult(scenario, "OPTIMAL", budget, gross_margin, origin=origin)
    ev = {i.item_id: evaluate(i, gross_margin=gross_margin, scenario=scenario) for i in items}

    forced, candidates = [], []
    for i in items:
        e, why = ev[i.item_id], None
        if i.item_id in exclude:
            why = "excluded by the manager"
        elif platforms and i.platform not in platforms:
            why = "platform not included"
        elif not i.available:
            why = "not available this period (already bought by another brand)"
        elif i.item_id in must_include:
            forced.append(i)
            continue
        elif e["contribution"] <= 0:
            why = "expected contribution is not positive"
        elif e["roas"] < min_roas:
            why = f"ROAS {e['roas']:.2f} below the minimum {min_roas:.2f}"
        if why:
            res.not_selected.append({**e, "reason": why})
        else:
            candidates.append(i)

    forced_cost = sum(i.price for i in forced)
    if forced_cost > budget:
        res.status = "INFEASIBLE"
        res.reasons.append(f"must-include items cost {forced_cost:,.0f}, more than the budget {budget:,.0f}")
        res.not_selected += [{**ev[i.item_id], "reason": "must-include, but over budget"} for i in forced]
        return _finish(res)

    # multiple-choice knapsack on the grid: items are grouped so that a page gets at most one slider
    # (A, B or C share the same slot); every other item is a group of its own.
    groups: dict[tuple, list[MediaItem]] = {}
    forced_slots = {_slot(i) for i in forced}
    for i in candidates:
        if _slot(i) in forced_slots:
            res.not_selected.append({**ev[i.item_id], "reason": "a slider on this page is already must-include"})
            continue
        groups.setdefault(_slot(i), []).append(i)
    glist = list(groups.values())
    cap = int(math.floor((budget - forced_cost) / GRID))
    best = [0.0] * (cap + 1)
    choice = []                                       # choice[g][c] = index in group, or -1
    for g in glist:
        new, ch = best[:], [-1] * (cap + 1)
        for k, i in enumerate(g):
            w, v = _units(i.price), ev[i.item_id]["contribution"]
            for c in range(w, cap + 1):
                if best[c - w] + v > new[c] + 1e-9:
                    new[c], ch[c] = best[c - w] + v, k
        best = new
        choice.append(ch)
    chosen, c = set(), cap
    for gi in range(len(glist) - 1, -1, -1):
        k = choice[gi][c]
        if k >= 0:
            chosen.add(glist[gi][k].item_id)
            c -= _units(glist[gi][k].price)
    candidates = [i for g in glist for i in g]
    for i in forced:
        res.selected.append({**ev[i.item_id], "reason": "must-include"})
    for i in candidates:
        if i.item_id in chosen:
            res.selected.append({**ev[i.item_id], "reason": "chosen: best contribution within budget"})
        elif any(_slot(i) == _slot(x) for x in candidates if x.item_id in chosen):
            res.not_selected.append({**ev[i.item_id], "reason": "another slider type was chosen for this page"})
        else:
            res.not_selected.append({**ev[i.item_id], "reason": "positive but did not fit the budget as well "
                                                               "as the chosen combination"})
    if not res.selected:
        res.status = "EMPTY"
        res.reasons.append("no available item has a positive expected contribution under this scenario")
    return _finish(res)


def _finish(res: PlanResult) -> dict:
    sel = res.selected
    spend = sum(x["price"] for x in sel)
    rev = sum(x["revenue"] for x in sel)
    res.selected.sort(key=lambda x: -x["contribution"])
    res.not_selected.sort(key=lambda x: -x["contribution"])
    res.totals = {"spend": spend, "unspent": res.budget - spend, "impressions": sum(x["impressions"] for x in sel),
                  "clicks": round(sum(x["clicks"] for x in sel), 1), "orders": round(sum(x["orders"] for x in sel), 1),
                  "revenue": rev, "contribution": sum(x["contribution"] for x in sel),
                  "roas": round(rev / spend, 3) if spend else None}
    for key, attr in (("by_platform", "platform"), ("by_placement", "placement")):
        agg = {}
        for x in sel:
            a = agg.setdefault(x[attr], {"spend": 0, "revenue": 0, "contribution": 0, "items": 0})
            a["spend"] += x["price"]
            a["revenue"] += x["revenue"]
            a["contribution"] += x["contribution"]
            a["items"] += 1
        setattr(res, key, agg)
    return asdict(res)


def compare(items, budget, **kw) -> dict:
    return {name: plan(items, budget, scenario=name, **kw) for name in SCENARIOS}


def rank_keywords(items: list[MediaItem], *, gross_margin: float, scenario: str = "balanced") -> list[dict]:
    """Keywords only, best expected contribution first; unavailable ones listed last with the reason."""
    out = [evaluate(i, gross_margin=gross_margin, scenario=scenario) for i in items if i.placement == "keyword"]
    for e, i in zip(out, [i for i in items if i.placement == "keyword"]):
        e["monthly_searches"], e["relevance"] = i.monthly_searches, i.relevance
        e["verdict"] = ("unavailable" if not i.available else "buy" if e["contribution"] > 0 else "skip")
    return sorted(out, key=lambda e: (not e["available"], -e["contribution"]))
