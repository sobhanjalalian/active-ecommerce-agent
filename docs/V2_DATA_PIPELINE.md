# V2 Data Pipeline

Code: `app/ingestion/runner.py`, `app/ingestion/datasets.py`, `app/intelligence/promotions.py`.

| Stage (brief §6) | V2 implementation | Status |
|---|---|---|
| 1 Scheduling | manual (`POST /api/v2/ingestion/collect`, `/ingestion/import`); V1 in-process scheduler | periodic V2 collection: **next** |
| 2 Extraction | connector `fetch()` → `FetchResult` (platform, request_id, raw, status) | done |
| 3 Raw storage | `raw_records.payload` exactly as received, per run | done (object storage for images: **next**, with banners) |
| 4 Validation | per-dataset rules (below) | done |
| 5 Normalization | common columns for all platforms; discount derived from prices | done |
| 6 Product matching | `product_id` carried from import; unmatched = NULL and flagged by the agent. Cross-shop matching of titles exists as a pure module (`app/intelligence/product_match.py`, statuses MATCHED/CANDIDATE/AMBIGUOUS/MISMATCH/UNMATCHED, GTIN rule) but is not yet called from the ingestion | partial |
| 7 Persistence | normalized tables with natural-key uniqueness | done |
| 8 Snapshot | `product_observations` is append-only and time-stamped (each row is a snapshot) | done for prices |
| 9 Change detection | promotion events STARTED / DISCOUNT_CHANGED / ENDED / SUSPICIOUS_PRICE | done for promotions |
| 10 Intelligence | cap compliance, cross-platform comparison | done for promotions |
| 11 Agent execution | `POST /api/v2/agents/run` | manual trigger |
| 12 Reporting | `ingestion_runs` + audit log + API + V2 pages (promotions, allocation, media, market) | done |

## Datasets and validation rules
**product_observations** — required: platform, platform_product_id, sale_price, observed_at.
Rejects: unknown platform, missing field, non-numeric, price ≤ 0, sale price above reference price,
derived discount above `max_discount_sanity` (95 %), unparseable or future timestamp, in-file duplicate.
An empty reference price stays NULL → discount unknown (never 0 %).

**media_performance** — required: platform, campaign_id, date, spend. Rejects: negative values,
non-integer counts, clicks > impressions, future date, margin outside (0, 1], attributed revenue/orders
with attribution method `unknown`.

**discount_policies** — required: policy_id, platform (or `*`), product_id (or `*`), max_discount in [0,1),
valid_from ≤ valid_to.

## Run record (`ingestion_runs`)
run_id, source, platform, dataset, origin, status (`ok | partial | failed | unavailable`), triggered_by,
started_at, finished_at, records_fetched / valid / rejected, error_count, retry_count, access_status,
detail (duplicates, promotion events), content_sha256.

## Reliability rules
* **Idempotent:** a row whose natural key is already stored counts as a duplicate; promotion events are
  unique per (promotion, type, observation).
* **Partial failure:** `collect_all` isolates each platform; an exception becomes a `failed` entry and the
  other platforms continue.
* **Lineage:** normalized row → `raw_id` → `run_id` → who/when/what file hash.
* **Timezones:** stored in UTC; timestamps without an offset are read in `IMPORT_TIMEZONE` (Asia/Tehran).
* Dead-letter queue = `quarantined_records` (rejected rows with reasons, re-importable after correction).

## Sample data for the demo
`POST /api/v2/sample/load` (button on the promotions and allocation pages) fills V2 once from the
operational sheets of `data/active_sample.xlsx` through the same validation/quarantine path, with origin
`SIMULATED` and source `sample_workbook` (`app/sample_data.py`):
* discount_policies: approved policies only;
* product_observations: rows with a sale price, in time order, up to the analysis cut-off (day 135, 18:00);
  the workbook's 3 broken rows land in quarantine;
* media_performance: the latest cumulative report per commitment (never summed). The workbook has no
  attributed sales, so revenue = spend × an assumed return per channel (keyword 7, banner 4.5, SMS 3),
  `attribution_method=manual`, `is_estimated=true`; the page says so.
A second call does nothing (`{"loaded": false}`). The «مرجع محاسبات» and «ورودی آزمون» sheets are never read.

## Real market snapshots (outside the demo)
`python -m app.connectors.market_snapshot run` repeats the fixed public checks in `market_checks/checks.json`
and saves `market_checks/<date>/` (summary.json + gzipped raw answers). They are **not** ingested into V2;
the «بازار واقعی» page only reads the summaries (`GET /api/v2/market/snapshots`).
