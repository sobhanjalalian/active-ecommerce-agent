# V2 Database Schema

Source of truth: `app/db.py`. Migration: `migrations/versions/0001_v2_initial_schema.py` (Alembic).
All timestamps UTC (`DateTime(timezone=True)`); SQLite returns them naive and `as_utc()` restores UTC.

| Table | Purpose | Key / constraints |
|---|---|---|
| ingestion_runs | one row per import or collection attempt | PK run_id; index started_at |
| raw_records | payload as received | FK run_id (cascade) |
| quarantined_records | rejected rows + issues | FK run_id, raw_id |
| product_observations | normalized price/availability snapshots | UNIQUE (platform, platform_product_id, observed_at); FK run_id, raw_id |
| discount_policies | approved discount caps | PK policy_id |
| promotions | displayed-discount promotions | index (platform, platform_product_id, status) |
| promotion_events | promotion history | UNIQUE (promotion_id, event_type, observation_id) |
| keyword_rankings | position of each product in the results of a search word (one run = one look); migration 0002 | UNIQUE (platform, keyword, platform_product_id, observed_at); index (platform, keyword, observed_at); FK run_id, raw_id |
| media_placements | banner / slider / carousel / store-banner slots as seen (not as bought): type, page, position, advertiser, evidence file; migration 0003 | index (platform, observed_at); FK run_id, raw_id; duplicates are caught by the import, not by a unique key (position may be empty) |
| media_performance_daily | spend, impressions, clicks, attributed sales, method | UNIQUE (platform, campaign_id, date) |
| budget_optimization_runs | inputs + all scenario results | PK opt_id |
| scrape_runs | one row per run of the daily web scraping (`daily_all`): trigger, status ok/partial/failed, steps, outcomes per site, issues (with fix and retry result), counts, the market agent's brief; migration 0004 | PK run_id; index started_at |
| recommendations | agent output + human decision | UNIQUE dedup_key; index approval_status |
| audit_events | who did what, secrets redacted | index at |

Nullable numeric columns mean *not reported*; 0 means *reported as zero*.

## Not created yet (from the brief's list)
platforms/brands/products catalogue, platform_products, product_matches, users/roles/permissions,
media_evidence, cross_sell_observations, sales_daily, budget_envelopes,
notifications. They will be added with the features that use them, each as a new Alembic revision.

## V1 data
V1's case store (`data/runtime/cases.db`) is unchanged and still used by V1 routes. No V1 data was moved or deleted.

## Commands
```powershell
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\alembic.exe revision --autogenerate -m "add keyword rankings"
```
