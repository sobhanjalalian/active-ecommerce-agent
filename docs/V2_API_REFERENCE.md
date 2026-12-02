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

Errors: 400 bad input · 401 no session · 404 not found · 409 decision on a non-pending item ·
413 file too large · 415 unsupported file · 422 schema validation.

## Example
```powershell
curl.exe -c c.txt -H "Content-Type: application/json" -d '{\"email\":\"admin@active.local\",\"password\":\"...\"}' http://localhost:8000/api/auth/login
curl.exe -b c.txt -F file=@perf.csv -F dataset=media_performance -F origin=IMPORTED http://localhost:8000/api/v2/ingestion/import
curl.exe -b c.txt -H "Content-Type: application/json" -d '{\"total_budget\": 500000000}' http://localhost:8000/api/v2/budgets/optimize
```
