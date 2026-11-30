# V2 Connector Specification

Code: `app/connectors/`. Tests: `tests/test_v2_connectors.py`.

## Contract
Every connector (`DigikalaConnector`, `SnappMarketConnector`, `OkalaConnector`) extends `BaseConnector`:

| Operation | Capability |
|---|---|
| `health_check()` | status of every capability and method, nothing fetched |
| `fetch_products()` `fetch_prices()` `fetch_availability()` `fetch_promotions()` | public-visible |
| `fetch_search_results()` `fetch_media_placements()` `fetch_cross_sell()` | public-visible |
| `fetch_campaign_data()` `fetch_sales_data()` | private (seller/advertiser account) |

Each returns a `FetchResult`: `platform, capability, status, method, reason, records, raw, request_id, fetched_at`.
When `status != AVAILABLE`, `records` is always empty.

## Access status
`AVAILABLE · NOT_CONFIGURED · AUTH_REQUIRED · UNSUPPORTED · TEMPORARILY_UNAVAILABLE · RATE_LIMITED · ERROR`

| Situation | Status |
|---|---|
| no API credentials, public capability | NOT_CONFIGURED |
| no API credentials, private capability (campaign, sales) | AUTH_REQUIRED |
| credentials present, no documented endpoint contract implemented | UNSUPPORTED |
| public collection disabled / no base URL | NOT_CONFIGURED |
| enabled but no verified page parser | UNSUPPORTED |
| robots.txt disallows the URL | UNSUPPORTED (page never requested) |
| HTTP 401/403 | AUTH_REQUIRED (never retried or bypassed) |
| HTTP 429 after retries | RATE_LIMITED |
| timeout / 5xx after retries | TEMPORARILY_UNAVAILABLE |
| page structure unexpected (parser raises `ParseError`) | ERROR, no records |

## Polite HTTP client (`http.py`)
robots.txt check per origin (unknown or 401/403 robots → disallowed) · identifiable User-Agent with
`HTTP_CONTACT` · minimum interval per host (`HTTP_MIN_INTERVAL_S`) · exponential backoff (2, 4, … s, max 60)
up to `HTTP_MAX_RETRIES` · timeout `HTTP_TIMEOUT_S`. No CAPTCHA solving, no login automation, no proxy rotation.

## Adding a verified public parser
1. Confirm the site's terms permit automated access to that page type and robots.txt allows it.
2. Implement `PageParser.urls()` and `.parse()`; `parse` must raise `ParseError` on any unexpected structure.
3. Register it: `PARSERS[("digikala", Capability.PRICES)] = MyParser()`.
4. Add a fixture-based test with a saved, legally obtained page.

## Digikala public catalogue collector (`digikala_public.py`)
Off by default. Enabled only with `DIGIKALA_PUBLIC_COLLECTION_ENABLED=true` and
`DIGIKALA_PUBLIC_BASE_URL=https://api.digikala.com`. Works for any search text, category slug or product id
(not tied to the Active brand). It reads the JSON the Digikala website itself loads, instead of HTML: the
site is rendered by JavaScript, so HTML scrapers such as ArefShojaei/Digikala-scraper no longer see prices.

| Capability | Request | Records returned |
|---|---|---|
| search_results | `/v1/search/?q=&page=` or `/v1/categories/{slug}/search/?page=` | every product, with `result_rank`, `result_page`, `total_pages`, `total_items` |
| products, availability | same, or `/v2/product/{id}/` | every product |
| prices | same | products that show a price |
| promotions | same | products whose shown reference price is above the sale price |

Record fields: `platform_product_id` (`dkp-<id>`), `title`, `title_en`, `brand`, `category`, `sale_price`,
`list_price` (null when not shown or below the sale price — a discount is never invented), `discount_pct`,
`discount_percent_shown`, `is_incredible_offer`, `availability`, `seller`, `rating_rate`, `rating_count`,
`url`, `image`, `observed_at`, plus `sale_price_rial` / `list_price_rial`. **Prices are converted from rial to
toman (÷ 10).**

**Not verified against the live site** (built without internet access). The endpoint paths, the JSON
envelope `{status, data}` and the rial unit are assumptions; any mismatch makes `parse()` raise
`ParseError` → status ERROR, no data.

**Live check, 2026-11-30 (from the developer's machine):** robots.txt did not block the requests, but
`/v1/search/?q=` answered `{"status":404}` and `/v2/product/{id}/` answered **HTTP 403** to the identified
client. Digikala therefore refuses this automated access; the collector correctly reports
`AUTH_REQUIRED` and does not retry or disguise itself. It stays off. Going further needs Digikala's
permission or an official (seller-center / partner) API for the Active account; until then use file import.

Verify on a connected machine with
`python -m app.connectors.digikala_check "query"` (saves raw responses to `data/runtime/digikala_check/`).
Digikala's terms of use were not reviewed here, and `robots.txt` decides: if it is unreachable or disallows
the path, the status is UNSUPPORTED and nothing is requested. Tests: `tests/test_v2_digikala.py` (synthetic
fixtures in `tests/fixtures/digikala/`).

## What is needed from the business to go live
| Platform | Needed |
|---|---|
| Digikala | Seller-center / advertising API documentation and a token for the Active account (campaign, sales); written confirmation of permitted automated access for public pages |
| Snapp Market | Supplier/advertiser data-sharing agreement or API (campaign, sales); permitted access for public pages |
| Okala | Supplier access or API; permitted access for public pages |

Until then, campaign/sales/media data enters through **internal file import** (`/api/v2/ingestion/import`).
