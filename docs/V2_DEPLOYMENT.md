# V2 Deployment

## Local (Windows, no Docker)
```powershell
.\run.bat
```
Creates `.venv`, installs requirements, runs all tests (the server does not start if one fails), then serves
http://localhost:8000. The V2 database is SQLite at `data/runtime/v2.db`, migrated automatically on first use.

## Docker Compose (PostgreSQL)
```powershell
Copy-Item .env.example .env      # then set ACTIVE_ADMIN_PASSWORD, SESSION_SECRET, POSTGRES_PASSWORD
docker compose up -d --build
docker compose logs -f backend
```
The backend container runs `alembic upgrade head` before starting and has a health check on `/api/health`.
Status: **files written, not built or run in this delivery** (Docker daemon was not running).

## Production checklist
* `APP_ENV=production` (refuses the demo password, sets the cookie `Secure`).
* Strong `ACTIVE_ADMIN_PASSWORD` and `SESSION_SECRET` from a secret manager.
* TLS-terminating reverse proxy (nginx/Caddy) in front; forward `X-Forwarded-*` (uvicorn runs with `--proxy-headers`).
* PostgreSQL with automated backups (see Operations).
* `HTTP_CONTACT` set before enabling any public collector.
