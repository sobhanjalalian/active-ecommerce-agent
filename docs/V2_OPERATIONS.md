# V2 Operations

## What to watch
| Signal | Where |
|---|---|
| Connector status per capability | `GET /api/v2/connectors` |
| Ingestion runs, counts, retries, access status | `GET /api/v2/ingestion/runs` |
| Rejected rows and reasons | `GET /api/v2/data-quality/quarantine` |
| Stale active promotions | `GET /api/v2/promotions?status=ACTIVE` → `freshness` |
| Pending decisions | `GET /api/v2/recommendations?status=PENDING` |
| Who did what | `GET /api/v2/audit` |
| Liveness | `GET /api/health` |

Logs: Python `logging` loggers `active.ingestion`, `active.scheduler` (stdout in Docker).
Not yet available: metrics endpoint (latency, job durations), error tracking service.

## Routine tasks
* **Import an internal report:** `POST /api/v2/ingestion/import` with `origin=IMPORTED` (real) or `SIMULATED` (sample).
* **Fix rejected rows:** read the quarantine reasons, correct the source file, import again (already stored rows are skipped).
* **Run agents:** `POST /api/v2/agents/run`.

## Backup and recovery
PostgreSQL:
```powershell
docker compose exec db pg_dump -U active -Fc active > backup_$(Get-Date -Format yyyyMMdd).dump
docker compose exec -T db pg_restore -U active -d active --clean < backup_YYYYMMDD.dump
```
SQLite: stop the server and copy `data/runtime/v2.db` and `data/runtime/cases.db`.
Keep `SESSION_SECRET` with the backup's secrets, not with the dump.
