# V2 Architecture

## Layers and where they live

| Layer (brief §4) | Module | Notes |
|---|---|---|
| Data sources / collection | `app/connectors/` (`base.py`, `platforms.py`, `http.py`) | one contract, three connectors, polite HTTP |
| Internal data import | `app/ingestion/readers.py` | CSV / XLSX / JSON only |
| Raw data & evidence | `raw_records` table | payload stored exactly as received, before validation |
| Validation | `app/ingestion/datasets.py` | typed rules per dataset; issues, never coercion |
| Quarantine | `quarantined_records` table | every rejected row + reasons, linked to its raw row |
| Normalization | `app/ingestion/datasets.py` → normalized tables | one schema for all platforms |
| Product matching | `product_id` on observations (import-provided) + V1 `core/matching.py` | V2 catalogue matcher: **next phase** |
| Storage | `app/db.py` (SQLAlchemy Core) + `migrations/` (Alembic) | SQLite default, PostgreSQL via `DATABASE_URL` |
| Snapshots & change detection | `product_observations` (append-only, time-stamped) + `app/intelligence/promotions.py` | promotion events = detected changes |
| Monitoring & intelligence | `app/intelligence/promotions.py` | cap compliance, cross-platform comparison |
| Analytics | `app/analytics/kpi.py` | pure KPI functions |
| Agentic decision | `app/agents/agents.py` | orchestrator + promotion & budget agents, tool sandbox |
| Budget optimization | `app/optimization/budget.py` (pure) + `inputs.py` (I/O) | exact KKT solution |
| Human approval | `app/agents/recommendations.py` | PENDING → APPROVED / EDITED / REJECTED / SUPERSEDED |
| Governance | `app/governance.py` | system-wide audit log with secret redaction |
| API | `app/api_v2.py` mounted at `/api/v2` by `api/main.py` | thin routes |
| Dashboard | `frontend/` (V1 pages) | V2 pages **blocked**: Node not installed |

```
Connectors ─┐                          ┌─► promotions (+events) ─► PromotionAgent ─┐
File import ┴► ingestion_runs ─► raw_records ─► validate ─┬─► normalized tables     ├─► recommendations ─► manager decision ─► audit
                                                          └─► quarantined_records   │
media_performance_daily ─► KPI engine ─► optimizer inputs ─► optimizer (3 scenarios) ─► BudgetAgent ┘
```

## Architecture decisions

**D1 — V2 beside V1, not a rewrite.** V1 (`api/`, `core/`) is a tested demo built around the sample
workbook's scenario clock. Rewriting it would risk the 81 passing tests for no business gain. V2 is a new
package `app/` with real timestamps, mounted under `/api/v2` in the same FastAPI app and behind the same
login. The brief's `backend/app/...` layout is followed inside `app/` without moving V1.

**D2 — One schema source + Alembic.** All V2 tables are declared once in `app/db.py`; migrations are
generated from it. V1's case store stays on its own SQLite file (`cases.db`); migrating V1 cases into V2
tables is not needed yet and would change V1 behaviour, so no V1 data is moved or lost.

**D3 — SQLite by default, PostgreSQL supported.** Local Windows runs need nothing extra. The same code and
migration run on PostgreSQL (`DATABASE_URL=postgresql+psycopg://...`). Verified on SQLite in tests;
PostgreSQL run is prepared (`V2_TEST_DATABASE_URL`) but was **not executed** in this delivery because the
Docker daemon was not running.

**D4 — No Celery/Redis yet.** The expected load (a few imports and collections per hour) fits the
existing in-process scheduler and synchronous requests. A queue adds two services to operate for no
measured need. Revisit when a collection run exceeds the HTTP timeout or several workers are needed.

**D5 — Connectors return status, not data, when they cannot collect.** No private API contract and no
verified public page structure were available, so no endpoint or HTML selector is guessed. Each
capability reports `NOT_CONFIGURED`, `AUTH_REQUIRED` or `UNSUPPORTED` with the reason; parsers plug in
through `app.connectors.base.PARSERS`. The first one is Digikala's catalogue JSON parser
(`digikala_public.py`), off by default and fail-closed (`ParseError` → no data) until verified live.

**D6 — Deterministic numbers, no LLM.** Every number (discount, KPI, allocation) comes from tested code.
No LLM is called anywhere in V2; agents report `llm_tokens: 0`.

**D7 — Exact optimizer instead of a generic solver.** The objective is separable and concave, so the
optimum is found exactly from the KKT conditions (SciPy `brentq` for the budget multiplier). This is
easier to explain to a manager ("every line is funded until its marginal return equals X") and to test.

**D8 — Data origin on every record.** `LIVE` (collected by a connector), `IMPORTED` (uploaded internal
report), `SIMULATED` (sample data). An upload can never be `LIVE`; an optimisation that uses any simulated
row is labelled `SIMULATED`.
