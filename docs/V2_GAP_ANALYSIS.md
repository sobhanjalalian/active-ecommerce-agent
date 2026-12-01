# V2 Gap Analysis — Active Ecommerce Agent

Audit date: 2026-11-30. Baseline commit: `495770c` (V1 + review fixes).

## 1. Baseline test results (before any V2 change)

`python -m pytest -q tests` → **81 passed, 0 failed** (≈50 s, one Starlette/httpx deprecation warning).

| File | Tests |
|---|---|
| tests/test_day1.py | 30 |
| tests/test_operations.py | 19 |
| tests/test_auth_pipeline.py | 17 |
| tests/test_day2.py | 9 |
| tests/test_api_and_notebook.py | 6 |

`python -m core.acceptance` → **18/18** acceptance tests of the workbook's «آزمون‌ها» sheet pass.

## 2. Existing architecture

```
data/active_sample.xlsx ──► core/ingest.py (Excel Table reader, cutoff, quarantine of test sheets)
                              │
        ┌─────────────────────┼──────────────────────────────┐
        ▼                     ▼                              ▼
core/rules.py          core/features.py + models.py   core/matching.py
(realization, budget,  + experiment.py                (title ↔ reference product)
 discount caps,        (transfer-learning study)
 freshness, media)
        │
        ▼
core/monitor.py ─► core/cases.py (SQLite case store, state machine)
                         │
                         ▼
                   core/agent.py (rule-based prioritisation, 6 read-only tools, drafts only)
                         │
                   core/pipeline.py (7 stages, run history)   core/budget.py (hypotheses + draft)
                         │
api/ops.py, api/service.py (plain functions) ─► api/main.py (FastAPI, 33 routes, AuthGate)
                         │
frontend/ (React, prebuilt into frontend/dist; rebuild with `node build.mjs` when the UI changes)
```

* Size: ~3,700 lines of Python (api + core + tests), ~1,950 lines of JSX.
* Storage: one SQLite file `data/runtime/cases.db`; tables are created ad hoc with `CREATE TABLE IF NOT EXISTS`; **no migrations**.
* Time model: a continuous *scenario hour* inside the workbook, not real timestamps.

## 3. Feature status

### Implemented (and tested against the sample workbook)
* Workbook ingestion with Table bounds, revision handling, cutoff (`core/ingest.py`, test_day1).
* Deterministic rules: sales realization, discount-budget and media-budget usage, discount-cap checks with policy priority and expiry, observation freshness (`core/rules.py`).
* Offer-title ↔ reference product matching on model/weight/unit/pack size (`core/matching.py`).
* Case store with state machine, idempotent evidence, approval → referral, human-only close (`core/cases.py`).
* Rule-based prioritisation agent with a tool trace, 0 LLM tokens (`core/agent.py`).
* 7-stage pipeline with run history and stop-on-failure (`core/pipeline.py`).
* Manager login (password / Google ID token), signed session cookie, logout revocation (`api/auth.py`).
* Transfer-learning experiment with paired bootstrap significance (`core/experiment.py`).

### Partially implemented
* Budget: hypotheses and a single "hold remaining media budget" draft (`core/budget.py`); **no optimisation, no scenarios, no forecast of returns**.
* Media monitoring: compares an account's media report against an independent check inside the workbook; no placements, banners, keywords or cross-sell entities.
* Authorization: exactly one role (e-commerce manager). No Admin/Analyst/Read-only roles.
* Audit: case events are an audit trail for cases only; no system-wide audit log.

### Simulated
* **All data** comes from `data/active_sample.xlsx`, a bootcamp fixture with a fictitious scenario clock. Nothing is live.
* Internal referrals to account specialists are simulated records.
* Evidence URIs are `fixture://…`.

### Missing (relative to the V2 brief)
* Platform connectors (Digikala, Snapp Market, Okala), connector capability/status model.
* Raw-data layer, validation with quarantine, ingestion run history for external data, data lineage.
* Generic CSV/XLSX/JSON import of internal reports.
* Promotion entity with first/last seen and change history; cross-platform comparison.
* Media placements, banner detection, keyword rankings, cross-sell observations.
* Media KPI engine (CTR/CPC/CPM/ROAS) with attribution method and real/estimated separation.
* Budget optimizer, scenarios, forecast evaluation for spend → revenue.
* Agent orchestrator, recommendation schema shared by agents, approval of non-case recommendations.
* PostgreSQL, Alembic, Docker, worker/scheduler infrastructure, RBAC, rate limiting.

## 4. Technical debt
* Business logic and persistence are mixed inside `CaseStore` and `api/ops.py` (raw SQL strings throughout).
* Schema is created implicitly by several modules (`cases`, `pipeline`, `budget`) — no single schema source.
* Everything is keyed to the workbook's scenario hour, so V1 modules cannot consume real timestamped data without an adapter.
* ~~The frontend cannot be rebuilt here (no Node)~~ — resolved: `frontend/build.mjs` (esbuild) rebuilds `frontend/dist`; Node is needed only by whoever changes the UI.
* `api/ops.py` relies on one process-wide lock and one SQLite connection; fine for a demo, not for multiple workers.

## 5. Security issues
| Issue | Severity | Status |
|---|---|---|
| Default demo password `Active@1405` works when `.env` is absent | High for production | Documented; V2 adds a production guard (refuse default password when `APP_ENV=production`) |
| PBKDF2 with a static salt | Medium | Acceptable for one env-provided account; replace when real user table exists |
| No RBAC — every session is a manager | Medium | Open (Phase 9) |
| No rate limiting except login lockout (in-memory) | Medium | Open |
| No file upload yet (V2 adds one) — needs type/size limits | — | Addressed in V2 import endpoint |
| CSRF: cookie `SameSite=Lax` + JSON bodies; no CSRF token | Low | Acceptable for same-site SPA; revisit if cross-site embedding is needed |
| Cookie not `Secure` | Medium in production | V2 sets `Secure` when `APP_ENV=production` |

## 6. Recommended refactoring (low-risk path)
1. **Do not move V1.** Keep `api/` and `core/` working and tested; add V2 as a new package `app/` mounted under `/api/v2`.
2. One schema source for V2 (`app/db.py`, SQLAlchemy Core) with **Alembic** migrations; SQLite by default, PostgreSQL via `DATABASE_URL`.
3. Connectors behind one interface that returns an explicit access status instead of data when a capability is unavailable.
4. Validation + quarantine as a separate step between raw storage and normalized tables.
5. Pure, deterministic engines (KPI, optimizer) with no I/O, so they are unit-testable.

## 7. V2 implementation plan (this delivery and next)
| Phase | Scope | This delivery |
|---|---|---|
| 0 Audit | this document | done |
| 1 Core | `app/config.py`, connector interface, data-origin labels | done |
| 2 Data infra | SQLAlchemy schema, Alembic, raw/quarantine/runs, validation, normalization, snapshots/change detection for promotions | done (SQLite + PostgreSQL-ready) |
| 3 Connectors | 3 connectors with honest status; polite public HTTP client (robots.txt, rate limit, retry); file import | done; public catalogue collectors for Digikala (not verified live), **Okala and Snapp Market (verified live 2026-12-01, no login)**; all off by default. Fixed re-runnable market checks in `market_checks/` |
| 4 Intelligence | promotions + history + cap check; media placements and keywords | promotions done; banners (slider A/B/C, carousel, store) + keywords planned from a rate card (SIMULATED sample) — done; cross-sell **next** |
| 5 Analytics | media KPI engine with attribution | done |
| 6 Agents | recommendation schema, promotion + budget agents, approval | done (2 agents); others next |
| 7 Budget | optimizer, constraints, 3 scenarios, approval | done |
| 8 Frontend | V2 pages | done (alpha.6): promotions, budget allocation, media plan, real market (outside the demo), sample loader; dist rebuilt with `node build.mjs` |
| 9 Production | Docker, compose, docs | Dockerfile/compose written; RBAC, rate limiting next |

> Sections 1–6 describe the codebase as audited **before** V2 (kept for the record). The current status of each
> capability is in `docs/V2_CHANGELOG.md`; the table above is kept up to date.
