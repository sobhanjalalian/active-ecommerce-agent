# V2 Changelog and Capability Status

## Unreleased — 2026-12-04
### Added
- Automatic collection without a fixed clock: `app/connectors/collector.py` decides when to collect (slots 08:30, 13:00, 19:00 from `market_checks/daily.json` `"schedule"` or `COLLECT_TIMES`), makes up missed slots, retries partial, failed or interrupted runs 30 min later (at most 2 more times per slot) and never collects a slot twice, whoever started the run.
- Docker service `collector` (`docker compose up -d`) running the collector loop, with a heartbeat healthcheck; backend and db restart on their own.
- Runs are recorded as `running` from their first second; a run cut off by shutdown, sleep or a closed window turns `interrupted` with an issue in the panel.
- The run lock records its owner (pid, host, started); a dead owner on the same machine frees it at once.
- Weekly zip backup (`backups/`, newest 8 kept): last 7 days of files and every database table.
- `python -m app.db_copy SOURCE_URL [TARGET_URL]`: copies the SQLite database into PostgreSQL; safe to run twice.
- `GET/POST /api/v2/market/collect` and the "Collect now" card on the banner and brand pages.
- `.github/workflows/collect-test.yml`: one manual run on GitHub's servers, to see whether the shops answer a data-centre IP before renting a server.

### Changed
- `run_daily.bat auto` (the Windows schedule) asks the collector instead of always collecting.
- Daily folders, logs and backups are no longer tracked by git (`.gitignore`); 2026-12-01 and 2026-12-02 stay as test samples.

## Unreleased — 2026-12-03
### Added
* **Brand agent: Active against its rivals.** `app/intelligence/brand_health.py` checks every shop and product kind
  factor by factor (presence, shelf share, assortment and official catalogue, price per kg/l, discount frequency and
  depth, stock, list position, change since the day before, search, data quality) and, on Okala, every store
  (`brand_market.store_view`, new `stores` block in `brands-okala.json`: Active absent, core products missing, out of
  stock, dearer than the other stores, rival leading the shelf). Each gap has the numbers, a likely cause, an action and
  the benefit; plus strengths, a scorecard against the leader / main rival and a ranked plan to get ahead.
  `app/agents/brand_agent.py` queues high and medium gaps one by one and the small ones per shop together (agent
  `brand`), with the same dedup, 7-day cooldown after a rejection and 14-day follow-up (solved or not) as the market
  agent. Runs in the `agent` step of `daily_all`; `scrape_runs.agent` now holds `{market, brand}`. Panel: top of
  «وضعیت برند و بازار». API: `GET /market/brand-agent`, `POST /market/brand-agent/run`. Tests: `tests/test_v2_brand_agent.py`.
* **Daily run → market agent → manager.** Each run of `daily_all` now finds its own problems
  (`app/intelligence/run_health.py`: site down, rate limited, empty, site changed, login needed, robots, low volume,
  unknown brands, no fresh run), retries the transient ones once after 3 minutes, stores itself in `scrape_runs`
  (migration 0004, `run_store.py`; every run also in `market_checks/<date>/runs/`), then runs the **market agent**
  (`app/agents/market_agent.py`): rule-based items in the approval queue (Active banner gone, new direct-rival banner,
  banner-share jump, featured row lost, search rank drop or absence, word to buy, rival bought a word, unsolved
  collection problem) with evidence and tool trace, deduplicated across runs, a rejected item not repeated for 7 days,
  approved items followed up for 14 days; optional LLM summary dropped when it invents numbers. Panel: agent section
  on «بنرها و کلمات جست‌وجو» (approve / edit / reject with a note). API: `GET /market/agent`, `POST /market/agent/run`.
  Schedule: twice a day by default (09:00, 17:00), up to four times; one run at a time (lock, exit code 3 when
  skipped). Tests: `tests/test_v2_market_agent.py`.
* **One daily web-scraping run** (`python -m app.connectors.daily_all`, called by `run_daily.bat`;
  `scripts\schedule_daily.bat` registers it as a daily Windows task). Steps: brands → banners → active.ir → comparison.
  A failing step is logged and the rest still run; log in `market_checks/logs/<date>.log`, summary in `run.json`.
  Exit code 0 all ok, 2 partial, 1 all failed. Guide: `docs/SCRAPING.md`.
* **Banner collection** (`app/connectors/banner_sources.py` parsers, `placements_collect.py` CLI): Digikala home
  sliders, fixed banners and the popular-brands row (brand from the «پارتنرشیپ-<brand>» title); Okala home, store and
  search banners, read `--samples` times because B and C rotate (exposure 100/50/25 = A/B/C; brand from the banner name
  or a learned advertiser id, `market_checks/banner_brands.json`). Snapp Market home banners answer 401 without a
  session token: recorded as AUTH_REQUIRED, nothing forced. Digikala's «sponsored brand» rows are reused from the brand
  file. Stored in `media_placements` with `--db`. Verified against the live sites on 2026-12-03; fixtures in
  `tests/fixtures/banners/`.
* **Search ranks per word** (`app/intelligence/search_watch.py`): `keywords-<shop>.json` every day (every brand, absolute
  rank across pages), stored in `keyword_rankings` with `--db`; Digikala autocomplete suggestions next to Snapp Market's.
  A plain buy-or-not label per word (free and Active low / free and Active high / a rival bought it / Active bought it
  / Active absent): a lead for a person, not a price.
* **Day-over-day comparison** (`app/intelligence/daily_compare.py`): banner share per brand today vs. the day before,
  new and gone banners, empty slots, sponsored-row changes, rank moves, new suggested words; fixed-rule sentences in
  simple Persian; `compare.json` + `compare.md` (Persian tables). API `GET /api/v2/market/ads[/{date}]`; panel page
  **بنرها و کلمات جست‌وجو**.
* Tests: `tests/test_v2_banners.py` (31), `tests/test_v2_daily_compare.py` (16, one needs FastAPI).

## Unreleased — 2026-12-02
### Added
* **Brand list (`brand_lexicon.json`, 161 brands, each with a proof)** learned from the brand fields of Okala/Digikala,
  web checks and titles; `app/intelligence/brand_lexicon.py` proposes candidates from `evidence-<platform>.json`.
  Unknown brands: Snapp Market 35% -> 4.3%, Okala 9.7% -> 1.4%, Digikala 9.4% -> 5.0%.
* **Three new product kinds with their own league:** hair conditioner (`hair_conditioner`), hand sanitiser (`sanitiser`),
  bar soap (`soap`). Before, they were all in «other». The snapshots of 2 Dec 2026 were collected again with the new kinds. Surface disinfectant sprays stay in `surface`.
* **«Not a detergent» kind** (insecticide, naphthalene, incense, pads, wire, cloths): kept out of brand leagues.
* **Golden set** (`tests/golden/golden_set.json`) and **data-quality gate** (`app/intelligence/data_quality.py`).
* **Observed media placements** (audit item B6): table `media_placements` (Alembic 0003), dataset `media_placements` for file
  import (`platform, placement_type, page, position, advertiser, title, target_url, image_url, evidence_uri, observed_at`;
  types are the media plan's: slider_a/b/c, carousel, store_banner, keyword, other; a row with neither advertiser nor
  title is quarantined), `GET /api/v2/placements` and `/placements/history`. Per look: the brand's share per type;
  between looks: APPEARED / REMOVED / LOST_TO_RIVAL / WON_FROM_RIVAL per slot (an unreadable banner is never counted as
  lost or won). `plan_check` (pure) compares planned placements with the latest look (OBSERVED / NOT_OBSERVED / NO_LOOK);
  it is not exposed in the API yet. Nothing collects banners automatically: the shops' pages need a browser, so the
  entry is by import (typed or from a screenshot list); screenshots/OCR remain NOT_IMPLEMENTED. These are things seen,
  never what was bought or paid. Pure logic: 8 tests in `tests/test_v2_placements.py`; database/API tests in
  `tests/test_v2_placements_db.py` need SQLAlchemy/FastAPI. No dashboard page yet.
* **Keyword rank tracking** (audit item B7): table `keyword_rankings` (Alembic 0002), dataset `keyword_rankings` for file
  import (columns `platform, keyword, platform_product_id, title, brand, rank, is_sponsored, observed_at`; bad rank, missing
  word, unknown shop, future time and duplicates are quarantined), mapping of the `search_results` capability of the
  connectors into it (the search word comes from the record or, for Digikala, from the request), `GET /api/v2/keywords`
  and `/keywords/history`. Changes between two looks: DROPPED / IMPROVED (3 ranks or more), ENTERED / LEFT (only inside the
  window both looks cover), NEW_LEADER (a rival takes first place). Pure logic in `app/intelligence/keyword_ranks.py`
  (9 tests); database and API tests in `tests/test_v2_keywords_db.py` need SQLAlchemy/FastAPI. No page in the
  dashboard yet and no scheduled collection; the 3-rank threshold is judgement.
* **Product matching across shops (`app/intelligence/product_match.py`)**: decides pair by pair whether two titles are the
  same product, with statuses MATCHED / CANDIDATE / AMBIGUOUS / MISMATCH / UNMATCHED. Barcode (GTIN, check digit verified)
  decides first; without it only an identical signature (kind, size, pack, variant words) is MATCHED, a close one is a
  CANDIDATE for a person; a different colour, size or pack is a MISMATCH; grams against millilitres is never MATCHED.
  Grouping is best-pair-first, so the result does not depend on the order of the input. On the 2 Dec 2026 Active titles
  (45 Okala, 45 Snapp Market, 27 Digikala): 13 products found on two shops (4 MATCHED by title, 9 CANDIDATE), none on all
  three, 91 titles seen on one shop only. Not wired into the ingestion yet (`product_id` still comes from the imported
  file) and the thresholds (0.6) are judgement, not fitted. MATCHED by title is «very likely», not confirmed.
### Fixed
* `compact` dropped the «unknown» row outside the top 14, so the gate read 0% unknown; it now always keeps it.

## 2.0.0-alpha.8 — 2026-12-01
### Added
* **Language model in the agent (optional, off by default).** `core/llm.py` talks to the Anthropic Messages API or
  any OpenAI-compatible API (OpenAI, Google Gemini, OpenRouter) with the standard library only. The rules
  still decide every case; then the model reviews the costliest `LLM_MAX_CASES` cases with the same read-only tools
  (choosing which to call) and ends with `submit_draft`. A guard (`core/llm_agent.py`) keeps the model's draft only
  if its decision equals the rule decision, every number in it appears in a tool result or the rule draft, every
  cited reference was seen, and the safety phrases of the situation are kept; otherwise the rule draft stays and the
  reason is stored in `drafts.llm`. Any API failure keeps the rule drafts.
* **Ask the agent** (`POST /api/ops/agent/ask`, Agent page): a manager's question answered with read-only tools;
  numbers that appear in no tool result are flagged. `GET /api/ops/llm` shows the settings (never the key).
* Panel: model status card, «نوشته‌ی مدل» / «مدل رد شد» badges with the guard's reasons (Agent, approval queue,
  case detail); pipeline metrics `model_reviewed / model_drafts / model_overruled / model_errors`.
* Saved answers (`results/llm_cache/`): `LLM_MODE=live` reuses an identical request's answer, `replay` runs a demo
  with no network. `scripts/llm_check.py` is a live check with the user's key.
* `LLM_FALLBACK_MODELS` (other models of the same service), retries with backoff; a 404/503/timeout moves to the next
  model, a key error does not. Cloud API only.
* Tests use a scripted fake model (`tests/test_llm_agent.py`); `tests/conftest.py` forces `LLM_PROVIDER=off`.

## 2.0.0-alpha.7 — 2026-12-01
### Added
* **Priority in toman.** For a stock-out or a discount over its cap the agent estimates what it costs per day:
  account daily units (last-7-day sales in the stock report) ÷ number of stores selling the product (equal shares
  assumed) × price; for a discount × the excess percentage points × the brand's share of the discount (60 % in the
  sample). The estimate and its assumptions are written into the draft («اولویت») and stored in `drafts.impact`.
  The queue lists problems that lose money now first, by that amount, then the rest. New read-only tool
  `read_sales_rate`.
* **Related cases joined.** When the same product has the same problem in several stores or platforms, each draft
  says so («ارتباط»), names the other cases, sums the estimate and suggests one coordinated decision.
* **Today's brief** on the dashboard (`core/brief.py`, in `GET /api/ops/dashboard` as `brief`): how many problems
  lose money now and the total per day, the three costliest, what waits for a decision, and linked cases.
* V2 agents (promotion, budget, media) write Persian findings and actions in the same «مشکل / شاهد» form;
  promotions over their cap on several platforms are linked.

### Fixed
* Simulated promotions were judged fresh/stale against today's date, so the V2 promotion agent called all 54 sample
  promotions stale and reported no cap breach. Simulated data is now judged against its own latest observation.

## 2.0.0-alpha.6 — 2026-12-01
### Added
V2 pages in the panel (Persian/English, RTL):
* **پروموشن‌ها** — active discounts per platform, cap breaches, filterable list; a row opens the price history
  with the lowest allowed price, the change events and the same product on the other platforms.
* **تخصیص بودجه** — history per platform, then the budget agent for a total budget (platform or campaign level,
  margin, platforms, out-of-stock lines): three scenario cards, split per platform, line details with
  lower/upper bounds and marginal return, and the pending recommendation to approve or reject.
* **بازار واقعی** — the dated public market checks (`market_checks/`), with a second date to compare;
  marked as real public data that the graded demo does not use.
* Sample loader `POST /api/v2/sample/load` (`app/sample_data.py`) and `GET /api/v2/sample/status`;
  `GET /api/v2/market/snapshots[/{date}]`; promotion history returns its observations.
* `tests/test_v2_sample_and_pages.py` (4 tests). Total 200 passed.

### Changed
* The agent's drafts (approval queue, cases, agent page) are written for a reader who sees them cold: the action
  names the product, platform and store, says what is wrong and who should do what (e.g. the lowest allowed
  price); the reason is split into «مشکل» / «شاهد» / «اولویت». Scenario hours are shown as «روز ۱۳۵، ساعت ۱۷:۰۰»
  and ages as «۱ ساعت پیش»; numbers use Persian digits. The panel shows each part on its own line and keeps
  codes such as OBS-069 left-to-right. «نگاشت موجودی» is now explained in plain words.

### Fixed
* `.env` was read only by the web server (api/auth.py), so `HTTP_CONTACT` and the other settings had no effect on
  `python -m app.connectors.market_check` / `market_snapshot`. `app/config.py` now loads it too (environment wins).
* The optimizer ignored `include_platforms` when it built lines from the KPI history; unchecked platforms
  now stay out.

## 2.0.0-alpha.5 — 2026-12-01
### Added
* `python -m app.connectors.market_snapshot {run,show,compare,import-dumps}`: the fixed set of public checks in
  `market_checks/checks.json` is run again on any day and saved as `market_checks/<date>/` (summary.json +
  gzipped raw answers); `compare` shows changes in positions, brand share, prices and discounts.
  First snapshot: `market_checks/2026-12-01/` with the findings in README.md. Not used by the graded demo.
* Brand matching by product name skips titles that also name a competitor ("اکتیو امو" is an Emo product)
  and lists them separately.

### Fixed
* An offer the site serves twice (inside one page, or again on a later page because text-search order shifts
  between requests) is now kept once, at the position where it was first shown (`FetchResult.duplicates_dropped`).
  Live example: «اکتیو مشکی», 5 pages → 50 rows but 45 distinct offers. Ingestion is protected the same way.
* `market_check` reports dropped repeats, says that text-search positions past page 1 are approximate,
  counts distinct product names for the brand, and lists Snapp Market category slugs (`--list-categories`);
  an empty answer (e.g. a misspelt slug, which the site answers with 200 and no items) gets a hint.

## 2.0.0-alpha.4 — 2026-12-01
### Added
Okala and Snapp Market public catalogue collectors, **verified live without login** (2026-12-01):
* `app/connectors/okala_public.py`: `GET apigateway.okala.com/api/unicorn/v2/products/nearby?slug&lat&lon`
  → every store serving that point with its shelf; one record per product × store (rial → toman, okPrice =
  selling price, price = before discount, shelf position, store, stock, `pinned`). The endpoint of the
  community crawlers (BaseMax, `/api/Search/v1/Product/Search`) now answers 404 and is not used.
* `app/connectors/snappmarket_public.py`: category listing (`/express-search/v1/pb/products`), text search
  (`/mobile/v3/product-vendors/search`), suggestions and top keywords. Prices in toman; `price` is before
  discount, selling price = price − discount; the price is the lowest offer among shops serving the point.
* No cookies, tokens or app identifiers are sent; robots.txt (404 on all three hosts), interval, backoff;
  401/403 → AUTH_REQUIRED. Both off by default.
* `python -m app.connectors.market_check {okala,snappmarket}`: live check with brand positions, price spread
  across stores and suggestions. `app/connectors/probe.py`: one-URL probe for when an address changes.
* `PoliteHttpClient`: an unreadable robots.txt is TEMPORARILY_UNAVAILABLE with its reason.
* Dashboard and media page: segmented donut charts; brand palette changed to light blue (`#3b8ced`).
* `tests/test_v2_okala_snappmarket.py` (32 tests on trimmed real answers). Total 189 passed.

## 2.0.0-alpha.3 — 2026-11-30
### Added
Media planning for banners (sliders A/B/C, carousel, store banner) and search keywords:
`app/media/model.py`, sample rate card `data/media_rate_card.sample.json` (SIMULATED), routes
`/api/v2/media/{rate-card,evaluate,keywords,plan}`, `MediaPlanAgent` (PENDING recommendation, approval by the
manager), page «برنامه رسانه» (`frontend/src/ops/Media.jsx`), `tests/test_v2_media.py` (18 tests, including
optimality against brute force), `docs/V2_MEDIA_PLANNING.md`. `scripts/check_ui.py`: media plan checks (72/0).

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
