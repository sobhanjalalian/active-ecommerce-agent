"""Digikala public catalogue collector (search, category listing, product page).

Reads the JSON that Digikala's own website loads in the shopper's browser (api.digikala.com), not
rendered HTML: the site is a JavaScript app, so the HTML scraping used by older community scrapers
(e.g. github.com/ArefShojaei/Digikala-scraper) no longer sees prices. The idea of walking search /
category pages page by page and normalising each product comes from those projects; the code is new.

Works for any search query, category slug or product id; nothing here is specific to one brand.

OFF BY DEFAULT. It runs only when both are set in .env:
    DIGIKALA_PUBLIC_COLLECTION_ENABLED=true
    DIGIKALA_PUBLIC_BASE_URL=https://api.digikala.com
and every request goes through PoliteHttpClient (robots.txt, minimum interval per host, backoff,
identifiable User-Agent). No login, no CAPTCHA solving, no proxy rotation.

VERIFIED LIVE on 2026-12-02 in the built-in browser, anonymous (no login, no cookies), same answers a shopper's
browser gets. The endpoints assumed in the first version (/v1/search/, /v1/categories/<slug>/search/) now answer
404 {"status":404}; the site itself calls these instead:
  search     GET /discovery/api/v1/search?q=<q>&page=<n>
                -> {"data": {"products": [...20], "pager": {current_page, total_items, total_pages},
                             "advertisement": {"sponsored_brands": {"brand": {...}}}, ...}, "status": 200}
  category   GET /discovery/api/v2/categories/<slug>/products?columns_per_page=2&page=<n>      (slug without "category-")
                -> {"data": {"widgets": [{"type": "vertical_product_listing", "data": {"pager": {...},
                             "widgets": [{"type": "product", "data": <product>}, ...23], "advertisement": {...}}}]}}
  product    GET /v2/product/<id>/   (kept from the first version; not re-checked)
  * a product has id, title_fa, status ("marketable" ...), data_layer.brand ("<id> <name>" or "متفرقه"),
    default_variant.price.{selling_price, rrp_price, discount_percent, is_incredible, is_promotion} in RIAL
    (selling 7 330 000 = 733 000 toman), default_variant.marketable_stock, seller.title, rating.{rate,count}.
  * advertisement.sponsored_brands.brand is the brand that bought the banner slot of that search / category.
  * robots.txt on api.digikala.com answers 404 (no restrictions published).
If a shape stops holding, parse() raises ParseError and the connector reports ERROR with no data — it never
guesses a price.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from urllib.parse import quote, urlsplit, parse_qs

from app.connectors.base import PARSERS, Capability, ParseError

PLATFORM = "digikala"
DEFAULT_BASE_URL = "https://api.digikala.com"
WEB_BASE_URL = "https://www.digikala.com"
RIAL_PER_TOMAN = 10
MAX_PAGES = 5                 # per request; with the polite 5 s interval that is already ~25 s
MAX_PRODUCT_IDS = 20
_SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{0,99}$")
_DKP = re.compile(r"^(?:dkp-)?(\d{1,12})$", re.I)

# Digikala product status -> our availability vocabulary (app.ingestion.datasets.AVAILABILITY)
_AVAILABILITY = {"marketable": "in_stock", "out_of_stock": "out_of_stock", "stop_production": "out_of_stock",
                 "inactive": "out_of_stock", "coming_soon": "out_of_stock"}


# ---------------------------------------------------------------- request parameters
def product_ids(value) -> list[str]:
    """'123', 'dkp-123', [123, 'dkp-456'] or '123,456' -> ['123', '456']. Raises ValueError."""
    if value is None or value == "":
        return []
    items = value if isinstance(value, (list, tuple)) else str(value).split(",")
    out = []
    for v in items:
        m = _DKP.match(str(v).strip())
        if not m:
            raise ValueError(f"not a Digikala product id: {v!r} (expected 123456 or dkp-123456)")
        out.append(m.group(1))
    if len(out) > MAX_PRODUCT_IDS:
        raise ValueError(f"at most {MAX_PRODUCT_IDS} product ids per request")
    return list(dict.fromkeys(out))


def _page_range(params: dict) -> range:
    page = int(params.get("page") or 1)
    pages = int(params.get("pages") or 1)
    if page < 1 or not 1 <= pages <= MAX_PAGES:
        raise ValueError(f"page must be >= 1 and pages between 1 and {MAX_PAGES}")
    return range(page, page + pages)


def build_urls(base_url: str, params: dict) -> list[str]:
    """URLs for one request. Exactly one of q / category / product_id(s) is required."""
    base = (base_url or DEFAULT_BASE_URL).rstrip("/")
    q = (params.get("q") or "").strip()
    category = (params.get("category") or "").strip().lower()
    ids = product_ids(params.get("product_ids") or params.get("product_id"))
    if sum(map(bool, (q, category, ids))) != 1:
        raise ValueError("Digikala collection needs exactly one of: q (search text), category (slug) "
                         "or product_id(s)")
    if ids:
        return [f"{base}/v2/product/{i}/" for i in ids]
    if category:
        if not _SLUG.match(category):
            raise ValueError(f"not a category slug: {category!r} (e.g. category-shampoo)")
        slug = category[len("category-"):] if category.startswith("category-") else category
        return [f"{base}/discovery/api/v2/categories/{slug}/products?columns_per_page=2&page={n}"
                for n in _page_range(params)]
    if len(q) > 100:
        raise ValueError("search text is limited to 100 characters")
    return [f"{base}/discovery/api/v1/search?q={quote(q)}&page={n}" for n in _page_range(params)]


# ---------------------------------------------------------------- normalisation
def _dig(d, *path):
    for k in path:
        if not isinstance(d, dict):
            return None
        d = d.get(k)
    return d


def _num(v) -> float | None:
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return float(str(v).replace(",", ""))
    except ValueError:
        return None


def _toman(rial) -> float | None:
    v = _num(rial)
    return None if v is None or v <= 0 else round(v / RIAL_PER_TOMAN, 2)


def _text(v) -> str | None:
    if isinstance(v, dict):                     # {"title_fa": ..., "title_en": ...} objects
        v = v.get("title_fa") or v.get("title_en")
    v = (str(v).strip() if v is not None else "")
    return v or None


def normalise_product(p: dict, observed_at: str) -> dict:
    """One Digikala product object (from a listing or a product page) -> one observation record."""
    if not isinstance(p, dict) or _num(p.get("id")) is None:
        raise ParseError("product without an id")
    pid = str(int(_num(p["id"])))
    variant = p.get("default_variant")
    variant = variant if isinstance(variant, dict) else {}       # out-of-stock products send [] here
    price = variant.get("price") if isinstance(variant.get("price"), dict) else {}
    selling_rial, rrp_rial = _num(price.get("selling_price")), _num(price.get("rrp_price"))
    sale, ref = _toman(selling_rial), _toman(rrp_rial)
    if sale is not None and ref is not None and ref < sale:
        ref = None                                               # never invent a discount
    status = str(p.get("status") or "").lower()
    availability = _AVAILABILITY.get(status, "unknown")
    if availability == "unknown" and not variant:
        availability = "out_of_stock"
    uri = _dig(p, "url", "uri")
    return {
        "platform": PLATFORM,
        "platform_product_id": f"dkp-{pid}",
        "digikala_id": pid,
        "title": _text(p.get("title_fa")) or _text(p.get("title_en")),
        "title_en": _text(p.get("title_en")),
        "brand": _text(p.get("brand")) or _text(_dig(p, "data_layer", "brand")),
        "category": _text(p.get("category")) or _text(_dig(p, "data_layer", "category")),
        "sale_price": sale,
        "list_price": ref,
        "discount_pct": round((ref - sale) / ref, 6) if sale and ref else None,
        "discount_percent_shown": _num(price.get("discount_percent")),
        "is_incredible_offer": bool(price.get("is_incredible")),
        "is_promotion": bool(price.get("is_promotion")),
        "sale_price_rial": selling_rial,
        "list_price_rial": rrp_rial,
        "price_unit": "toman",
        "availability": availability,
        "digikala_status": status or None,
        "seller": _text(_dig(variant, "seller", "title")),
        "rating_rate": _num(_dig(p, "rating", "rate")),
        "rating_count": _num(_dig(p, "rating", "count")),
        "url": f"{WEB_BASE_URL}{uri}" if isinstance(uri, str) and uri.startswith("/") else (uri or None),
        "image": (_dig(p, "images", "main", "url") or [None])[0]
                 if isinstance(_dig(p, "images", "main", "url"), list) else None,
        "observed_at": observed_at,
    }


def parse_response(url: str, body: str, *, now: datetime | None = None) -> list[dict]:
    """Digikala JSON response -> observation records. ParseError on anything unexpected."""
    try:
        doc = json.loads(body)
    except (TypeError, ValueError):
        raise ParseError("response is not JSON (blocked, challenge page, or the endpoint changed)") from None
    if not isinstance(doc, dict) or not isinstance(doc.get("data"), dict):
        raise ParseError("JSON without a 'data' object")
    page = int((parse_qs(urlsplit(url).query).get("page") or ["1"])[0] or 1)
    status = doc.get("status")
    if status not in (None, 200, "200"):
        raise ParseError(f"Digikala answered status {status}")
    data = doc["data"]
    observed_at = (now or datetime.now(timezone.utc)).isoformat()
    if "/product/" in urlsplit(url).path:
        product = data.get("product")
        if not isinstance(product, dict):
            raise ParseError("product page without data.product")
        if product.get("is_inactive"):
            product = {**product, "status": product.get("status") or "inactive"}
        return [normalise_product(product, observed_at)]
    listing = data
    products = data.get("products")
    if not isinstance(products, list):
        # category listing: data.widgets -> vertical_product_listing -> data.widgets[] -> {"type": "product", "data": {...}}
        block = next((w for w in data.get("widgets") or [] if isinstance(w, dict)
                      and w.get("type") == "vertical_product_listing" and isinstance(w.get("data"), dict)), None)
        inner = block["data"].get("widgets") if block else None
        if not isinstance(inner, list):
            raise ParseError("listing without data.products or a vertical_product_listing widget")
        listing = block["data"]
        products = [w["data"] for w in inner if isinstance(w, dict) and isinstance(w.get("data"), dict)
                    and w["data"].get("id") is not None]
    pager = listing.get("pager") if isinstance(listing.get("pager"), dict) else {}
    sponsored = _text(_dig(listing, "advertisement", "sponsored_brands", "brand"))
    out = []
    for p in products:
        rec = normalise_product(p, observed_at)
        rec.update(result_page=page, result_rank=len(out) + 1, sponsored_brand=sponsored,
                   total_pages=_num(pager.get("total_pages")), total_items=_num(pager.get("total_items")))
        out.append(rec)
    return out


# ---------------------------------------------------------------- PageParser implementations
class DigikalaJsonParser:
    """PageParser for one capability. `keep` decides which normalised records that capability returns."""

    def __init__(self, capability: Capability, keep=None):
        self.capability = capability
        self.keep = keep or (lambda r: True)

    def urls(self, base_url: str, params: dict) -> list[str]:
        return build_urls(base_url, params)

    def parse(self, url: str, html: str) -> list[dict]:
        return [r for r in parse_response(url, html) if self.keep(r)]


def _priced(r):
    return r["sale_price"] is not None


def _discounted(r):
    return _priced(r) and r["list_price"] is not None and r["list_price"] > r["sale_price"]


PARSER_BY_CAPABILITY = {
    Capability.SEARCH_RESULTS: DigikalaJsonParser(Capability.SEARCH_RESULTS),
    Capability.PRODUCTS: DigikalaJsonParser(Capability.PRODUCTS),
    Capability.AVAILABILITY: DigikalaJsonParser(Capability.AVAILABILITY),
    Capability.PRICES: DigikalaJsonParser(Capability.PRICES, keep=_priced),
    Capability.PROMOTIONS: DigikalaJsonParser(Capability.PROMOTIONS, keep=_discounted),
}


def register() -> None:
    """Make the parsers known to the connector framework (still inactive until enabled in .env)."""
    for cap, parser in PARSER_BY_CAPABILITY.items():
        PARSERS.setdefault((PLATFORM, cap), parser)


register()
