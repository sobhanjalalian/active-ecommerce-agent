# V2 API Reference

Base: `/api/v2`. Every route needs a manager session cookie (401 otherwise). Interactive schema:
`http://localhost:8000/docs`. List routes take `limit` (1–200, default 50) and `offset`; responses are
`{total, items}`.

| Method | Path | Purpose |
|---|---|---|
| GET | /connectors | per-platform, per-capability access status (fetches nothing) |
| POST | /ingestion/collect | `{capability, platforms?}` — run collectors independently; unavailable ones recorded |
| POST | /ingestion/import | multipart: `file` (.csv/.xlsx/.json, ≤ UPLOAD_MAX_MB), `dataset`, `origin` (IMPORTED or SIMULATED), `platform?` |
| GET | /ingestion/datasets | accepted datasets, file types, origins |
| GET | /ingestion/runs | run history; filters `platform`, `status` |
| GET | /data-quality/quarantine | rejected rows with reasons and raw payload; filter `run_id` |
| GET | /promotions | filters `platform`, `status`, `product_id`, `breach_only`; `sort` (±last_seen_at, first_seen_at, discount_pct, platform) |
| GET | /promotions/{id}/history | promotion + its events |
| GET | /products/{product_id}/cross-platform | active discount of one product on each platform |
| GET | /analytics/media-kpis | `group_by` platform/campaign/total, `platform`, `date_from`, `date_to` |
| POST | /budgets/optimize | `{total_budget, level, scenario, date_from?, date_to?, include_platforms?, overrides?}` |
| GET | /budgets/runs | stored optimization runs |
| GET | /budgets/scenarios | scenario assumptions |
| POST | /agents/run | `{agents: ["promotion"]}` |
| GET | /recommendations | filters `status`, `agent` |
| POST | /recommendations/{id}/approve | `{edited_action?, note?}`; decider = session user |
| POST | /recommendations/{id}/reject | `{note?}` |
| GET | /audit | audit log; filter `action` |

Errors: 400 bad input · 401 no session · 404 not found · 409 decision on a non-pending item ·
413 file too large · 415 unsupported file · 422 schema validation.

## Example
```powershell
curl.exe -c c.txt -H "Content-Type: application/json" -d '{\"email\":\"admin@active.local\",\"password\":\"...\"}' http://localhost:8000/api/auth/login
curl.exe -b c.txt -F file=@perf.csv -F dataset=media_performance -F origin=IMPORTED http://localhost:8000/api/v2/ingestion/import
curl.exe -b c.txt -H "Content-Type: application/json" -d '{\"total_budget\": 500000000}' http://localhost:8000/api/v2/budgets/optimize
```
