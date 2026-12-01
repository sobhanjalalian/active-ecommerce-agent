"""Snapp Market public catalogue collector: category listing, text search, search suggestions.

VERIFIED LIVE on 2026-12-01 in a normal browser session, without login and without the guest token
the web app requests for itself (these endpoints answer 200 without it):
  category  GET https://svc.snapp.market/express-search/v1/pb/products?product_grouping_enabled=false
                &category_slug=<cat>&sub_category_slug=<sub>&filters=[]&brand_ids=[]&page=<n>&size=<k>&lat=&long=
  search    GET https://svc.snapp.market/mobile/v3/product-vendors/search?product_grouping_enabled=false
                &page=<n>&query=<text>&superType[]=4&size=<k>&lat=&long=
  suggest   GET https://svc.snapp.market/mobile/v3/search/suggest?query=<text>&source=2&lat=&long=
  categories GET https://svc.snapp.market/express-search/categories?lat=&long=   (slugs and sub-slugs)
  An unknown category slug is NOT an error on the site: it answers 200 with an empty list.
  -> {"items": [{"id", "document_id", "title", "price", "discount", "discountRatio", "subcategory_slug",
                 "images", "badges"}], "total", "pagination", ...}; search also has filters.brands_info.
  * category pages honour size (up to 50); text search always serves 10 per page (pagination.size says so),
    so result_rank is computed from the served page size.
  * prices are TOMAN. `price` is the price before discount and `discount` the amount off:
    price 873 000, discount 192 060 -> the site showed 680 940 toman (and 873 000 struck through).
  * the site labels each price «از» ("from"): it is the lowest offer among the shops serving that point;
    the answer does not name the shop or the stock level.
  * robots.txt on svc.snapp.market and snapp.market answers 404 (no restrictions published).
No snappmarket / Snapp-Market-Pro GitHub repository documents these; they were read from the browser's
network panel while browsing as a shopper. The app's own client parameters (client, appVersion, UDID)
are not sent. Anonymous GET, identifiable User-Agent, robots.txt, interval, backoff (PoliteHttpClient).

OFF BY DEFAULT: SNAPPMARKET_PUBLIC_COLLECTION_ENABLED=true and SNAPPMARKET_PUBLIC_BASE_URL=https://svc.snapp.market
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from urllib.parse import parse_qs, urlencode, urlsplit

from app.connectors.base import PARSERS, Capability, ParseError

PLATFORM = "snappmarket"
DEFAULT_BASE_URL = "https://svc.snapp.market"
WEB_BASE_URL = "https://snapp.market"
CATEGORY_PATH = "/express-search/v1/pb/products"
SEARCH_PATH = "/mobile/v3/product-vendors/search"
SUGGEST_PATH = "/mobile/v3/search/suggest"
TOP_KEYWORDS_PATH = "/mobile/search/top-keywords"
CATEGORIES_PATH = "/express-search/categories"
DEFAULT_LAT, DEFAULT_LON = 35.773643, 51.418311          # snapp.market's own default point
MAX_PAGES, MAX_SIZE = 5, 50
_SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{0,99}$")


def _coord(v, lo, hi, what) -> float:
    try:
        f = float(v)
    except (TypeError, ValueError):
        raise ValueError(f"{what} must be a number") from None
    if not lo <= f <= hi:
        raise ValueError(f"{what} {f} is outside Iran ({lo}..{hi})")
    return f


def _point(params: dict) -> dict:
    return {"lat": _coord(params.get("lat", DEFAULT_LAT), 24.0, 40.5, "latitude"),
            "long": _coord(params.get("lon", DEFAULT_LON), 44.0, 63.5, "longitude")}


def _pages(params: dict) -> range:
    page = int(params.get("page") or 0)
    pages = int(params.get("pages") or 1)
    if page < 0 or not 1 <= pages <= MAX_PAGES:
        raise ValueError(f"page must be >= 0 and pages between 1 and {MAX_PAGES}")
    return range(page, page + pages)


def _size(params: dict) -> int:
    size = int(params.get("size") or MAX_SIZE)
    if not 1 <= size <= MAX_SIZE:
        raise ValueError(f"size must be between 1 and {MAX_SIZE}")
    return size


def build_urls(base_url: str, params: dict) -> list[str]:
    """Exactly one of: category (+ optional sub_category) or q (search text)."""
    base = (base_url or DEFAULT_BASE_URL).rstrip("/")
    q = (params.get("q") or "").strip()
    cat = (params.get("category") or "").strip().lower()
    sub = (params.get("sub_category") or "").strip().lower()
    if bool(q) == bool(cat):
        raise ValueError("Snapp Market collection needs exactly one of: category (slug, optionally with "
                         "sub_category) or q (search text)")
    pt, size = _point(params), _size(params)
    if q:
        if len(q) > 100:
            raise ValueError("search text is limited to 100 characters")
        return [f"{base}{SEARCH_PATH}?" + urlencode({"product_grouping_enabled": "false", "page": n, "query": q,
                                                     "superType[]": 4, "size": size, **pt})
                for n in _pages(params)]
    for s in (cat, sub):
        if s and not _SLUG.match(s):
            raise ValueError(f"not a category slug: {s!r}")
    query = {"product_grouping_enabled": "false", "category_slug": cat}
    if sub:
        query["sub_category_slug"] = sub
    return [f"{base}{CATEGORY_PATH}?" + urlencode({**query, "filters": "[]", "brand_ids": "[]", "page": n,
                                                   "size": size, **pt})
            for n in _pages(params)]


def suggest_url(base_url: str, q: str, params: dict | None = None) -> str:
    q = (q or "").strip()
    if not q or len(q) > 100:
        raise ValueError("suggestions need search text (max 100 characters)")
    return f"{(base_url or DEFAULT_BASE_URL).rstrip('/')}{SUGGEST_PATH}?" + urlencode(
        {"product_grouping_enabled": "false", "query": q, "source": 2, **_point(params or {})})


def top_keywords_url(base_url: str, params: dict | None = None) -> str:
    return f"{(base_url or DEFAULT_BASE_URL).rstrip('/')}{TOP_KEYWORDS_PATH}?" + urlencode(
        {"source": 2, **_point(params or {})})


def categories_url(base_url: str, params: dict | None = None) -> str:
    return f"{(base_url or DEFAULT_BASE_URL).rstrip('/')}{CATEGORIES_PATH}?" + urlencode(_point(params or {}))


def parse_categories(body: str) -> list[dict]:
    """[{'slug', 'title', 'sub': [{'slug', 'title'}]}] from the categories answer (verified 2026-12-01)."""
    try:
        doc = json.loads(body)
    except (TypeError, ValueError):
        raise ParseError("categories answer is not JSON") from None
    cats = doc.get("categories") if isinstance(doc, dict) else None
    if not isinstance(cats, list):
        raise ParseError("answer without a 'categories' list")
    return [{"slug": c.get("slug"), "title": c.get("title"),
             "sub": [{"slug": x.get("slug"), "title": x.get("title")} for x in c.get("sub_categories") or []
                     if isinstance(x, dict)]}
            for c in cats if isinstance(c, dict) and c.get("slug")]


# ---------------------------------------------------------------- normalisation
def _num(v) -> float | None:
    if isinstance(v, bool) or v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def normalise_item(x: dict, observed_at: str, rank: int, ctx: dict) -> dict:
    if not isinstance(x, dict) or _num(x.get("id")) is None:
        raise ParseError("item without an id")
    pid = str(int(_num(x["id"])))
    price, off = _num(x.get("price")), _num(x.get("discount")) or 0.0
    ref = price if price and price > 0 else None
    sale = round(ref - off, 2) if ref is not None and 0 <= off < ref else ref
    if sale == ref:
        ref_out = None                                   # no discount shown: no reference price
    else:
        ref_out = ref
    doc_id = str(x.get("document_id") or "")
    return {
        "platform": PLATFORM,
        "platform_product_id": f"snappmarket-{pid}",
        "snappmarket_id": pid,
        "document_id": doc_id or None,
        "title": (x.get("title") or "").strip() or None,
        "brand": None,                                   # listings carry no brand field
        "category_slug": ctx.get("category"),
        "sub_category_slug": x.get("subcategory_slug") or ctx.get("sub_category"),
        "search_query": ctx.get("q"),
        "sale_price": sale,
        "list_price": ref_out,
        "discount_pct": round(off / ref, 6) if ref_out else None,
        "discount_percent_shown": _num(x.get("discountRatio")),
        "discount_amount": off or None,
        "price_unit": "toman",
        "price_basis": "lowest offer among shops serving the location",
        "availability": "unknown",                      # listed, but stock is not in the answer
        "result_rank": rank,
        "total_items": ctx.get("total"),
        "location": {"lat": ctx.get("lat"), "lon": ctx.get("long")},
        "badges": x.get("badges") or [],
        "image": ((x.get("images") or [{}])[0] or {}).get("main"),
        "url": f"{WEB_BASE_URL}/product/{pid}",
        "observed_at": observed_at,
    }


def parse_response(url: str, body: str, *, now: datetime | None = None) -> list[dict]:
    try:
        doc = json.loads(body)
    except (TypeError, ValueError):
        raise ParseError("response is not JSON (blocked, challenge page, or the endpoint changed)") from None
    if not isinstance(doc, dict) or doc.get("status") is False or not isinstance(doc.get("items"), list):
        raise ParseError("answer without an 'items' list")
    q = {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
    page = int(q.get("page") or 0)
    pag = doc.get("pagination") if isinstance(doc.get("pagination"), dict) else {}
    # the site may serve fewer per page than asked (text search: always 10); rank by what it served
    size = int(_num(pag.get("size")) or _num(q.get("size")) or MAX_SIZE)
    ctx = {"category": q.get("category_slug"), "sub_category": q.get("sub_category_slug"), "q": q.get("query"),
           "total": _num(doc.get("total")), "lat": _num(q.get("lat")), "long": _num(q.get("long"))}
    observed_at = (now or datetime.now(timezone.utc)).isoformat()
    return [normalise_item(x, observed_at, page * size + i + 1, ctx) for i, x in enumerate(doc["items"])]


def parse_suggestions(body: str) -> list[str]:
    try:
        doc = json.loads(body)
    except (TypeError, ValueError):
        raise ParseError("suggestions answer is not JSON") from None
    words = doc.get("suggested_keywords") if isinstance(doc, dict) else None
    words = words if isinstance(words, list) else (doc.get("top_keywords") if isinstance(doc, dict) else None)
    if not isinstance(words, list):
        raise ParseError("answer without a keyword list")
    return [str(w) for w in words if str(w).strip()]


def brands_in_search(body: str) -> list[dict]:
    """filters.brands_info of a text-search answer: [{'id', 'name'}] (brands present in the results)."""
    try:
        doc = json.loads(body)
    except (TypeError, ValueError):
        return []
    info = ((doc.get("filters") or {}).get("brands_info") if isinstance(doc, dict) else None) or []
    return [{"id": b.get("id"), "name": b.get("name")} for b in info if isinstance(b, dict)]


# ---------------------------------------------------------------- PageParser implementations
class SnappMarketJsonParser:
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
    Capability.SEARCH_RESULTS: SnappMarketJsonParser(Capability.SEARCH_RESULTS),
    Capability.PRODUCTS: SnappMarketJsonParser(Capability.PRODUCTS),
    Capability.PRICES: SnappMarketJsonParser(Capability.PRICES, keep=_priced),
    Capability.PROMOTIONS: SnappMarketJsonParser(Capability.PROMOTIONS, keep=_discounted),
}


def register() -> None:
    for cap, parser in PARSER_BY_CAPABILITY.items():
        PARSERS.setdefault((PLATFORM, cap), parser)


register()
