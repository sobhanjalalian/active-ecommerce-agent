"""Brand view of the market: brand detection, sizes, kinds, aggregation, the stored snapshot, and the report.
No internet. The Python rules and the console version (scripts/market_lib.js) must give the same numbers."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from app.connectors import digikala_public as dk
from app.connectors import okala_public as ok
from app.connectors import snappmarket_public as sm
from app.intelligence import brand_market as bm

ROOT = Path(__file__).resolve().parents[1]
FIX = Path(__file__).parent / "fixtures" / "market"
OKALA = (FIX / "okala_nearby.json").read_text(encoding="utf-8")
SNAPP = (FIX / "snapp_category.json").read_text(encoding="utf-8")
DK_SEARCH = (FIX / "digikala_search_v1.json").read_text(encoding="utf-8")
DK_CAT = (FIX / "digikala_category_v2.json").read_text(encoding="utf-8")

OK_URL = "https://apigateway.okala.com/api/unicorn/v2/products/nearby?slug=textile-detergent&lat=35.7&lon=51.4"
SM_URL = "https://svc.snapp.market/express-search/v1/pb/products?category_slug=x&page=0&size=50&lat=35.7&long=51.4"
DK_SEARCH_URL = "https://api.digikala.com/discovery/api/v1/search?q=x&page=1"
DK_CAT_URL = "https://api.digikala.com/discovery/api/v2/categories/clothes-detergents/products?columns_per_page=2&page=1"


def offers(platform, url, body):
    parse = {"okala": ok, "snappmarket": sm, "digikala": dk}[platform].parse_response
    return bm.offers_from_records(platform, parse(url, body))


# ---------------------------------------------------------------- brand, size, kind
@pytest.mark.parametrize("field,title,brand", [
    ("اکتیو", "هر عنوان", "اکتیو"),
    ("7001 پرسیل", "x", "پرسیل"),                                   # Digikala: "<id> <name>"
    ("متفرقه", "مایع لباسشویی جنرال اکتیو 2500 گرم", "اکتیو"),        # no brand field: the title decides
    ("", "مایع اکتیو امو 1.1 کیلوگرم", "امو"),                       # "Active Emo" is Emo's product
    (None, "مایع لباسشویی بدون نام برند", bm.OTHER),
    ("امو", "مایع اکتیو", "امو"),                                    # the site's own field wins over the title
    ("برف", "x", "برف"), ("سوپر برف", "x", "برف"),
    ("مشکين", "x", "مشکین"),                                         # Arabic ye is written as Persian ye
])
def test_brand_of(field, title, brand):
    assert bm.brand_of(field, title) == brand


def test_brand_names_are_whole_words_only():
    assert bm.brand_of("", "پودر تستی ویژه") == bm.OTHER            # "تست" inside another word is not the brand تست
    assert bm.brand_of("", "پودر تست 500 گرم") == "تست"


@pytest.mark.parametrize("title,size", [
    ("مایع لباسشویی اکتیو مدل 020 وزن 2500 میلی لیتر", (2.5, 1)),
    ("مایع لباسشویی جنرال اکتیو -2500 گرم بسته 2 عددی", (2.5, 2)),
    ("پودر ۵۰۰ گرمی", (0.5, 1)),
    ("مایع 1.5 کیلوگرمی", (1.5, 1)),
    ("مایع لباسشویی 2.5 لیتری سه عددی", (2.5, 1)),
    ("پودر لباسشویی اکتیو کد 001", None),
])
def test_parse_size(title, size):
    assert bm.parse_size(title) == size


def test_unit_price_is_per_kilo_or_litre():
    assert bm.unit_price(733_000, "مایع 2500 میلی لیتر") == pytest.approx(293_200)
    assert bm.unit_price(1_410_000, "مایع 2500 گرم بسته 2 عددی") == pytest.approx(282_000)
    assert bm.unit_price(100, "بدون اندازه") is None


@pytest.mark.parametrize("title,kind", [
    ("مایع لباسشویی اکتیو 2500 گرم", "liquid"), ("مایع لباسشویی کودک مای بیبی", "liquid_baby"),
    ("پودر ماشین لباسشویی اکتیو", "powder"), ("مایع نرم کننده حوله و لباس", "softener"),
    ("پودر لکه بر لباس ونیش", "stain"), ("قرص ماشین لباسشویی", "pods"), ("پاد ماشین لباسشویی", "pods"),
    ("ماسک صورت ورقه ای", "other"),
    ("ژل ضدعفونی کننده فوری دست ۴۵۰ میلی لیتری اکتیو", "sanitiser"), ("اسپری ضدعفونی کننده دست و سطوح 50 میلی لیتری", "sanitiser"),
    ("صابون صورت و بدن کرمی ۱۲۵ گرمی اکتیو", "soap"), ("صابون مایع دستشویی اکتیو", "hand_wash"), ("قرص ضدعفونی کننده توالت فرنگی", "pods"), ("پودر ماشین لباسشویی رشته صابونی یکتا 500 گرمی", "powder"),
    ("شامپو و نرم کننده مو", "hair_shampoo"), ("کاندیشنر مو اکتیو", "hair_conditioner"),
    ("مایع ظرفشویی اکتیو مدل Lemon حجم 750 گرم", "dish"), ("قرص ماشین ظرفشویی فینیش", "dish"),
    ("شامپو بدن کرمی اکتیو مدل Aloe Vera", "body_shampoo"), ("شامپو مو اکتیو مدل مغذی", "hair_shampoo"),
    ("شامپو بچه آبی اکتیو 250 گرمی", "baby_shampoo"), ("شامپو فرش و موکت", "surface"),
    ("نرم کننده مو اکتیو", "hair_conditioner"), ("نرم کننده مناسب موهای خشک و وز 300ml اکتیو", "hair_conditioner"),
    ("نرم‌کننده مخصوص موهای معمولی ۴۰۰ گرمی اکتیو", "hair_conditioner"), ("مایع نرم کننده حوله و لباس 2500 میلی لیتری سری Soft & Fresh", "softener"),
    ("مایع تیره‌شوی ۱۵۰۰ گرمی اکتیو", "liquid"), ("شیشه‌شوی ضدبخار ۵۰۰ میلی لیتری اکتیو", "surface"),
    ("مایع دستشویی اکتیو مدل صدفی", "hand_wash"), ("فوم دستشویی آبی اکتیو", "hand_wash"),
    ("دستمال کاغذی رولی سه لایه", "tissue"), ("مایع جرم گیر اکتیو", "toilet"), ("مایع سفید کننده اکتیو 1 لیتر", "toilet"),
    ("اسپری چند منظوره سطوح اکتیو", "surface"), ("شیشه پاک کن اکتیو", "surface"),
])
def test_kind_of(title, kind):
    assert bm.kind_of(title) == kind


# ---------------------------------------------------------------- the three sites -> offers
def test_okala_offers_use_site_brand_field_toman_and_stock():
    o = offers("okala", OK_URL, OKALA)
    assert len(o) == 48 and {x["av"] for x in o} == {"in", "out"}
    assert sum(x["av"] == "out" for x in o) == 1
    assert all(x["sale"] and x["sale"] < 10_000_000 for x in o)        # rial / 10 = toman, not rial
    assert {x["store"] for x in o} and len({x["store"] for x in o}) == 4


def test_snapp_offers_have_no_brand_field_so_the_title_decides():
    o = offers("snappmarket", SM_URL, SNAPP)
    assert len(o) == 40 and o[0]["rank"] == 1 and o[-1]["rank"] == 40
    assert all(x["av"] == "?" for x in o)
    assert any(x["brand"] == "اکتیو" for x in o) and any(x["brand"] == "پرسیل" for x in o)


def test_digikala_offers_search_and_category_shapes_give_the_same_products():
    a, b = offers("digikala", DK_SEARCH_URL, DK_SEARCH), offers("digikala", DK_CAT_URL, DK_CAT)
    assert len(a) == len(b) == 7
    assert [(x["brand"], x["sale"], x["list"], x["av"], x["rank"]) for x in a] == \
           [(x["brand"], x["sale"], x["list"], x["av"], x["rank"]) for x in b]
    assert a[0]["sale"] == 733_000 and a[0]["list"] == 765_000          # rial / 10
    assert a[2]["brand"] == "اکتیو" and a[2]["list"] is None            # brand field says "متفرقه": title decides; no discount
    assert a[5]["brand"] == "امو"
    assert a[4]["av"] == "out" and a[6]["av"] == "out" and a[6]["sale"] is None   # default_variant == []


def test_digikala_sponsored_brand_is_kept():
    recs = dk.parse_response(DK_CAT_URL, DK_CAT)
    assert {r["sponsored_brand"] for r in recs} == {"سافتلن"}
    assert (recs[0]["total_items"], recs[0]["total_pages"]) == (3743, 100)


# ---------------------------------------------------------------- aggregation
def test_aggregate_digikala_fixture():
    a = bm.aggregate_all(offers("digikala", DK_SEARCH_URL, DK_SEARCH))
    act = a["brands"]["اکتیو"]
    # 1001 (brand field), 1003 (field says "misc": the title names Active), 1007 (out of stock, no price)
    assert (act["n"], act["products"], act["disc"], act["disc_pct"]) == (3, 3, 1, 4.2)
    assert act["sale_med"] == 1_071_500 and act["rank_best"] == 1 and act["in_n"] == 2 and act["out_n"] == 1
    assert a["brands"]["پرسیل"]["disc_pct"] == 25.0
    assert a["kinds"]["liquid"]["brands"]["اکتیو"]["n"] == 3
    assert a["kind_counts"]["powder"] == 1 and a["kind_counts"]["liquid_baby"] == 1


def test_discount_is_never_invented_and_median_is_over_discounted_offers_only():
    L = [bm.offer("ب", "x", 80, 100, "in", 1), bm.offer("ب", "x", 90, 90, "in", 2), bm.offer("ب", "x", 120, 100, "in", 3)]
    b = bm.aggregate(L)["brands"]["ب"]
    assert b["disc"] == 1 and b["disc_pct"] == 20.0 and b["top10"] == 3


def test_compact_keeps_the_own_brand_even_when_it_is_small():
    L = [bm.offer(f"b{i}", "x", 10, None, "in", i + 1) for i in range(20) for _ in range(3)] + [bm.offer(bm.OWN, "x", 9, None, "in", 99)]
    s = bm.scope(L)
    assert len(s["brands"]) == 15 and bm.OWN in s["brands"]
    assert len(s["brands"][bm.OWN]) == len(bm.FIELDS)


def test_compact_keeps_the_unknown_row_even_when_it_is_small():
    """The data-quality gate reads the unknown-brand share from the saved row; it must not fall off the top-14 list."""
    L = [bm.offer(f"b{i}", "x", 10, None, "in", i + 1) for i in range(20) for _ in range(3)] + [bm.offer(bm.OTHER, "x", 9, None, "in", 99)]
    s = bm.scope(L)
    assert bm.OTHER in s["brands"] and s["brands"][bm.OTHER][bm.FIELDS.index("n")] == 1
    from app.intelligence import data_quality as dq
    assert 0 < dq._unknown({"n": s["n"], "brands": s["brands"]}) < 0.02


# ---------------------------------------------------------------- the console version gives the same numbers
NODE = shutil.which("node")
EXTRA_TITLES = ["مایع ظرفشویی اکتیو مدل Lemon حجم 750 گرم", "قرص ماشین ظرفشویی فینیش", "شامپو بدن کرمی اکتیو", "شامپو مو اکتیو", "شامپو بچه اکتیو", "شامپو فرش و موکت", "نرم کننده مو اکتیو", "مایع دستشویی اکتیو صدفی", "فوم دستشویی آبی", "دستمال کاغذی رولی", "مایع جرم گیر اکتیو", "مایع سفید کننده اکتیو", "اسپری چند منظوره سطوح", "شیشه پاک کن اکتیو", "نرم کننده مناسب موهای خشک و وز 300ml اکتیو", "نرم‌کننده مخصوص موهای معمولی ۴۰۰ گرمی اکتیو", "مایع تیره‌شوی ۱۵۰۰ گرمی اکتیو", "شیشه‌شوی ضدبخار ۵۰۰ میلی لیتری اکتیو"]


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_python_and_console_version_agree():
    js = r"""
global.window = globalThis; require(process.argv[1]);
const fs = require('fs'); const F = process.argv[2];
const rd = (n) => JSON.parse(fs.readFileSync(F + '/' + n, 'utf8'));
const sets = {
  okala: MK.parseOkala(rd('okala_nearby.json')),
  snappmarket: MK.parseSnapp(rd('snapp_category.json'), 0),
  digikala: MK.parseDigikalaSearch(rd('digikala_search_v1.json'), 0).offers,
  digikala_cat: MK.parseDigikalaCategory(rd('digikala_category_v2.json'), 0).offers,
};
const out = {};
for (const [k, o] of Object.entries(sets)) out[k] = { agg: MK.aggregateAll(o), act: MK.productsOf(o, MK.OWN), top: MK.topOf(o, 10), kinds: o.map(x => x.kind), brands: o.map(x => x.brand) };
out.titles = ["مایع لباسشویی اکتیو مدل 020 وزن 2500 میلی لیتر", "مایع لباسشویی جنرال اکتیو -2500 گرم بسته 2 عددی", "قرص ماشین لباسشویی", "پاد ماشین لباسشویی", "پودر ۵۰۰ گرمی", "مایع ظرفشویی اکتیو مدل Lemon حجم 750 گرم", "قرص ماشین ظرفشویی فینیش", "شامپو بدن کرمی اکتیو", "شامپو مو اکتیو", "شامپو بچه اکتیو", "شامپو فرش و موکت", "نرم کننده مو اکتیو", "مایع دستشویی اکتیو صدفی", "فوم دستشویی آبی", "دستمال کاغذی رولی", "مایع جرم گیر اکتیو", "مایع سفید کننده اکتیو", "اسپری چند منظوره سطوح", "شیشه پاک کن اکتیو", "نرم کننده مناسب موهای خشک و وز 300ml اکتیو", "نرم‌کننده مخصوص موهای معمولی ۴۰۰ گرمی اکتیو", "مایع تیره‌شوی ۱۵۰۰ گرمی اکتیو", "شیشه‌شوی ضدبخار ۵۰۰ میلی لیتری اکتیو"].map(t => [MK.parseSize(t), MK.kindOf(t)]);
console.log(JSON.stringify(out));
"""
    res = subprocess.run([NODE, "-e", js, str(ROOT / "scripts" / "market_lib.js"), str(FIX)], capture_output=True, text=True, check=True)
    got = json.loads(res.stdout)
    py = {"okala": offers("okala", OK_URL, OKALA), "snappmarket": offers("snappmarket", SM_URL, SNAPP),
          "digikala": offers("digikala", DK_SEARCH_URL, DK_SEARCH), "digikala_cat": offers("digikala", DK_CAT_URL, DK_CAT)}
    for k, o in py.items():
        a, b = json.loads(json.dumps(bm.aggregate_all(o))), got[k]["agg"]
        assert a == b, k
        assert [r for r in bm.products_of(o)] == sorted(got[k]["act"], key=lambda r: (-r["n"], r["title"])), k
        assert sorted(bm.top_of(o), key=lambda r: r[0]) == got[k]["top"], k
        assert [x["kind"] for x in o] == got[k]["kinds"] and [x["brand"] for x in o] == got[k]["brands"], k
    for t, (size, kind) in zip(["مایع لباسشویی اکتیو مدل 020 وزن 2500 میلی لیتر", "مایع لباسشویی جنرال اکتیو -2500 گرم بسته 2 عددی",
                                "قرص ماشین لباسشویی", "پاد ماشین لباسشویی", "پودر ۵۰۰ گرمی"] + EXTRA_TITLES, got["titles"]):
        s = bm.parse_size(t)
        assert (None if s is None else {"amt": s[0], "pack": s[1]}) == size and bm.kind_of(t) == kind


# ---------------------------------------------------------------- the manager report (stored day 2026-12-02)
from app.intelligence import brand_report as br  # noqa: E402

BASE = ROOT / "market_checks"
DAY = "2026-12-02"


def _report():
    if not (BASE / DAY / "brands-okala.json").exists():
        pytest.skip("no stored brand collection")
    return br.report(DAY, BASE)


def test_report_has_three_platforms_and_own_row_in_each_league():
    rep = _report()
    assert [p["platform"] for p in rep["platforms"]] == ["okala", "snappmarket", "digikala"]
    for p in rep["platforms"]:
        lg = rep["league"][p["platform"]]["liquid"]
        own = [r for r in lg["rows"] if r["own"]]
        assert len(own) == 1 and own[0]["brand"] == "اکتیو" and own[0]["price_index"] == 100
        assert 0 < sum(r["share"] for r in lg["rows"]) <= 100.5   # only the biggest brands are listed


def test_report_insights_are_plain_latin_digit_sentences_without_unknown_brand_as_rival():
    rep = _report()
    assert rep["insights"] and {i["tone"] for i in rep["insights"]} <= {"warn", "good", "info"}
    for i in rep["insights"]:
        assert not any(c in "۰۱۲۳۴۵۶۷۸۹" for c in i["text"])
        assert "سایر/نامشخص" not in i["text"]
    assert rep["insights"][0]["tone"] == "warn" or all(i["tone"] != "warn" for i in rep["insights"])


def test_report_changes_need_two_days_and_missing_day_is_an_error():
    rep = _report()
    if rep["previous"] is None:
        assert rep["changes"] == []
    with pytest.raises(FileNotFoundError):
        br.report("2000-01-01", BASE)


def test_overview_covers_every_active_category_on_every_platform_it_was_seen():
    rep = _report()
    ov = {o["kind"]: o for o in rep["overview"]}
    assert set(ov) <= set(br.KINDS) and {"liquid", "powder", "dish", "hand_wash", "toilet", "surface", "body_shampoo", "tissue"} <= set(ov)
    for o in ov.values():
        assert o["label"] and o["platforms"]
        for p, x in o["platforms"].items():
            assert p in ("okala", "snappmarket", "digikala")
            assert x["offers"] > 0 and x["brands_total"] >= 1 and x["leader"]
            if x["place"] is None:          # Active not seen in this category on this site
                assert x["own_offers"] == 0 and x["share"] is None
            else:
                assert 1 <= x["place"] <= x["brands_total"] and 0 < x["share"] <= 100 and x["own_offers"] > 0
            if x["rival_index"] is not None:
                assert x["rival"] and x["rival"] != "اکتیو" and x["rival"] != "سایر/نامشخص"


def test_overview_leader_matches_the_league_table():
    rep = _report()
    for o in rep["overview"]:
        for p, x in o["platforms"].items():
            rows = rep["league"][p][o["kind"]]["rows"]
            assert rows[0]["brand"] == x["leader"] or rows[0]["offers"] == max(r["offers"] for r in rows)


def test_every_platform_lists_its_sources_and_each_kind_has_a_league():
    rep = _report()
    for p in rep["platforms"]:
        assert p["sources"] and all(s["name"] and s["offers"] >= 0 for s in p["sources"])
    assert [k["key"] for k in rep["kinds"]][0] == "all"
    for k in rep["kinds"][1:]:
        assert k["label"]


# ---------------------------------------------------------------- Active's own site (active.ir) against the market
from app.connectors import active_site  # noqa: E402


def _catalog():
    cat = br.catalog(BASE)
    if not cat:
        pytest.skip("no saved copy of active.ir")
    return cat


def test_saved_active_catalogue_is_the_official_list_with_company_facts():
    cat = _catalog()
    assert len(cat["products"]) == 88 and len({p[0] for p in cat["products"]}) == 88
    assert all(p[1].strip() and "&#" not in p[1] for p in cat["products"])
    assert dict(cat["categories"])["مایع لباسشویی"] == 14 and sum(n for _c, n in cat["categories"]) >= 88
    assert cat["company"]["producer"] == "شرکت پدیده شیمی قرن" and "دستمال کاغذی" in cat["company"]["not_in_catalogue_categories"]
    assert cat["company"]["group"]["verified_on_active_site"] is False       # a claim from other sources, said so


def test_every_brand_is_a_plain_rival_even_those_of_the_same_parent_group():
    rep = _report()
    assert "group" not in rep
    seen = set()
    for lgs in rep["league"].values():
        for lg in lgs.values():
            for r in lg["rows"]:
                assert "group" not in r
                seen.add(r["brand"])
    assert {"سافتلن", "گلرنگ"} <= seen                          # compared like any other brand
    for o in rep["overview"]:
        for x in o["platforms"].values():
            assert "leader_group" not in x
    # a Golrang-group brand can be the main rival when it is the biggest one with a readable price
    rows = [dict(own=False, brand="گلرنگ", offers=50, price_index=110, price_doubt=False, place=2, share=20),
            dict(own=True, brand="اکتیو", offers=40, price_index=100, price_doubt=False, place=3, share=16)]
    lg = {"okala": {"liquid": {"offers": 100, "brands_total": 9, "rows": rows}}}
    assert br.overview(lg)[0]["platforms"]["okala"]["rival"] == "گلرنگ"


def test_active_tissue_seen_on_the_shops_is_counted_as_active_though_the_site_list_lacks_it():
    o = bm.offer(bm.OWN, "دستمال کاغذی رولی سه لایه اکتیو (8 عدد)", 100000, None, "?", 1)
    assert o["kind"] == "tissue" and o["brand"] == bm.OWN       # the site's list may be out of date; the shops decide
    assert not hasattr(bm, "NOT_ACTIVE_KINDS")
    rep = _report()
    assert any("دستمال" in x["title"] for p in rep["products"] for x in rep["products"][p])
    assert any(next((r for r in lgs["tissue"]["rows"] if r["own"]), None) for lgs in rep["league"].values())


def test_coverage_compares_official_products_with_what_each_site_shows():
    rep = _report()
    cov = rep["catalog"]
    assert cov and cov["products"] == 88
    rows = {r["kind"]: r for r in cov["rows"]}
    assert sum(r["official"] for r in cov["rows"]) == 88
    assert rows["liquid"]["official"] == 12 and rows["hair_shampoo"]["official"] == 12 and rows["body_shampoo"]["official"] == 9
    assert rows["hair_conditioner"]["official"] == 4 and rows["sanitiser"]["official"] == 3 and rows["soap"]["official"] == 1
    assert rows.get("other", {"official": 0})["official"] == 0   # every product on the site has a league now
    assert rows["tissue"]["not_official"] is True and rows["tissue"]["official"] == 0   # not in the site's list, but sold: only marked
    for r in cov["rows"]:
        for v in r["platforms"].values():
            assert v["seen"] >= 0 and v["offers"] >= v["seen"]


def test_active_site_collector_parses_the_store_api_and_carries_company_facts():
    page = [{"id": 2, "name": "شامپو &#038; نرم‌کننده اكتيو", "categories": [{"name": "بهداشت مو"}, {"name": "شامپو موی سر"}]},
            {"id": 1, "name": "مايع ظرفشويی اکتیو", "categories": [{"name": "مایع ظرفشویی"}]}]

    class Fake:
        urls: list = []

        def get(self, url):
            Fake.urls.append(url)
            return type("R", (), {"text": json.dumps(page)})()

    doc = active_site.collect(Fake(), {"company": {"producer": "x"}, "menu_categories": ["m"]})
    assert [p[0] for p in doc["products"]] == [1, 2]
    assert doc["products"][0][1] == "مایع ظرفشویی اکتیو" and doc["products"][1][1] == "شامپو & نرم‌کننده اکتیو"
    assert doc["products"][1][2] == "شامپو موی سر"              # the parent group «بهداشت ...» is dropped
    assert doc["company"] == {"producer": "x"} and doc["menu_categories"] == ["m"] and len(Fake.urls) == 1
    assert Fake.urls[0].startswith("https://www.active.ir/wp-json/wc/store/v1/products")
