"""Okala and Snapp Market public collectors: URLs, normalisation of REAL answers (trimmed, see
tests/fixtures/README.md), fail-closed behaviour. No test touches the internet."""

import json
from dataclasses import replace
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from app.config import load_settings
from app.connectors import okala_public as ok
from app.connectors import probe
from app.connectors import snappmarket_public as sm
from app.connectors.base import AccessStatus, Capability, ParseError
from app.connectors.http import PoliteHttpClient
from app.connectors.platforms import get_connector

FIX = Path(__file__).parent / "fixtures"
OK = (FIX / "okala" / "nearby_textile_detergent.json").read_text(encoding="utf-8")
SM = (FIX / "snappmarket" / "laundry_page0.json").read_text(encoding="utf-8")
SUGG = (FIX / "snappmarket" / "suggest.json").read_text(encoding="utf-8")


# ================================================================ Okala
def test_okala_url_defaults_to_the_sites_own_point():
    [u] = ok.build_urls("", {"category": "textile-detergent"})
    p = urlsplit(u)
    assert p.netloc == "apigateway.okala.com" and p.path == ok.NEARBY_PATH
    q = parse_qs(p.query)
    assert q["slug"] == ["textile-detergent"] and float(q["lat"][0]) == ok.DEFAULT_LAT
    two = ok.build_urls(ok.DEFAULT_BASE_URL, {"category": "home-hygiene", "locations": "35.7,51.4;32.65,51.67"})
    assert len(two) == 2 and "lat=32.65" in two[1]


@pytest.mark.parametrize("params", [{}, {"category": "../x"}, {"category": "a", "lat": 10},
                                    {"category": "a", "lon": "x"}, {"category": "a", "locations": ";".join(["35,51"] * 3 + ["36,51", "37,51", "38,51"])}])
def test_okala_bad_parameters_are_refused(params):
    with pytest.raises(ValueError):
        ok.build_urls(ok.DEFAULT_BASE_URL, params)


def test_okala_real_answer_is_normalised_per_store_offer():
    url = ok.build_urls("", {"category": "textile-detergent"})[0]
    recs = ok.parse_response(url, OK)
    assert len(recs) == 6 and {r["store_id"] for r in recs} == {"55247", "4957"}
    persil, active_powder, _, active_liquid = recs[:4]
    # rial -> toman, okPrice = selling price, price = before discount
    assert persil["sale_price"] == 410_427 and persil["list_price"] == pytest.approx(432_028.4)
    assert persil["discount_percent_shown"] == 5 and persil["discount_pct"] == pytest.approx(0.05, abs=1e-3)
    assert persil["brand"] == "پرسیل" and persil["platform_product_id"] == "okala-194649@55247"
    assert (persil["store_position"], persil["result_rank"], persil["store_name"]) == (1, 1, "ونک خدامی")
    assert active_powder["list_price"] is None and active_powder["discount_pct"] is None   # equal prices
    assert active_powder["brand_id"] == "7" and active_powder["brand"] is None             # not in the facet list
    assert active_liquid["sale_price"] == 409_417.8 and active_liquid["result_rank"] == 4
    assert recs[2]["pinned"] is True
    other = [r for r in recs if r["store_id"] == "4957"]
    assert other[0]["platform_product_id"] == "okala-194649@4957" and other[0]["sale_price"] == 354_263.2
    assert other[-1]["availability"] == "out_of_stock" and other[-1]["store_position"] == 2


@pytest.mark.parametrize("body", ["<html>blocked</html>", '{"success": false, "errorMessage": "x"}',
                                  '{"success": true, "data": {}}', '{"success": true, "data": [{"products": [{"name": "no id"}]}]}'])
def test_okala_unexpected_answers_raise(body):
    with pytest.raises(ParseError):
        ok.parse_response(ok.build_urls("", {"category": "a"})[0], body)


# ================================================================ Snapp Market
def test_snapp_urls_for_category_and_search():
    u = sm.build_urls("", {"category": "tissues-household-cleaning", "sub_category": "laundry-detergent", "pages": 2})
    assert len(u) == 2
    q = parse_qs(urlsplit(u[1]).query)
    assert urlsplit(u[0]).path == sm.CATEGORY_PATH
    assert q["sub_category_slug"] == ["laundry-detergent"] and q["page"] == ["1"] and q["size"] == ["50"]
    assert "client" not in q and "UDID" not in q                       # the app's own identifiers are not sent
    [s] = sm.build_urls("", {"q": "مایع لباسشویی", "size": 20})
    qs = parse_qs(urlsplit(s).query)
    assert urlsplit(s).path == sm.SEARCH_PATH and qs["query"] == ["مایع لباسشویی"] and qs["superType[]"] == ["4"]
    assert "query=" in sm.suggest_url("", "مایع") and sm.top_keywords_url("").startswith(sm.DEFAULT_BASE_URL)


@pytest.mark.parametrize("params", [{}, {"q": "a", "category": "b"}, {"category": "A B"}, {"q": "a", "size": 51},
                                    {"q": "a", "pages": 6}, {"q": "x" * 101}, {"q": "a", "lat": 50}])
def test_snapp_bad_parameters_are_refused(params):
    with pytest.raises(ValueError):
        sm.build_urls("", params)


def test_snapp_real_answer_prices_are_toman_after_discount():
    url = sm.build_urls("", {"category": "tissues-household-cleaning", "sub_category": "laundry-detergent"})[0]
    first, softlan, emo, active_blue, _ = sm.parse_response(url, SM)
    assert first["sale_price"] == 228_500 and first["list_price"] is None and first["result_rank"] == 1
    # verified on the site: 873 000 struck through, 680 940 shown
    assert emo["list_price"] == 873_000 and emo["sale_price"] == 680_940 and emo["discount_percent_shown"] == 22
    assert softlan["sale_price"] == 120_398 and softlan["discount_pct"] == pytest.approx(9062 / 129460, abs=1e-6)
    assert active_blue["platform_product_id"] == "snappmarket-15022622" and "اکتیو" in active_blue["title"]
    assert first["total_items"] == 288 and first["availability"] == "unknown"
    assert first["price_basis"].startswith("lowest offer")


def test_snapp_rank_uses_the_page_size_actually_served():
    url = sm.build_urls("", {"q": "مایع لباسشویی", "page": 1})[0]          # asked for 50 per page
    body = SM.replace('"pagination":{"page":0,"size":50}', '"pagination":{"page":1,"size":10}')
    assert [r["result_rank"] for r in sm.parse_response(url, body)] == [11, 12, 13, 14, 15]


def test_snapp_categories_and_empty_answer_for_unknown_slug():
    body = ('{"status":true,"categories":[{"id":[731217],"title":"دستمال و شوینده","slug":"tissues-household-cleaning",'
            '"sub_categories":[{"id":731319,"title":"شستشوی لباس","slug":"laundry-detergent"}]}]}')
    [c] = sm.parse_categories(body)
    assert c["slug"] == "tissues-household-cleaning" and c["sub"] == [{"slug": "laundry-detergent", "title": "شستشوی لباس"}]
    assert sm.categories_url("").startswith(sm.DEFAULT_BASE_URL + sm.CATEGORIES_PATH)
    empty = '{"items":[],"total":0,"status":true,"code":200,"pagination":{"page":0,"size":50}}'   # real answer to a typo
    assert sm.parse_response(sm.build_urls("", {"category": "tissues-household-cleanig"})[0], empty) == []


def test_snapp_suggestions_and_bad_answers():
    assert sm.parse_suggestions(SUGG)[1] == "مایع لباسشویی اکتیو"
    with pytest.raises(ParseError):
        sm.parse_response(sm.build_urls("", {"q": "a"})[0], '{"status": false}')
    with pytest.raises(ParseError):
        sm.parse_suggestions("<html>")


# ================================================================ connector behaviour (both)
def _connector(platform, handler, enabled=True):
    s = load_settings()
    base = {"okala": ok.DEFAULT_BASE_URL, "snappmarket": sm.DEFAULT_BASE_URL}[platform]
    s = replace(s, http_min_interval_s=0, http_max_retries=1,
                platforms={**s.platforms, platform: replace(s.platforms[platform], public_collection_enabled=enabled,
                                                            public_base_url=base)})
    http = PoliteHttpClient(s, client=httpx.Client(transport=httpx.MockTransport(handler)), sleep=lambda _: None)
    return get_connector(platform, s, http=http)


PARAMS = {"okala": {"category": "textile-detergent"},
          "snappmarket": {"category": "tissues-household-cleaning", "sub_category": "laundry-detergent"}}
BODY = {"okala": OK, "snappmarket": SM}


@pytest.mark.parametrize("platform", ["okala", "snappmarket"])
def test_off_by_default_makes_no_request(platform):
    calls = []
    con = _connector(platform, lambda r: calls.append(r) or httpx.Response(200, text=BODY[platform]), enabled=False)
    assert con.fetch(Capability.PRICES, **PARAMS[platform]).status == AccessStatus.NOT_CONFIGURED and calls == []


@pytest.mark.parametrize("platform,n_prices,n_promos", [("okala", 6, 4), ("snappmarket", 5, 2)])
def test_enabled_collects_prices_and_only_real_promotions(platform, n_prices, n_promos):
    def h(r):
        return httpx.Response(404) if r.url.path == "/robots.txt" else httpx.Response(200, text=BODY[platform])
    con = _connector(platform, h)
    prices = con.fetch(Capability.PRICES, **PARAMS[platform])
    promos = con.fetch(Capability.PROMOTIONS, **PARAMS[platform])
    assert prices.status == AccessStatus.AVAILABLE and len(prices.records) == n_prices
    assert len(promos.records) == n_promos and all(r["list_price"] > r["sale_price"] for r in promos.records)


def test_offers_served_twice_are_kept_once_at_their_first_position():
    doc = json.loads(SM)
    a, b, c = doc["items"][:3]
    pages = {"0": [a, b, b], "1": [b, c]}             # a repeat inside page 0, and again on page 1

    def h(r):
        if r.url.path == "/robots.txt":
            return httpx.Response(404)
        page = r.url.params["page"]
        return httpx.Response(200, text=json.dumps({**doc, "items": pages[page],
                                                    "pagination": {"page": int(page), "size": 3}}))
    res = _connector("snappmarket", h).fetch(Capability.SEARCH_RESULTS, **PARAMS["snappmarket"], pages=2)
    ids = [r["platform_product_id"] for r in res.records]
    assert res.status == AccessStatus.AVAILABLE and res.duplicates_dropped == 2 and len(ids) == len(set(ids)) == 3
    assert [r["result_rank"] for r in res.records] == [1, 2, 5]       # site positions, not renumbered


@pytest.mark.parametrize("platform", ["okala", "snappmarket"])
def test_no_cookies_or_tokens_and_403_is_auth_required(platform):
    seen = []

    def h(r):
        seen.append(r)
        return httpx.Response(404) if r.url.path == "/robots.txt" else httpx.Response(403, text="forbidden")
    res = _connector(platform, h).fetch(Capability.PRICES, **PARAMS[platform])
    assert res.status == AccessStatus.AUTH_REQUIRED and res.records == []
    api = [r for r in seen if r.url.path != "/robots.txt"]
    assert len(api) == 1 and "authorization" not in api[0].headers and "cookie" not in api[0].headers


@pytest.mark.parametrize("platform", ["okala", "snappmarket"])
def test_robots_disallow_means_no_request(platform):
    seen = []

    def h(r):
        seen.append(r.url.path)
        return httpx.Response(200, text="User-agent: *\nDisallow: /") if r.url.path == "/robots.txt" \
            else httpx.Response(200, text=BODY[platform])
    res = _connector(platform, h).fetch(Capability.PRICES, **PARAMS[platform])
    assert res.status == AccessStatus.UNSUPPORTED and seen == ["/robots.txt"]


@pytest.mark.parametrize("url", ["http://snapp.market/x", "https://user:pw@snapp.market/x", "snapp.market/x"])
def test_probe_refuses_unsafe_urls(url):
    with pytest.raises(ValueError):
        probe.check_url(url)
