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

## What is needed from the business to go live
| Platform | Needed |
|---|---|
| Digikala | Seller-center / advertising API documentation and a token for the Active account (campaign, sales); written confirmation of permitted automated access for public pages |
| Snapp Market | Supplier/advertiser data-sharing agreement or API (campaign, sales); permitted access for public pages |
| Okala | Supplier access or API; permitted access for public pages |

Until then, campaign/sales/media data enters through **internal file import** (`/api/v2/ingestion/import`).
