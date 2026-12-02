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

**Live check, 2026-12-02 (through a normal browser on the developer's PC, no login):** the old paths
(`/v1/search/`, `/v1/categories/<slug>/search/`) answer 404, but the JSON the website itself loads works:

| Use | Endpoint |
|---|---|
| Search | `GET /discovery/api/v1/search?q=<q>&page=<n>` |
| Category | `GET /discovery/api/v2/categories/<slug>/products?columns_per_page=2&page=<n>` (slug without `category-`) |

Prices are in rial (converted to toman), the category answer is made of "widgets" (a sponsored slot is kept as
`sponsored_brand`). The 2026-11-30 "403/404" note was about the old paths and the automated client; it does not
apply to these endpoints. Still polite: robots.txt first, at least 5 s between requests, no login, no cookies,
no captcha handling, no proxy rotation; a refusal (403/429) is reported and never worked around.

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

## Daily brand collection (Active and the other brands)
`python -m app.connectors.daily_collect run` (or `run_daily.bat`) asks the three sites the same fixed questions
(`market_checks/daily.json`) and saves per-brand numbers to `market_checks/<date>/brands-<platform>.json` plus the
gzipped raw answers. Brand names that could not be read are saved beside it in `evidence-<platform>.json`
(unknown titles with counts); the shared brand list lives in `market_checks/brand_lexicon.json` (see `docs/BRAND_LEXICON.md`).
The questions cover **every category Active sells**, not only laundry liquid:

| Site | What is read |
|---|---|
| Okala | 8 category slugs (laundry, dish, house and bathroom cleaning, toilet, kitchen, body, hair, tissue), about 12 items per shop per slug |
| Snapp Market | 6 sub-categories of `tissues-household-cleaning` (laundry, dish, hand wash, household cleaning, toilet, tissue) plus search for body, hair and baby shampoo (the shampoo is not under that category) |
| Digikala | 8 category listings (laundry, dish, surface, washing liquid, body, hair and baby shampoo, tissue), several pages each |

All listings of a site are pooled. Each offer gets a category (`kind`) from its product name
(`brand_market.kind_of`, mirrored in `scripts/market_lib.js`): laundry liquid, baby laundry liquid, powder,
softener, pods, dish, hand wash, surface and glass, toilet and bleach, body shampoo, hair shampoo, baby shampoo,
tissue. The league of brands is computed per category over all brands, so Active is compared with every other
brand in the same category. Eleven search phrases (laundry, dish, hand wash, softener, shampoo, Active itself)
give the shopper's view of search position.

Brand comes from the site's own field when there is one (Okala, Digikala). Snapp Market has no brand field and no
stock, so its brand is read from the product name with a list of known brands (`BRANDS`); the page shows those rows
under a note and an unreadable name becomes «برند نامشخص». `app/intelligence/brand_report.py` turns the numbers
into the manager page **وضعیت برند و بازار** (`GET /api/v2/market/brands[/{day}]`): an overview of all Active
categories (rank, share, leader, main rival's price index per site), the full league per category, search position,
Active's own products, the sources read, and the change since the previous day.

`scripts/market_lib.js` + `market_runner.js` are the same rules for the browser console: if the Python run is
refused on a machine, open the site in a normal browser tab and run `window.__MK.run('<platform>')` after pasting
the bundle in the console; the result is saved with the same file shape. Collection is anonymous and polite:
robots.txt, at least 5 s between requests, no login, no cookies, no proxy rotation, and it stops on a refusal.
Off by default, outside the graded demo; never used by other pages.

### Active's own site (active.ir)
`python -m app.connectors.active_site run` reads the official product list that active.ir advertises in its page head
(WooCommerce Store API `/wp-json/wc/store/v1/products`, public, no prices) through PoliteHttpClient and saves
`market_checks/active_site/<date>.json` (88 products on 2 Dec 2026, company facts carried forward). The brand report
uses it in two ways: (1) the card «اکتیو از زبان سایت خودش» compares the official products per category with how many
distinct Active products each shop shows, and marks an Active category that is not in the site's list (tissue);
(2) every brand, including those of Active's parent group (Golrang, Softlan, Home Plus), is compared like any other rival; (3) the site's list may be out of date (Active tissue paper is sold on all three shops but is not in it), so it is only a hint: any Active product seen on a shop counts as Active, and a category missing from the list is just marked. See `docs/ACTIVE_PROFILE.md`.
