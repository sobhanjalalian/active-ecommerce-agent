# V2 Media Planning — banners and search keywords

Code: `app/media/model.py` (pure) · routes `/api/v2/media/*` · agent `MediaPlanAgent` · page «برنامه رسانه»
(`frontend/src/ops/Media.jsx`) · tests `tests/test_v2_media.py`.

## Question it answers
With a media budget for Active, which banners and search keywords on Digikala, Snapp Market and Okala
should be bought this period, and what should each be expected to return?

## Inputs: the rate card
One row per thing that can be bought for a period at a fixed price
(`data/media_rate_card.sample.json`, **SIMULATED**, invented numbers):

| Field | Meaning |
|---|---|
| `placement` | `slider_a`, `slider_b`, `slider_c`, `carousel`, `store_banner`, `keyword` |
| `price`, `period_days` | toman for the whole period |
| `daily_page_views` | traffic of the page the banner is on (banners) |
| `monthly_searches`, `relevance` | search volume and the share of it that fits Active's products (keywords) |
| `ctr`, `cvr`, `average_order_value` | click rate, purchase rate after a click, order value |
| `incrementality` | share of the orders that would not have happened anyway (low for the brand's own name) |
| `available` | false when another brand already bought the keyword / slot for this period |

The manager can send their own rate card in the request body (`items`); results are then labelled
`IMPORTED` instead of `SIMULATED`.

## Model
Slider types share one slot: on each page load the banner is shown with probability 1 (A), 0.5 (B) or
0.25 (C); a visitor needs on average 1/p loads to see it.

    impressions  = daily_page_views × p × period_days                 (banners, p = 1 except sliders B/C)
                 = monthly_searches × period_days / 30 × relevance      (keywords)
    clicks       = impressions × ctr × scenario_ctr
    orders       = clicks × cvr × scenario_cvr × incrementality
    revenue      = orders × average_order_value
    contribution = revenue × gross_margin − price

Also reported: ROAS, CPM, CPC, cost per order and the **break-even CTR** (the click rate at which the
item exactly pays for itself).

Scenarios: conservative (CTR × 0.7, CVR × 0.8), balanced (× 1), optimistic (CTR × 1.2, CVR × 1.1).

## Plan
Maximise Σ contribution subject to Σ price ≤ budget, at most one slider per page (A/B/C are shares of
the same slot), only available items, items with non-positive contribution never chosen,
`must_include` forced in, `exclude` / `platforms` / `min_roas` respected. This is a multiple-choice
knapsack, solved **exactly** by dynamic programming on a 100 000-toman grid (prices rounded up, so cost is
never under-counted). Exactness is tested against brute force. Every not-chosen item gets a reason.

`POST /api/v2/media/plan` evaluates all three scenarios, stores the run (in `budget_optimization_runs`,
`opt_id` prefix `MPL-`, `inputs.kind = media_plan`), writes an audit event, and `MediaPlanAgent` creates one
PENDING recommendation. Approval only changes its status; nothing is booked on any platform.

## Limits
* Every number is an estimate from the rate card's assumptions; with the sample card, only the method is
  demonstrated. Real rate cards and measured CTR/CVR from past campaigns are needed for decisions.
* Items are treated as independent; overlap between audiences of two placements is not modelled.
* Attributed orders are not proven incremental except through the `incrementality` field.

## Reading the numbers
* **ROAS (بازده هزینه‌ی تبلیغ)** = ad-driven sales ÷ ad cost. Sales are not profit: with gross margin m the
  ad pays for itself only when ROAS ≥ 1/m (break-even ROAS; 3.33 at 30 %). The plan maximises
  contribution, not ROAS, because a lower-ROAS placement with much larger sales can earn more.
* **Sliders A/B/C**: compare the cost per 1,000 real views (CPM). B and C are often cheaper per view but
  give 2× / 4× fewer views; with enough budget A can still win on total contribution.

## Finding keywords
Snapp Market's own suggestions and top keywords can be read with
`python -m app.connectors.market_check snappmarket --suggest "مایع لباسشویی"` (an order, not volumes), and
`--q "<keyword>" --brand اکتیو` shows where Active appears in that keyword's results today. Search volumes
and keyword prices still come only from the platform's advertising panel.

1. Start from Active's product names and the words customers use in reviews and questions.
2. Type them into each platform's search box and note the suggested completions (manually).
3. Get monthly search volume and the price of each keyword from the platform's advertising panel or account
   manager (Digikala Ads for Digikala); confirm whether keywords are sold at a fixed price
   (first buyer) or by auction — the model above assumes a fixed price per period.
4. Estimate `relevance` honestly: a popular word whose searchers want a different product
   ("washing machine" for a detergent brand) has low relevance and loses money.
5. After a campaign, replace the assumed CTR/CVR with the measured ones.
