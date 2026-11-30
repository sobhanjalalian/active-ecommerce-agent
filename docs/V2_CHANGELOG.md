# V2 Changelog and Capability Status

## 2.0.0-alpha.2 — 2026-11-30
### Added
Digikala public catalogue collector (`app/connectors/digikala_public.py`): search, category listing and
product page for any query, normalised to toman; registered for search_results / products / prices /
availability / promotions. **Off by default**; not verified against the live site.
Routes `GET /api/v2/digikala/status`, `GET /api/v2/digikala/search`, `GET /api/v2/digikala/products/{id}`,
`POST /api/v2/digikala/collect`. Manual check `python -m app.connectors.digikala_check`.
`tests/test_v2_digikala.py` (20 tests, synthetic fixtures).

## 2.0.0-alpha.1 — 2026-11-30
First V2 delivery: Phases 0–3 foundation, promotion intelligence, KPI engine, budget optimizer, two agents,
approval workflow, V2 API. V1 is unchanged and all 81 V1 tests still pass. Total: 119 passed.

### Added
`app/` (config, connectors, ingestion, intelligence/promotions, analytics/kpi, optimization, agents,
governance, api_v2) · `migrations/` + `alembic.ini` · `Dockerfile`, `docker-compose.yml`, `.dockerignore` ·
`pytest.ini` · 38 V2 tests · 13 `docs/V2_*.md` · V2 section in `.env.example` and `requirements.txt`.

### Changed
`api/main.py` mounts `/api/v2`; session cookie `Secure` in production. `api/auth.py` refuses the demo
password when `APP_ENV=production`.

## Capability status (evidence = code + tests)

| Capability | Status | Code | Tests |
|---|---|---|---|
| Gap analysis & baseline | IMPLEMENTED AND TESTED | docs/V2_GAP_ANALYSIS.md | baseline 81 passed |
| Connector contract + 3 connectors | IMPLEMENTED AND TESTED | app/connectors/ | test_v2_connectors (10) |
| Connector status in API | IMPLEMENTED AND TESTED | GET /api/v2/connectors | test_v2_api |
| Official platform APIs | BLOCKED BY EXTERNAL ACCESS | structure ready; no contract/credentials | status tests |
| Public web collection framework (robots, rate limit, retry, UA) | IMPLEMENTED AND TESTED (mocked) | app/connectors/http.py | test_v2_connectors |
| Public page parsers for Digikala / Snapp Market / Okala | NOT IMPLEMENTED (needs verified page structure + confirmation of permitted use) | PARSERS registry | — |
| Internal CSV/XLSX/JSON import | IMPLEMENTED AND TESTED | app/ingestion/ | test_v2_ingestion, test_v2_api |
| Raw storage, validation, quarantine, run history, lineage | IMPLEMENTED AND TESTED | app/ingestion/runner.py | test_v2_ingestion |
| Idempotent re-import / partial-failure isolation | IMPLEMENTED AND TESTED | runner.py | both |
| PostgreSQL + Alembic | IMPLEMENTED; SQLite TESTED; PostgreSQL NOT RUN | app/db.py, migrations/ | conftest (V2_TEST_DATABASE_URL) |
| Promotion tracking, change detection, history, cap check, cross-platform | IMPLEMENTED AND TESTED | app/intelligence/promotions.py | test_v2_ingestion |
| Media placements, banner detection (OCR), keyword ranking, cross-sell | NOT IMPLEMENTED | — | — |
| Media KPI engine with attribution & coverage | IMPLEMENTED AND TESTED | app/analytics/kpi.py | test_v2_kpi_and_optimizer |
| Sales / profitability KPIs (gross sales, margin, incremental) | PARTIALLY IMPLEMENTED (V1 sales realization only; no V2 sales dataset) | core/rules.py | V1 tests |
| Budget optimizer, constraints, 3 scenarios, explanation | IMPLEMENTED AND TESTED | app/optimization/ | 10 required cases |
| Forecast model evaluation (MAE/RMSE/WAPE/bias) for spend→revenue | NOT IMPLEMENTED (response curve is a stated assumption) | — | — |
| Agent orchestrator + recommendation schema + tool sandbox | IMPLEMENTED AND TESTED | app/agents/ | test_v2_api |
| Promotion agent, Budget agent | IMPLEMENTED AND TESTED | app/agents/agents.py | test_v2_api |
| Media / Search / Matching / Performance agents | NOT IMPLEMENTED | — | — |
| Human approval (approve / edit / reject, audit) | IMPLEMENTED AND TESTED | recommendations.py | test_v2_api |
| System-wide audit log with redaction | IMPLEMENTED AND TESTED | app/governance.py | test_v2_api |
| RBAC (4 roles), general rate limiting | NOT IMPLEMENTED | — | — |
| Production password guard, Secure cookie, upload limits | IMPLEMENTED AND TESTED | api/auth.py, app/api_v2.py | test_v2_api |
| Scheduled V2 collection, Celery/Redis | NOT IMPLEMENTED (decision D4: not needed yet) | — | — |
| Dockerfile / docker-compose | IMPLEMENTED, NOT BUILT OR RUN | Dockerfile, docker-compose.yml | — |
| V2 dashboard pages (18 pages) | BLOCKED (Node not installed; frontend cannot be rebuilt) | — | — |
| Data shown with origin labels (LIVE / IMPORTED / SIMULATED) | IMPLEMENTED AND TESTED in API | app/config.py DataOrigin | test_v2_kpi_and_optimizer, test_v2_api |

## What is needed from you to go further
1. **Node.js** on the machine (to build the V2 dashboard pages).
2. **Docker Desktop running** (to verify PostgreSQL and the compose stack).
3. **Platform access**: API documentation + tokens for the Active seller/advertiser accounts, and written
   confirmation of which public pages may be collected automatically.
4. **Real internal reports** (media spend, impressions, clicks, attributed sales with method, margins) to
   replace sample data; everything imported today is labelled by its stated origin.
