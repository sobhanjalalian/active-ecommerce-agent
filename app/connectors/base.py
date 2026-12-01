"""Common connector contract for Digikala, Snapp Market and Okala.

A connector never invents data. For every capability it reports how the data could be obtained and
whether that is possible right now (`AccessStatus`). Three access methods exist:

  official_api   needs a documented API contract + credentials from the platform (env vars)
  public_web     permitted public pages only; needs an explicitly enabled collector AND a verified
                 page parser for that capability (robots.txt and rate limits are always honoured)
  file_import    internal reports uploaded by a person (handled by app.ingestion, not here)

No private API endpoint mapping ships, because the platforms' API contracts were not available. The only
public parsers are Digikala's catalogue JSON parsers (digikala_public.py: search / category / product),
which are off unless DIGIKALA_PUBLIC_COLLECTION_ENABLED=true. Everything else reports
NOT_CONFIGURED / AUTH_REQUIRED / UNSUPPORTED with the reason, and the pipeline continues.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Callable, Protocol

from app.config import PlatformSettings
from app.connectors.http import CollectionError, PoliteHttpClient


class Capability(str, Enum):
    PRODUCTS = "products"
    PRICES = "prices"
    AVAILABILITY = "availability"
    PROMOTIONS = "promotions"
    SEARCH_RESULTS = "search_results"
    MEDIA_PLACEMENTS = "media_placements"
    CROSS_SELL = "cross_sell"
    CAMPAIGN_DATA = "campaign_data"
    SALES_DATA = "sales_data"


# visible to any shopper on the public site, so permitted public collection is conceivable
PUBLIC_CAPABILITIES = {Capability.PRODUCTS, Capability.PRICES, Capability.AVAILABILITY, Capability.PROMOTIONS,
                       Capability.SEARCH_RESULTS, Capability.MEDIA_PLACEMENTS, Capability.CROSS_SELL}
# only the brand's seller/advertiser account can see these
PRIVATE_CAPABILITIES = {Capability.CAMPAIGN_DATA, Capability.SALES_DATA}


class AccessStatus(str, Enum):
    AVAILABLE = "AVAILABLE"
    NOT_CONFIGURED = "NOT_CONFIGURED"
    AUTH_REQUIRED = "AUTH_REQUIRED"
    UNSUPPORTED = "UNSUPPORTED"
    TEMPORARILY_UNAVAILABLE = "TEMPORARILY_UNAVAILABLE"
    RATE_LIMITED = "RATE_LIMITED"
    ERROR = "ERROR"


class ParseError(Exception):
    """The page did not have the expected structure: record the error, produce no data."""


class PageParser(Protocol):
    """A verified parser for one (platform, capability). Must raise ParseError on unexpected HTML."""

    def urls(self, base_url: str, params: dict) -> list[str]: ...

    def parse(self, url: str, html: str) -> list[dict]: ...


# (platform, capability) -> parser. Digikala's public parsers register themselves from digikala_public.py
# (inactive until enabled in .env); add others only after checking the page structure and the site's
# terms of use. Tests register fakes here.
PARSERS: dict[tuple[str, Capability], PageParser] = {}


@dataclass
class MethodStatus:
    method: str
    status: AccessStatus
    reason: str


@dataclass
class FetchResult:
    platform: str
    capability: Capability
    status: AccessStatus
    method: str | None
    reason: str
    records: list[dict] = field(default_factory=list)
    raw: list[dict] = field(default_factory=list)        # {url, status_code, body} before any parsing
    duplicates_dropped: int = 0                          # offers the site served more than once (first kept)
    request_id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    fetched_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


class BaseConnector:
    platform: str = ""
    display_name: str = ""
    # what the platform requires for private data, documented for the manager
    private_access_note: str = "requires the brand's seller/advertiser account access granted by the platform"

    def __init__(self, settings: PlatformSettings, http: PoliteHttpClient | None = None):
        self.settings = settings
        self.http = http

    # ---------------------------------------------------------------- status
    def method_statuses(self, cap: Capability) -> list[MethodStatus]:
        out = []
        s = self.settings
        if not s.api_configured:
            out.append(MethodStatus("official_api",
                                    AccessStatus.AUTH_REQUIRED if cap in PRIVATE_CAPABILITIES else AccessStatus.NOT_CONFIGURED,
                                    f"no API credentials ({self.platform.upper()}_API_BASE_URL / _API_TOKEN); "
                                    + (self.private_access_note if cap in PRIVATE_CAPABILITIES else "optional")))
        else:
            out.append(MethodStatus("official_api", AccessStatus.UNSUPPORTED,
                                    "credentials present but no documented endpoint contract is implemented for this "
                                    "capability; supply the platform's API documentation to add it"))
        if cap in PUBLIC_CAPABILITIES:
            if not s.public_collection_enabled:
                out.append(MethodStatus("public_web", AccessStatus.NOT_CONFIGURED,
                                        f"public collection disabled ({self.platform.upper()}_PUBLIC_COLLECTION_ENABLED); "
                                        "enable only after reviewing the site's terms of use"))
            elif not s.public_base_url:
                out.append(MethodStatus("public_web", AccessStatus.NOT_CONFIGURED,
                                        f"{self.platform.upper()}_PUBLIC_BASE_URL is not set"))
            elif (self.platform, cap) not in PARSERS:
                out.append(MethodStatus("public_web", AccessStatus.UNSUPPORTED,
                                        "no verified page parser for this capability yet; nothing is collected"))
            elif self.http is None:
                out.append(MethodStatus("public_web", AccessStatus.NOT_CONFIGURED, "no HTTP client"))
            else:
                out.append(MethodStatus("public_web", AccessStatus.AVAILABLE, "verified parser + permitted collection"))
        else:
            out.append(MethodStatus("public_web", AccessStatus.UNSUPPORTED,
                                    "not visible on public pages; use the official API or internal file import"))
        return out

    def capability_status(self, cap: Capability) -> MethodStatus:
        ms = self.method_statuses(cap)
        for m in ms:
            if m.status == AccessStatus.AVAILABLE:
                return m
        # most actionable non-available status first
        order = [AccessStatus.AUTH_REQUIRED, AccessStatus.NOT_CONFIGURED, AccessStatus.UNSUPPORTED]
        return sorted(ms, key=lambda m: order.index(m.status) if m.status in order else 99)[0]

    def health_check(self) -> dict:
        caps = []
        for cap in Capability:
            best = self.capability_status(cap)
            caps.append({"capability": cap.value, "status": best.status.value, "method": best.method,
                         "reason": best.reason,
                         "methods": [{"method": m.method, "status": m.status.value, "reason": m.reason}
                                     for m in self.method_statuses(cap)]})
        n_avail = sum(c["status"] == AccessStatus.AVAILABLE.value for c in caps)
        return {"platform": self.platform, "display_name": self.display_name,
                "checked_at": datetime.now(timezone.utc).isoformat(),
                "connected": n_avail > 0, "available_capabilities": n_avail, "capabilities": caps}

    # ---------------------------------------------------------------- fetching
    def fetch(self, cap: Capability, **params) -> FetchResult:
        best = self.capability_status(cap)
        if best.status != AccessStatus.AVAILABLE:
            return FetchResult(self.platform, cap, best.status, best.method, best.reason)
        if best.method == "public_web":
            return self._fetch_public(cap, params)
        return FetchResult(self.platform, cap, AccessStatus.UNSUPPORTED, best.method, "no handler")

    def _fetch_public(self, cap: Capability, params: dict) -> FetchResult:
        parser = PARSERS[(self.platform, cap)]
        res = FetchResult(self.platform, cap, AccessStatus.AVAILABLE, "public_web", "ok")
        seen: set = set()
        try:
            for url in parser.urls(self.settings.public_base_url, params):
                r = self.http.get(url)
                res.raw.append({"url": r.url, "status_code": r.status_code, "body": r.text, "attempts": r.attempts})
                for rec in parser.parse(r.url, r.text):
                    # a site can serve the same offer twice (inside one page, or again on a later page when
                    # its order shifts between requests); keep the first, at the position it was first shown
                    key = rec.get("platform_product_id")
                    if key is not None and key in seen:
                        res.duplicates_dropped += 1
                        continue
                    seen.add(key)
                    rec.setdefault("source_url", r.url)
                    res.records.append(rec)
        except CollectionError as e:
            res.status, res.reason, res.records = AccessStatus(e.status), e.reason, []
        except ParseError as e:
            res.status, res.reason, res.records = AccessStatus.ERROR, f"page structure changed or unexpected: {e}", []
        return res

    # the contract's named operations
    def fetch_products(self, **p) -> FetchResult: return self.fetch(Capability.PRODUCTS, **p)
    def fetch_prices(self, **p) -> FetchResult: return self.fetch(Capability.PRICES, **p)
    def fetch_availability(self, **p) -> FetchResult: return self.fetch(Capability.AVAILABILITY, **p)
    def fetch_promotions(self, **p) -> FetchResult: return self.fetch(Capability.PROMOTIONS, **p)
    def fetch_search_results(self, **p) -> FetchResult: return self.fetch(Capability.SEARCH_RESULTS, **p)
    def fetch_media_placements(self, **p) -> FetchResult: return self.fetch(Capability.MEDIA_PLACEMENTS, **p)
    def fetch_cross_sell(self, **p) -> FetchResult: return self.fetch(Capability.CROSS_SELL, **p)
    def fetch_campaign_data(self, **p) -> FetchResult: return self.fetch(Capability.CAMPAIGN_DATA, **p)
    def fetch_sales_data(self, **p) -> FetchResult: return self.fetch(Capability.SALES_DATA, **p)


Factory = Callable[[PlatformSettings, PoliteHttpClient | None], BaseConnector]
