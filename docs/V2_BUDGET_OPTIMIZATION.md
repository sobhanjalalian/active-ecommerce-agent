# V2 Budget Optimization and KPIs

Code: `app/optimization/budget.py` (pure), `app/optimization/inputs.py`, `app/analytics/kpi.py`.
Tests: `tests/test_v2_kpi_and_optimizer.py` (all 10 required cases + extras).

## KPIs
| KPI | Formula | Not available when |
|---|---|---|
| CTR | clicks / impressions | either missing, impressions = 0 |
| CPC | spend / clicks | clicks missing or 0 |
| CPM | spend / impressions × 1000 | impressions missing or 0 |
| ROAS | attributed revenue / spend | revenue missing, spend 0 |
| CPA | spend / attributed orders | orders missing or 0 |

A sum is reported only when every row reported the field; otherwise it is `null` and `coverage` gives the
count of rows that did. Each result lists its `attribution_methods`, `mixed_attribution`, `estimated_rows`
and `data_origins`. Attributed revenue must come with a method (`platform_reported`, `click_based`,
`view_based`, `campaign_level`, `manual`); total platform sales are never attributed to media.

## Optimizer
**Inputs per line** (platform or campaign): historical spend S, attributed revenue R, gross margin m, days
of data, min / max spend, committed spend, campaign capacity, inventory availability, estimated flag,
attribution methods, origin. Built from `media_performance_daily`; the manager can override bounds,
margin and inventory per line in the request.

**Response model** (assumption, stated in every result): rev(s) = h · R · (s/S)^β, 0 < β < 1.

**Objective:** maximize Σ (m · rev − s), i.e. expected attributed contribution after media cost — not ROAS.

**Constraints:** Σ s ≤ budget · lo ≤ s ≤ hi with lo = max(min, committed),
hi = min(max, capacity, max_scale · S); hi = 0 when inventory is unavailable.

**Solution:** exact, from KKT: s(λ) = clip((m h R β / (S^β (1+λ)))^(1/(1−β)), lo, hi);
λ = 0 if that fits the budget, otherwise SciPy `brentq` finds λ with Σ s(λ) = budget.
At the optimum every interior line has the same marginal contribution per toman (tested).

**Scenarios**
| | haircut h | β | max_scale | risk |
|---|---|---|---|---|
| conservative | 0.8 | 0.5 | 1.25 × past spend | low/medium by confidence |
| balanced | 1.0 | 0.6 | 1.5 × | medium |
| aggressive | 1.1 | 0.7 | 2.0 × | high |

**Forecast confidence** = min(1, days/56) × 0.5 if estimated × 0.7 if mixed attribution (spend-weighted).

## Honest outputs
| Case | Result |
|---|---|
| no spend history / no attributed revenue / negative revenue / unknown margin | line `INSUFFICIENT_DATA`, only commitments funded |
| inventory unavailable | line `NOT_EXECUTABLE`, 0; with commitments → run `INFEASIBLE` with reason |
| minimums + commitments > budget, or min > max | run `INFEASIBLE` with the numbers |
| no line has enough data | run `INSUFFICIENT_DATA` |
| marginal return below cost | money left unallocated, explained |
| any SIMULATED input | result labelled `SIMULATED` |

## Limits (not yet done)
* β and h are fixed assumptions, not fitted. Fitting them needs spend variation over time per line;
  the evaluation harness (MAE, RMSE, WAPE, bias on a time split) is the next step and the model will only
  replace the assumption if it beats it on held-out periods.
* Attributed revenue ≠ incremental revenue; incrementality needs experiments (geo / holdout).
* Platform-level bounds coupling several campaign lines are not supported yet (campaign lines have their own bounds).

## Approval
`POST /api/v2/budgets/optimize` stores the run (all three scenarios) and creates one PENDING recommendation
from the BudgetAgent. Approving it records the decision only; no budget is changed anywhere.
