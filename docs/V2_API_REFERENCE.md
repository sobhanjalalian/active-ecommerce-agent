# V2 API Reference

Base: `/api/v2`. Every route needs a manager session cookie (401 otherwise). Interactive schema:
`http://localhost:8000/docs`. List routes take `limit` (1–200, default 50) and `offset`; responses are
`{total, items}`.

| Method | Path | Purpose |
|---|---|---|
| GET | /connectors | per-platform, per-capability access status (fetches nothing) |
| POST | /ingestion/collect | `{capability, platforms?}` — run collectors independently; unavailable ones recorded |
| GET | /digikala/status | is Digikala public collection enabled; status of each public capability (fetches nothing) |
| GET | /digikala/search | `q` (search text) **or** `category` (slug, e.g. category-shampoo), `page`, `pages` (1–5). Any brand. Returns normalised items (toman), nothing stored; audited |
| GET | /digikala/products/{id} | one product page (`123456` or `dkp-123456`); nothing stored; audited |
| POST | /digikala/collect | `{capability: products/prices/availability/promotions, q? \| category? \| product_ids?, page?, pages?}` — stores observations with origin LIVE through validation/quarantine/promotion detection |
| GET | /media/rate-card | sample rate card (SIMULATED), placement types, scenario assumptions |
| POST | /media/evaluate | `{gross_margin?, scenario?, items?}` — per banner/keyword: impressions, clicks, orders, revenue, contribution, ROAS, CPM, CPC, break-even CTR |
| POST | /media/keywords | same body — keywords ranked, verdict buy / skip / unavailable |
| POST | /media/plan | `{budget, scenario?, gross_margin?, platforms?, must_include?, exclude?, min_roas?, items?}` — best mix within budget for 3 scenarios; stored (`MPL-…`) + PENDING recommendation of the media agent |
| POST | /ingestion/import | multipart: `file` (.csv/.xlsx/.json, ≤ UPLOAD_MAX_MB), `dataset`, `origin` (IMPORTED or SIMULATED), `platform?` |
| GET | /ingestion/datasets | accepted datasets, file types, origins |
| GET | /ingestion/runs | run history; filters `platform`, `status` |
| GET | /data-quality/quarantine | rejected rows with reasons and raw payload; filter `run_id` |
| GET | /promotions | filters `platform`, `status`, `product_id`, `breach_only`; `sort` (±last_seen_at, first_seen_at, discount_pct, platform) |
| GET | /promotions/{id}/history | promotion + its events + its price observations (for the chart); list items carry the product `title` |
| GET | /products/{product_id}/cross-platform | active discount of one product on each platform |
| GET | /keywords | latest look at every (shop, search word): brand's best rank, leader, changes since the look before; filters `platform`, `keyword` |
| GET | /keywords/history | `platform`, `keyword` (required), `limit`: the brand's best rank at each look, oldest first; 404 when nothing is recorded |
| GET | /placements | latest look at each shop's slots: the brand's share per placement type, and changes since the look before; filter `platform` |
| GET | /placements/history | `platform` (required), `limit`: the brand's slots at each look, oldest first; 404 when nothing is recorded |
| GET | /analytics/media-kpis | `group_by` platform/campaign/total, `platform`, `date_from`, `date_to` |
| POST | /budgets/optimize | `{total_budget, level, scenario, date_from?, date_to?, include_platforms?, overrides?}` |
| GET | /budgets/runs | stored optimization runs |
| GET | /budgets/scenarios | scenario assumptions |
| POST | /agents/run | `{agents: ["promotion"]}` |
| GET | /recommendations | filters `status`, `agent` |
| POST | /recommendations/{id}/approve | `{edited_action?, note?}`; decider = session user |
| POST | /recommendations/{id}/reject | `{note?}` |
| GET | /audit | audit log; filter `action` |
| GET | /sample/status | row counts: product_observations, promotions, discount_policies, media_performance |
| POST | /sample/load | load the SIMULATED sample from the workbook once; `{loaded, runs}` or `{loaded: false, reason}` |
| GET | /market/snapshots | dated public market checks: `[{date, source, checks}]` (read-only, outside the demo) |
| GET | /market/snapshots/{date} | one `summary.json`; `date` must be `YYYY-MM-DD`, 404 if absent |
| GET | /market/brands | days with a brand collection (`daily_collect`), newest first |
| GET | /market/brands/{date} | shelf, price, discount and stock of Active against every brand per shop; 404 if absent |
| GET | /market/ads | days with banner or search-rank files (`daily_all`), newest first |
| GET | /market/ads/{date} | banners per brand (A/B/C, brand row, store banners, view share) and search ranks per word, each against the day before; buy-or-not label per word; plain-Persian sentences (`insights`); `kpi`; `run` = that day's `run.json` or null. 404 if absent |
| GET | /market/agent | market agent: `brief` (latest run's report: headline, created, unchanged, suppressed, good, issues_open, issues_fixed, followups, kpi, tool_calls, llm), `latest_run` (full `scrape_runs` row), `runs` (last 20, slim: status, trigger, issues_open, issues_fixed, created), `pending` (agent `market` items waiting), `decided` (last 20 decisions), `stale` (NO_FRESH_RUN issue after 30 h without a good run, else null), `last_ok_at` |
| POST | /market/agent/run | the agent looks again at the latest run (no scraping); audited `market_agent.run`; returns the brief. 404 if no run yet |
| GET | /market/collect | the collector's state: `times` (daily slots), `next_slot`, `running` (lock holder: pid, host, started, or null), `current_run`, `requested` (a pending panel request or null), `collector` (heartbeat with `alive`, or null when never seen), `decision` (`run`, `trigger`, `why`, `why_fa`, `slot`, `next_try`) |
| POST | /market/collect | collect now: 409 if a run is going; with a live collector it leaves a request that starts within a minute (`how: collector`), otherwise the server starts `daily_all --trigger panel` itself (`how: backend`); audited `collect.request` |
| GET | /market/brand-agent | brand agent: `brief` (findings with cause and action for every factor: presence, share, assortment, price, discount, stock, shelf, trend, Okala stores, search, data; `strengths`, `scorecard`, `plan`, `stores`, `counts`, `by_factor`, `followups`, `created`, `suppressed`), `run`, `pending` (agent `brand`), `decided`, `stale`, `newest_day` |
| POST | /market/brand-agent/run | the brand agent looks again at the newest day with brand files (no scraping); brief on that day's run and in `brand_brief.json`; audited `brand_agent.run`. 404 if no brand collection |

Errors: 400 bad input · 401 no session · 404 not found · 409 decision on a non-pending item ·
413 file too large · 415 unsupported file · 422 schema validation.

## Example
```powershell
curl.exe -c c.txt -H "Content-Type: application/json" -d '{\"email\":\"admin@active.local\",\"password\":\"...\"}' http://localhost:8000/api/auth/login
curl.exe -b c.txt -F file=@perf.csv -F dataset=media_performance -F origin=IMPORTED http://localhost:8000/api/v2/ingestion/import
curl.exe -b c.txt -H "Content-Type: application/json" -d '{\"total_budget\": 500000000}' http://localhost:8000/api/v2/budgets/optimize
```
