"""The three platform connectors. They share the contract in base.py; what differs is only identity
and the documented access requirements. Public catalogue parsers live in digikala_public.py,
okala_public.py and snappmarket_public.py (imported below so they are registered); they stay inactive until enabled in .env."""

from __future__ import annotations

from app.config import Settings, load_settings
from app.connectors.base import BaseConnector
from app.connectors.http import PoliteHttpClient
from app.connectors import digikala_public  # noqa: F401  (registers Digikala parsers; off by default)
from app.connectors import okala_public  # noqa: F401  (registers Okala parsers; off by default)
from app.connectors import snappmarket_public  # noqa: F401  (registers Snapp Market parsers; off by default)


class DigikalaConnector(BaseConnector):
    platform = "digikala"
    display_name = "دیجی‌کالا"
    private_access_note = ("campaign and sales data require Digikala seller-center / advertising access "
                           "for the Active account; until then import them from internal reports")


class SnappMarketConnector(BaseConnector):
    platform = "snappmarket"
    display_name = "اسنپ‌مارکت"
    private_access_note = ("campaign and sales data require a Snapp Market supplier/advertiser agreement; "
                           "until then import them from internal reports")


class OkalaConnector(BaseConnector):
    platform = "okala"
    display_name = "اکالا"
    private_access_note = ("campaign and sales data require Okala supplier access; "
                           "until then import them from internal reports")


CONNECTORS: dict[str, type[BaseConnector]] = {c.platform: c for c in
                                               (DigikalaConnector, SnappMarketConnector, OkalaConnector)}


def get_connector(platform: str, settings: Settings | None = None, http: PoliteHttpClient | None = None) -> BaseConnector:
    s = settings or load_settings()
    if platform not in CONNECTORS:
        raise KeyError(platform)
    ps = s.platforms[platform]
    if http is None and ps.public_collection_enabled:
        http = PoliteHttpClient(s)
    return CONNECTORS[platform](ps, http)


def all_connectors(settings: Settings | None = None) -> list[BaseConnector]:
    s = settings or load_settings()
    return [get_connector(p, s) for p in CONNECTORS]
