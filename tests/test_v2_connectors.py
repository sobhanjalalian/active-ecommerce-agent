"""Connector contract: honest status without credentials, polite HTTP, isolation of failures.
No test touches the internet: HTTP goes through httpx.MockTransport."""

from dataclasses import replace

import httpx
import pytest

from app.config import load_settings
from app.connectors import base
from app.connectors.base import AccessStatus, Capability, ParseError
from app.connectors.http import PoliteHttpClient
from app.connectors.platforms import CONNECTORS, all_connectors, get_connector
from app.ingestion.runner import collect, collect_all


def test_three_connectors_share_one_contract():
    assert set(CONNECTORS) == {"digikala", "snappmarket", "okala"}
    for c in all_connectors(load_settings()):
        assert isinstance(c, base.BaseConnector)
        for op in ("health_check", "fetch_products", "fetch_prices", "fetch_availability", "fetch_promotions",
                   "fetch_search_results", "fetch_media_placements", "fetch_cross_sell", "fetch_campaign_data",
                   "fetch_sales_data"):
            assert callable(getattr(c, op))


def test_without_credentials_nothing_is_fetched_and_status_is_explicit(monkeypatch):
    for k in ("DIGIKALA_API_BASE_URL", "DIGIKALA_API_TOKEN", "DIGIKALA_PUBLIC_COLLECTION_ENABLED"):
        monkeypatch.delenv(k, raising=False)
    c = get_connector("digikala", load_settings())
    h = c.health_check()
    assert h["connected"] is False and h["available_capabilities"] == 0
    st = {x["capability"]: x["status"] for x in h["capabilities"]}
    assert st["sales_data"] == "AUTH_REQUIRED" and st["campaign_data"] == "AUTH_REQUIRED"
    assert st["prices"] == "NOT_CONFIGURED"
    r = c.fetch_prices()
    assert r.status == AccessStatus.NOT_CONFIGURED and r.records == [] and r.reason


def test_credentials_without_documented_contract_are_unsupported_not_guessed(monkeypatch):
    monkeypatch.setenv("OKALA_API_BASE_URL", "https://api.example.invalid")
    monkeypatch.setenv("OKALA_API_TOKEN", "t")
    r = get_connector("okala", load_settings()).fetch_campaign_data()
    assert r.status == AccessStatus.UNSUPPORTED and r.records == []


# ---------------------------------------------------------------- public collection with a fake parser
class FakeParser:
    def urls(self, base_url, params):
        return [base_url + "/p/1"]

    def parse(self, url, html):
        if "<price>" not in html:
            raise ParseError("price element missing")
        price = int(html.split("<price>")[1].split("</price>")[0])
        return [{"platform_product_id": "dkp-1", "sale_price": price, "list_price": 120,
                 "observed_at": "2026-11-01T10:00:00+00:00"}]


def _connector(monkeypatch, handler, robots="User-agent: *\nAllow: /\n"):
    monkeypatch.setenv("DIGIKALA_PUBLIC_COLLECTION_ENABLED", "true")
    monkeypatch.setenv("DIGIKALA_PUBLIC_BASE_URL", "https://shop.example")
    monkeypatch.setitem(base.PARSERS, ("digikala", Capability.PRICES), FakeParser())
    calls = []

    def route(req: httpx.Request):
        calls.append(str(req.url))
        if req.url.path == "/robots.txt":
            return httpx.Response(200, text=robots)
        return handler(req)

    s = replace(load_settings(), http_min_interval_s=0.0, http_max_retries=3)
    http = PoliteHttpClient(s, httpx.Client(transport=httpx.MockTransport(route)), sleep=lambda _: None)
    return get_connector("digikala", s, http), calls


def test_public_collection_parses_a_permitted_page(monkeypatch):
    c, calls = _connector(monkeypatch, lambda r: httpx.Response(200, text="<price>100</price>"))
    r = c.fetch_prices()
    assert r.status == AccessStatus.AVAILABLE and r.records[0]["sale_price"] == 100
    assert r.raw[0]["body"] == "<price>100</price>"           # raw kept before parsing
    assert calls[0].endswith("/robots.txt")


def test_robots_disallow_means_no_page_request(monkeypatch):
    c, calls = _connector(monkeypatch, lambda r: httpx.Response(200, text="<price>1</price>"),
                          robots="User-agent: *\nDisallow: /\n")
    r = c.fetch_prices()
    assert r.status == AccessStatus.UNSUPPORTED and r.records == []
    assert all(u.endswith("/robots.txt") for u in calls)


def test_rate_limit_is_retried_then_reported(monkeypatch):
    c, calls = _connector(monkeypatch, lambda r: httpx.Response(429))
    r = c.fetch_prices()
    assert r.status == AccessStatus.RATE_LIMITED and r.records == []
    assert len([u for u in calls if u.endswith("/p/1")]) == 3          # max retries, with backoff


def test_auth_wall_is_reported_not_bypassed(monkeypatch):
    c, calls = _connector(monkeypatch, lambda r: httpx.Response(403))
    r = c.fetch_prices()
    assert r.status == AccessStatus.AUTH_REQUIRED
    assert len([u for u in calls if u.endswith("/p/1")]) == 1          # no retry on 403


def test_changed_page_structure_yields_error_and_no_data(monkeypatch):
    c, _ = _connector(monkeypatch, lambda r: httpx.Response(200, text="<html>captcha</html>"))
    r = c.fetch_prices()
    assert r.status == AccessStatus.ERROR and r.records == [] and "structure" in r.reason


def test_live_collection_is_stored_with_live_origin(monkeypatch, v2_engine):
    c, _ = _connector(monkeypatch, lambda r: httpx.Response(200, text="<price>90</price>"))
    out = collect(v2_engine, "digikala", Capability.PRICES, actor="t", connector=c)
    assert out["status"] == "ok" and out["valid"] == 1 and out["origin"] == "LIVE"


def test_one_platform_failing_does_not_stop_the_others(monkeypatch, v2_engine):
    import app.ingestion.runner as runner
    real = runner.get_connector

    def flaky(p, s=None, http=None):
        if p == "snappmarket":
            raise RuntimeError("boom")
        return real(p, s, http)

    monkeypatch.setattr(runner, "get_connector", flaky)
    out = collect_all(v2_engine, Capability.PRICES, actor="t")
    by = {o["platform"]: o for o in out}
    assert by["snappmarket"]["status"] == "failed" and "boom" in by["snappmarket"]["reason"]
    assert by["digikala"]["status"] == "unavailable" and by["okala"]["status"] == "unavailable"


@pytest.mark.live
def test_live_robots_probe():
    """Opt-in (pytest -m live): only checks robots.txt reachability; collects nothing."""
    pytest.skip("live connector checks are opt-in and need network + enabled collection")
