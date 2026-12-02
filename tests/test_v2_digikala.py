"""Digikala public catalogue collector: URL building, JSON normalisation, polite connector behaviour,
storage through the ingestion pipeline, and the /api/v2/digikala routes.
No test touches the internet: responses are synthetic fixtures served through httpx.MockTransport."""

from dataclasses import replace
from pathlib import Path
from urllib.parse import unquote

import httpx
import pytest
from fastapi.testclient import TestClient

from api import auth
from api.main import app
from app import api_v2
from app.config import load_settings
from app.connectors import digikala_public as dk
from app.connectors.base import AccessStatus, Capability, ParseError
from app.connectors.http import PoliteHttpClient
from app.connectors.platforms import get_connector
from app.ingestion.runner import collect

FIX = Path(__file__).parent / "fixtures" / "digikala"
SEARCH = (FIX / "search_page1.json").read_text(encoding="utf-8")
PRODUCT = (FIX / "product_1001.json").read_text(encoding="utf-8")


# ---------------------------------------------------------------- URLs
def test_urls_for_search_category_and_products():
    u = dk.build_urls("https://api.digikala.com/", {"q": "شامپو اکتیو", "pages": 2})
    assert len(u) == 2 and u[1].endswith("&page=2")
    assert unquote(u[0]) == "https://api.digikala.com/discovery/api/v1/search?q=شامپو اکتیو&page=1"
    assert dk.build_urls("", {"category": "category-shampoo"}) == \
        ["https://api.digikala.com/discovery/api/v2/categories/shampoo/products?columns_per_page=2&page=1"]
    assert dk.build_urls("", {"category": "clothes-detergents", "pages": 2})[1].endswith("clothes-detergents/products?columns_per_page=2&page=2")
    assert dk.build_urls("https://api.digikala.com", {"product_ids": ["dkp-12", 34, "12"]}) == \
        ["https://api.digikala.com/v2/product/12/", "https://api.digikala.com/v2/product/34/"]


@pytest.mark.parametrize("params", [{}, {"q": "a", "category": "b"}, {"q": "a", "pages": 6},
                                    {"category": "../etc"}, {"product_id": "abc"}, {"q": "x" * 101}])
def test_bad_parameters_are_refused_before_any_request(params):
    with pytest.raises(ValueError):
        dk.build_urls("https://api.digikala.com", params)


# ---------------------------------------------------------------- normalisation
def test_listing_is_normalised_to_toman_with_honest_reference_price():
    recs = dk.parse_response("https://api.digikala.com/v1/search/?q=x&page=1", SEARCH)
    a, b, c = recs
    assert a["platform_product_id"] == "dkp-1001" and a["title"].startswith("شامپو نمونه یک")
    assert a["sale_price"] == 120_000 and a["list_price"] == 150_000 and a["discount_pct"] == pytest.approx(0.2)
    assert a["sale_price_rial"] == 1_200_000 and a["price_unit"] == "toman"
    assert a["availability"] == "in_stock" and a["is_incredible_offer"] and a["seller"] == "فروشگاه نمونه"
    assert a["url"] == "https://www.digikala.com/product/dkp-1001/" and a["brand"] == "اکتیو"
    assert (a["result_rank"], a["total_pages"], a["total_items"]) == (1, 7, 140)
    assert b["discount_pct"] is None or b["discount_pct"] == 0          # same price: no discount invented
    assert c["sale_price"] is None and c["availability"] == "out_of_stock"   # default_variant == []


def test_product_page_and_reference_below_sale_price():
    rec, = dk.parse_response("https://api.digikala.com/v2/product/1001/", PRODUCT)
    assert rec["brand"] == "اکتیو" and rec["category"] == "شامپو" and rec["sale_price"] == 120_000
    odd = dk.normalise_product({"id": 5, "status": "marketable", "default_variant": {
        "price": {"selling_price": 2000, "rrp_price": 1000}}}, "2026-11-30T00:00:00+00:00")
    assert odd["list_price"] is None and odd["discount_pct"] is None


@pytest.mark.parametrize("body,msg", [("<html>challenge</html>", "not JSON"),
                                      ('{"status": 403, "data": {}}', "status 403"),
                                      ('{"status": 200, "data": {"items": []}}', "data.products"),
                                      ('{"status": 200, "data": {"products": [{"title_fa": "x"}]}}', "id")])
def test_unexpected_responses_raise_parse_error(body, msg):
    with pytest.raises(ParseError, match=msg):
        dk.parse_response("https://api.digikala.com/v1/search/?q=x&page=1", body)


# ---------------------------------------------------------------- connector
def _connector(monkeypatch, handler, robots_status=404):
    monkeypatch.setenv("DIGIKALA_PUBLIC_COLLECTION_ENABLED", "true")
    monkeypatch.setenv("DIGIKALA_PUBLIC_BASE_URL", "https://api.digikala.com")
    calls = []

    def route(req: httpx.Request):
        calls.append(str(req.url))
        if req.url.path == "/robots.txt":
            return httpx.Response(robots_status, text="")
        return handler(req)

    s = replace(load_settings(), http_min_interval_s=0.0)
    http = PoliteHttpClient(s, httpx.Client(transport=httpx.MockTransport(route)), sleep=lambda _: None)
    return get_connector("digikala", s, http), calls


def _json(req):
    return httpx.Response(200, text=PRODUCT if "/product/" in req.url.path else SEARCH,
                          headers={"content-type": "application/json"})


def test_off_by_default_and_nothing_is_requested(monkeypatch):
    for k in ("DIGIKALA_PUBLIC_COLLECTION_ENABLED", "DIGIKALA_PUBLIC_BASE_URL"):
        monkeypatch.delenv(k, raising=False)
    c = get_connector("digikala", load_settings())
    assert c.http is None                                              # no HTTP client is even built
    r = c.fetch_search_results(q="شامپو")
    assert r.status == AccessStatus.NOT_CONFIGURED and r.records == []
    web = [m for m in c.method_statuses(Capability.SEARCH_RESULTS) if m.method == "public_web"][0]
    assert web.status == AccessStatus.NOT_CONFIGURED and "disabled" in web.reason


def test_enabled_search_any_query_and_capability_filters(monkeypatch):
    c, calls = _connector(monkeypatch, _json)
    r = c.fetch_search_results(q="مسواک")                    # any product, not only Active
    assert r.status == AccessStatus.AVAILABLE and len(r.records) == 3
    assert calls[0].endswith("/robots.txt") and "/discovery/api/v1/search" in calls[1]
    assert [x["platform_product_id"] for x in c.fetch_prices(q="مسواک").records] == ["dkp-1001", "dkp-1002"]
    assert [x["platform_product_id"] for x in c.fetch_promotions(q="مسواک").records] == ["dkp-1001"]
    assert len(c.fetch_availability(q="مسواک").records) == 3


def test_robots_disallow_blocks_digikala_too(monkeypatch):
    c, calls = _connector(monkeypatch, _json, robots_status=403)
    r = c.fetch_search_results(q="x")
    assert r.status == AccessStatus.UNSUPPORTED and r.records == []
    assert all(u.endswith("/robots.txt") for u in calls)


def test_blocked_page_is_an_error_with_no_data(monkeypatch):
    c, _ = _connector(monkeypatch, lambda r: httpx.Response(200, text="<html>captcha</html>"))
    r = c.fetch_prices(category="category-shampoo")
    assert r.status == AccessStatus.ERROR and r.records == [] and "not JSON" in r.reason


def test_collected_prices_are_stored_as_live_observations(monkeypatch, v2_engine):
    c, _ = _connector(monkeypatch, _json)
    out = collect(v2_engine, "digikala", Capability.PRICES, actor="t", connector=c, q="شامپو")
    assert out["status"] == "ok" and out["origin"] == "LIVE" and out["valid"] == 2 and out["rejected"] == 0


# ---------------------------------------------------------------- HTTP routes
@pytest.fixture()
def client(v2_engine, tmp_path, monkeypatch):
    monkeypatch.setattr(auth, "REVOKED", tmp_path / "revoked.json")
    auth._fail.clear()
    app.dependency_overrides[api_v2.engine] = lambda: v2_engine
    c = TestClient(app)
    yield c
    app.dependency_overrides.clear()


def _login(c):
    assert c.post("/api/auth/login", json={"email": auth.admin_email(),
                                           "password": auth.DEFAULT_PASSWORD}).status_code == 200


def test_routes_need_login_and_report_disabled_state(client, monkeypatch):
    monkeypatch.delenv("DIGIKALA_PUBLIC_COLLECTION_ENABLED", raising=False)
    api_v2._dk_cache.clear()
    assert client.get("/api/v2/digikala/search?q=x").status_code == 401
    _login(client)
    st = client.get("/api/v2/digikala/status").json()
    assert st["enabled"] is False and st["capabilities"]["search_results"]["status"] == "NOT_CONFIGURED"
    r = client.get("/api/v2/digikala/search", params={"q": "شامپو"}).json()
    assert r["status"] == "NOT_CONFIGURED" and r["items"] == []


def test_routes_search_product_collect_with_a_mocked_site(client, monkeypatch, v2_engine):
    con, _ = _connector(monkeypatch, _json)
    app.dependency_overrides[api_v2.digikala_connector] = lambda: con
    _login(client)
    r = client.get("/api/v2/digikala/search", params={"q": "شامپو"}).json()
    assert r["status"] == "AVAILABLE" and r["count"] == 3 and r["pager"]["total_items"] == 140
    p = client.get("/api/v2/digikala/products/dkp-1001").json()
    assert p["item"]["sale_price"] == 120_000
    assert client.get("/api/v2/digikala/search").status_code == 422              # neither q nor category
    assert client.get("/api/v2/digikala/products/abc").status_code == 422
    out = client.post("/api/v2/digikala/collect", json={"capability": "promotions", "q": "شامپو"}).json()
    assert out["status"] == "ok" and out["valid"] == 1
    actions = {a["action"] for a in client.get("/api/v2/audit").json()}
    assert {"digikala.search", "digikala.product"} <= actions
