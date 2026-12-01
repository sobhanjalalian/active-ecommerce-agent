"""Okala public catalogue collector: the category shelf of every store that serves one location.

VERIFIED LIVE on 2026-12-01 in a normal browser session, without login:
  GET https://apigateway.okala.com/api/unicorn/v2/products/nearby?slug=<category>&lat=<lat>&lon=<lon>
  -> 200 application/json {"success": true, "data": [{"store": {...}, "products": [...]}, ...],
                            "brands": [{"legacyId", "name", ...}], ...}
  * one entry per store that delivers to that point (e.g. 34 stores, 408 products for textile-detergent
    around Okala's default Tehran point); `products` is that store's shelf, in the order shown on the site;
  * product fields: id (offer in that store), masterProductId (same product across stores), name,
    brandId, okPrice (selling price), price (price before discount), discountPercent, hasQuantity,
    quantity, maxOrderLimit, pinned, isBundle, storeId;
  * prices are RIAL: okPrice 3 316 500 was shown on okala.com as 331 650 toman. Converted here (÷ 10).
  * robots.txt on apigateway.okala.com answers 404 (no restrictions published).
The older endpoint used by the community crawlers (github.com/BaseMax/okala-database-crawler,
/api/Search/v1/Product/Search) now answers 404 and is not used. Those crawlers also sent a logged-in
user's cookies/token; this collector sends none: anonymous GET, identifiable User-Agent, robots.txt,
minimum interval and backoff (PoliteHttpClient). 401/403 -> AUTH_REQUIRED, nothing collected.

Category slugs are the last part of okala.com/browse/<slug> or okala.com/category/<slug>
(e.g. home-hygiene, textile-detergent). The location decides which stores answer; the default is the
point okala.com itself uses before a shopper picks an address — not anyone's real address.

OFF BY DEFAULT: OKALA_PUBLIC_COLLECTION_ENABLED=true and OKALA_PUBLIC_BASE_URL=https://apigateway.okala.com
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from urllib.parse import parse_qs, urlencode, urlsplit

from app.connectors.base import PARSERS, Capability, ParseError

PLATFORM = "okala"
DEFAULT_BASE_URL = "https://apigateway.okala.com"
WEB_BASE_URL = "https://www.okala.com"
NEARBY_PATH = "/api/unicorn/v2/products/nearby"
DEFAULT_LAT, DEFAULT_LON = 35.737156785003556, 51.41540956014044   # okala.com's own default point
RIAL_PER_TOMAN = 10
MAX_LOCATIONS = 5
_SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{0,99}$")


# ---------------------------------------------------------------- request parameters
def _coord(v, lo, hi, what) -> float:
    try:
        f = float(v)
    except (TypeError, ValueError):
        raise ValueError(f"{what} must be a number") from None
    if not lo <= f <= hi:
        raise ValueError(f"{what} {f} is outside Iran ({lo}..{hi})")
    return f


def locations(params: dict) -> list[tuple[float, float]]:
    """[(lat, lon)]; default okala.com's own point. `locations` may hold several 'lat,lon' strings."""
    raw = params.get("locations")
    if raw:
        items = raw if isinstance(raw, (list, tuple)) else str(raw).split(";")
        pts = []
        for it in items:
            a, _, b = str(it).partition(",")
            pts.append((_coord(a, 24.0, 40.5, "latitude"), _coord(b, 44.0, 63.5, "longitude")))
        if len(pts) > MAX_LOCATIONS:
            raise ValueError(f"at most {MAX_LOCATIONS} locations per request")
        return list(dict.fromkeys(pts))
    lat = params.get("lat", DEFAULT_LAT)
    lon = params.get("lon", DEFAULT_LON)
    return [(_coord(lat, 24.0, 40.5, "latitude"), _coord(lon, 44.0, 63.5, "longitude"))]


def build_urls(base_url: str, params: dict) -> list[str]:
    base = (base_url or DEFAULT_BASE_URL).rstrip("/")
    category = (params.get("category") or "").strip().lower()
    if not category:
        raise ValueError("Okala collection needs category (slug from okala.com/browse/<slug>, e.g. textile-detergent)")
    if not _SLUG.match(category):
        raise ValueError(f"not a category slug: {category!r}")
    return [f"{base}{NEARBY_PATH}?" + urlencode({"slug": category, "lat": lat, "lon": lon})
            for lat, lon in locations(params)]


# ---------------------------------------------------------------- normalisation
def _num(v) -> float | None:
    if isinstance(v, bool) or v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _toman(v) -> float | None:
    v = _num(v)
    return None if v is None or v <= 0 else round(v / RIAL_PER_TOMAN, 2)


def normalise_product(p: dict, store: dict, store_rank: int, shelf_rank: int, brands: dict,
                      observed_at: str, slug: str | None, point: tuple) -> dict:
    if not isinstance(p, dict) or _num(p.get("id")) is None:
        raise ParseError("product without an id")
    offer_id = str(int(p["id"]))
    master = str(int(_num(p["masterProductId"]))) if _num(p.get("masterProductId")) is not None else offer_id
    store_id = str(int(_num(p.get("storeId") or store.get("storeId")))) if _num(p.get("storeId") or store.get("storeId")) is not None else None
    sale, ref = _toman(p.get("okPrice")), _toman(p.get("price"))
    if sale is None and ref is not None:
        sale = ref                                   # only one price present: that is the price
    if sale is not None and ref is not None and ref <= sale:
        ref = None                                   # never invent a discount
    has_q = p.get("hasQuantity")
    qty = _num(p.get("quantity"))
    availability = ("in_stock" if has_q else "out_of_stock") if isinstance(has_q, bool) else \
        ("in_stock" if qty and qty > 0 else "unknown")
    brand_id = _num(p.get("brandId"))
    name = (p.get("name") or "").strip() or None
    return {
        "platform": PLATFORM,
        "platform_product_id": f"okala-{master}@{store_id}",   # one offer = product x store
        "master_product_id": master,
        "okala_offer_id": offer_id,
        "store_id": store_id,
        "store_name": store.get("storeName"),
        "store_distance_km": round(_num(store.get("distance")), 2) if _num(store.get("distance")) is not None else None,
        "store_rate": _num(store.get("rate")),
        "store_position": store_rank,
        "result_rank": shelf_rank,                      # position on that store's shelf, as served
        "title": name,
        "brand_id": str(int(brand_id)) if brand_id is not None else None,
        "brand": brands.get(int(brand_id)) if brand_id is not None else None,
        "category_slug": slug,
        "sale_price": sale,
        "list_price": ref,
        "discount_pct": round((ref - sale) / ref, 6) if sale and ref else None,
        "discount_percent_shown": _num(p.get("discountPercent")),
        "sale_price_rial": _num(p.get("okPrice")),
        "list_price_rial": _num(p.get("price")),
        "price_unit": "toman",
        "availability": availability,
        "quantity": qty,
        "max_order_limit": _num(p.get("maxOrderLimit")),
        "pinned": bool(p.get("pinned")),
        "is_bundle": bool(p.get("isBundle")),
        "location": {"lat": point[0], "lon": point[1]},
        "url": f"{WEB_BASE_URL}/product/{offer_id}",
        "observed_at": observed_at,
    }


def parse_response(url: str, body: str, *, now: datetime | None = None) -> list[dict]:
    try:
        doc = json.loads(body)
    except (TypeError, ValueError):
        raise ParseError("response is not JSON (blocked, challenge page, or the endpoint changed)") from None
    if not isinstance(doc, dict) or doc.get("success") is False:
        raise ParseError(f"Okala answered an error: {doc.get('errorMessage') if isinstance(doc, dict) else doc!r}")
    if not isinstance(doc.get("data"), list):
        raise ParseError("answer without a 'data' list of stores")
    q = {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
    point = (_num(q.get("lat")), _num(q.get("lon")))
    brands = {int(b["legacyId"]): b.get("name") for b in doc.get("brands") or []
              if isinstance(b, dict) and _num(b.get("legacyId")) is not None}
    observed_at = (now or datetime.now(timezone.utc)).isoformat()
    out = []
    for s_rank, entry in enumerate(doc["data"], start=1):
        if not isinstance(entry, dict) or not isinstance(entry.get("products"), list):
            raise ParseError("store entry without a products list")
        store = entry.get("store") if isinstance(entry.get("store"), dict) else {}
        for p_rank, p in enumerate(entry["products"], start=1):
            out.append(normalise_product(p, store, s_rank, p_rank, brands, observed_at, q.get("slug"), point))
    return out


# ---------------------------------------------------------------- PageParser implementations
class OkalaJsonParser:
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
    Capability.SEARCH_RESULTS: OkalaJsonParser(Capability.SEARCH_RESULTS),
    Capability.PRODUCTS: OkalaJsonParser(Capability.PRODUCTS),
    Capability.AVAILABILITY: OkalaJsonParser(Capability.AVAILABILITY),
    Capability.PRICES: OkalaJsonParser(Capability.PRICES, keep=_priced),
    Capability.PROMOTIONS: OkalaJsonParser(Capability.PROMOTIONS, keep=_discounted),
}


def register() -> None:
    for cap, parser in PARSER_BY_CAPABILITY.items():
        PARSERS.setdefault((PLATFORM, cap), parser)


register()
