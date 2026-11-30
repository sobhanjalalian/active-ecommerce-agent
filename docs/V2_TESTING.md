# V2 Testing

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests                 # everything, offline
.\.venv\Scripts\python.exe -m pytest -q tests -k v2           # V2 only
.\.venv\Scripts\python.exe -m pytest -q tests -m live         # opt-in network checks (none collect data)
```

Run on PostgreSQL (the schema of that database is dropped for each test):
```powershell
docker run -d --rm --name active-pg-test -e POSTGRES_PASSWORD=test -e POSTGRES_DB=active -p 55432:5432 postgres:16-alpine
$env:V2_TEST_DATABASE_URL = "postgresql+psycopg://postgres:test@localhost:55432/active"
.\.venv\Scripts\python.exe -m pytest -q tests -k v2
```

## Results of this delivery
* Baseline before V2: 81 passed.
* After V2: **119 passed, 1 deselected (opt-in live)** on SQLite — 81 V1 + 38 V2, no V1 test changed.
* PostgreSQL: **not run** (Docker daemon not running on the build machine).

| File | Covers |
|---|---|
| test_v2_connectors.py (10) | contract, NOT_CONFIGURED/AUTH_REQUIRED/UNSUPPORTED, robots.txt, 429 retry → RATE_LIMITED, 403 → AUTH_REQUIRED, changed HTML → ERROR, LIVE storage, platform isolation |
| test_v2_ingestion.py (8) | quarantine reasons (7 kinds), unknown ≠ 0, idempotent re-import, upload never LIVE, CSV/XLSX/JSON readers, promotion lifecycle, suspicious reference price, cap compliance, cross-platform |
| test_v2_kpi_and_optimizer.py (15) | KPI formulas, zero/missing denominators, partial coverage, the 10 optimizer cases, unprofitable spend, origin propagation |
| test_v2_api.py (5) | auth required, full HTTP flow incl. approval & audit, stale-data path, upload limits, production password guard |

All external HTTP is mocked with `httpx.MockTransport`; tests need no internet.
Not yet covered: browser E2E for V2 pages (pages not built), load/performance tests, scheduler for V2 collection.
