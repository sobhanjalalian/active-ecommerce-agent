# V2 Security

| Control | Status | Where |
|---|---|---|
| Default demo password refused in production (`APP_ENV=production`) | done | `api/auth.py: password_login` |
| Secure (HTTPS-only) session cookie in production | done | `api/main.py: _session_response` |
| HttpOnly, SameSite=Lax, HMAC-signed session; server-side revocation on logout | done (V1 + review fix) | `api/auth.py` |
| Login brute-force lock (5 failures / 60 s) | done (in-memory, per process) | `api/auth.py` |
| All `/api/v2` routes behind the session gate | done | `api/auth.py: AuthGate` |
| Decider of approvals taken from the session, never the body; agents cannot decide | done | `app/agents/recommendations.py` |
| Upload: extension allow-list, content check (xlsx zip, UTF-8 CSV, JSON shape), size limit | done | `app/api_v2.py`, `app/ingestion/readers.py` |
| Uploaded data can never be labelled LIVE | done | `app/ingestion/runner.py` |
| SQL injection: SQLAlchemy bound parameters only in V2 | done | `app/` |
| Secrets from env / `.env` (never committed); audit detail redacts password/token/secret keys | done | `app/config.py`, `app/governance.py` |
| Scraping safety: robots.txt, rate limit, identifiable UA, no CAPTCHA/auth bypass | done | `app/connectors/http.py` |
| CORS: only the dev UI origin | unchanged from V1 | `api/main.py` |
| RBAC (Admin / Manager / Analyst / Read-only) | **not implemented** — single manager role | next phase |
| General API rate limiting | **not implemented** | next phase (reverse proxy or middleware) |
| CSRF token | not implemented; mitigated by SameSite=Lax + JSON bodies (multipart import is same-site only) | review if cross-site use is needed |
| Per-user password hashing with random salts | not applicable until a users table exists | next phase |
| HTTPS termination | deployment responsibility (reverse proxy) | `docs/V2_DEPLOYMENT.md` |
| Backups | documented | `docs/V2_OPERATIONS.md` |
