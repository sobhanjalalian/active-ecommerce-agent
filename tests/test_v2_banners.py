"""Banner collection: Digikala home widgets, Okala A/B/C banners, the brand behind each banner, summary and DB rows.

Fixtures in tests/fixtures/banners/ are trimmed from real anonymous answers of 2026-12-03 (see banner_sources.py)."""

import json
from pathlib import Path

import pytest
from sqlalchemy import select

from app.connectors import banner_sources as bs
from app.connectors import placements_collect as pc
from app.connectors.base import ParseError
from app.db import media_placements

FX = Path(__file__).parent / "fixtures" / "banners"
AT = "2026-12-03T10:00:00+03:30"


def fx(name):
    return (FX / name).read_text(encoding="utf-8")


class FakeHttp:
    """Answers by URL; remembers what was asked. Okala home answers rotate through `rotate` if given."""

    def __init__(self, routes, rotate=None):
        self.routes, self.rotate, self.asked, self.raw = routes, rotate or {}, [], []

    def get(self, url):
        self.asked.append(url)
        for part, answers in self.rotate.items():
            if part in url:
                n = sum(1 for u in self.asked if part in u)
                return answers[(n - 1) % len(answers)]
        for part, body in self.routes.items():
            if part in url:
                return body
        raise AssertionError(f"unexpected url {url}")


# ---------------------------------------------------------------- brand of a banner
@pytest.mark.parametrize("label,brand", [
    ("360-Azar-W1-Pril-HomeA", "پریل"),
    ("ad-service-Henkel-pril-azar-w2-type a-fri", "پریل"),         # company first, brand after it
    ("ad-service-uni-cif-sliderhome-azar-0903", "سیف"),
    ("campagin-360mazmaz", "مزمز"),                                # «360» glued to the name
    ("AdService-MazMaz-MazpofStore-Co-0904", "مزمز"),
    ("360-Azar-W2-Pakanplast-HomeB", "پاکان پلاست"),
    ("360-Azar-W1-Persil-HomeA", "پرسیل"),
    ("360-Azar-W2-Tage-HomeB", "تاژ"),
    ("weekend", None),
])
def test_brand_from_okala_label(label, brand):
    assert bs.brand_from_label(label) == brand


def test_unknown_label_word_is_kept_but_unsure():
    assert bs.label_brand("campagin-360parmesan") == ("parmesan", False)
    assert bs.label_brand("360-Azar-W1-Pril-HomeA") == ("پریل", True)


@pytest.mark.parametrize("title,brand", [
    ("پارتنرشیپ-وچه", "وچه"), ("پارتنرشیپ-چرم مشهد", "چرم مشهد"), ("پارتنرشیپ-اکتیو", "اکتیو"),
    ("پارتنرشیپ-hpv", "hpv"), ("طلا رو با تخفیفش بخر", None), ("بهداشت بدن", None)])
def test_brand_from_digikala_partner_title(title, brand):
    assert bs.partner_brand(title) == brand


# ---------------------------------------------------------------- Digikala
def test_digikala_home_lists_banner_widgets_and_which_load_later():
    ws = bs.dk_home_widgets(fx("digikala_home.json"))
    assert [(w["id"], w["type"], w["items"] is None) for w in ws] == [
        (6, "dkms_banner", False), (9, "dkms_banner", True), (185, "image_carousel", True), (26, "dkms_banner", True)]
    assert ws[0]["show_type"] == "slider"


def test_digikala_collect_reads_lazy_widgets_and_names_partners():
    http = FakeHttp({"/widget/9": fx("digikala_widget_9.json"), "/widget/185": fx("digikala_widget_185.json"),
                     "/widget/26": fx("digikala_widget_26.json"), "/discovery/api/v1/home": fx("digikala_home.json")})
    doc = pc.collect_digikala(http, AT)
    assert len(http.asked) == 4                                    # home + the three banner widgets loaded later
    by_zone = {}
    for b in doc["banners"]:
        by_zone.setdefault(b["zone"], []).append(b)
    assert [b["advertiser"] for b in by_zone["slider"]] == ["hpv", None, None, "کسری"]
    assert all(b["placement_type"] == "slider_a" and b["share_class"] == "A" for b in by_zone["slider"])
    assert [b["advertiser"] for b in by_zone["top"]] == [None, "وچه", "چرم مشهد"]
    assert by_zone["top"][0]["house"] is True                      # «بهداشت بدن»: Digikala's own promotion
    car = by_zone["popular_brands"]
    assert [b["advertiser"] for b in car] == ["باربیکن", "گلرنگ", "چرم مشهد", "کاسپین"]
    assert {b["placement_type"] for b in car} == {"carousel"}
    assert {"page": "home", "zone": "zone_middle_index_1", "banners": 0} in doc["slots"]     # nobody holds it today


def test_digikala_suggestions_keep_site_order_without_repeats():
    assert bs.dk_suggestions(fx("digikala_autocomplete.json")) == [
        "مایع لباسشویی", "مایع لباسشویی پرسیل", "مایع لباسشویی اکتیو", "مایع لباسشویی سافتلن",
        "مایع لباسشویی کامفورت", "مایع لباسشویی کودک", "مایع لباسشویی دورتو", "مایع لباسشویی نویتکس"]


@pytest.mark.parametrize("body", ["<html>blocked</html>", '{"status":404}', '{"data":{"widgets":[]}}'])
def test_digikala_unexpected_answer_is_an_error_not_a_guess(body):
    with pytest.raises(ParseError):
        bs.dk_home_widgets(body)


# ---------------------------------------------------------------- Okala
def test_okala_exposure_gives_type_a_b_c():
    bans = bs.ok_banners(fx("okala_widgets_home.json"), "home", AT, {})
    got = {b["name"]: (b["exposure"], b["share_class"], b["placement_type"]) for b in bans}
    assert got["360-Azar-W1-Pril-HomeA"] == (50, "B", "slider_b")     # the exposure decides, not the label's letter
    assert got["360-Azar-W2-Pakanplast-HomeB"] == (25, "C", "slider_c")
    assert got["ad-service-uni-cif-sliderhome-azar-0903"] == (100, "A", "slider_a")
    shortcut = next(b for b in bans if b["widget"] == 3)              # Okala's own service shortcut
    assert shortcut["placement_type"] == "other" and shortcut["house"]
    assert {b["name"] for b in bans if b["house"]} == {"weekend", shortcut["name"]}


def test_okala_store_page_banners_are_store_banners():
    bans = bs.ok_banners(fx("okala_widgets_search.json"), "store", AT, {})
    assert {b["placement_type"] for b in bans} == {"store_banner"}
    assert [b["share_class"] for b in bans] == ["A", "C"]


def test_okala_advertiser_id_is_learned_and_reused():
    guids = {}
    bs.ok_banners(fx("okala_widgets_home.json"), "home", AT, guids)
    assert guids["821d7187-5aa0-49ec-8f9c-6c683a0f9133"] == "پریل"
    body = json.dumps([{"designType": 6, "displayPriority": 1, "items": [
        {"id": 9, "name": "360-Dey-W1-Special-HomeA", "exposure": 50, "link": "/offer/1", "fileAddress": "x",
         "widgetProfileItemMediaBrandGuids": ["821d7187-5aa0-49ec-8f9c-6c683a0f9133"]}]}])
    b = bs.ok_banners(body, "home", AT, guids)[0]
    assert (b["advertiser"], b["brand_source"]) == ("پریل", "advertiser id")   # «special» names nobody; the id does


def test_unsure_label_is_not_learned_for_the_id():
    guids = {}
    body = json.dumps([{"designType": 0, "items": [{"id": 1, "name": "campagin-360parmesan", "exposure": 100,
                                                    "widgetProfileItemMediaBrandGuids": ["g1"]}]}])
    b = bs.ok_banners(body, "home", AT, guids)[0]
    assert (b["advertiser"], b["brand_source"]) == ("parmesan", "label, unsure") and guids == {}


def test_okala_collect_reads_each_page_several_times_and_merges_rotation():
    home = json.loads(fx("okala_widgets_home.json"))
    alt = json.loads(fx("okala_widgets_home.json"))
    alt[3]["items"][1] = {**alt[3]["items"][1], "id": 1097, "name": "360-Azar-W1-Persil-HomeA", "exposure": 50,
                          "widgetProfileItemMediaBrandGuids": ["e5047cca-fc90-475d-8e96-08ff0d584287"]}
    http = FakeHttp({"/stores/nearby": fx("okala_stores.json"), "pageName=0": fx("okala_widgets_search.json"),
                     "pageName=4": fx("okala_widgets_search.json")},
                    rotate={"pageName=1": [json.dumps(home), json.dumps(alt)]})
    doc = pc.collect_okala(http, AT, samples=4, guids={})
    assert sum(1 for u in http.asked if "pageName=1" in u) == 4
    assert "StoreIds=8294&StoreIds=53846&StoreIds=9853" in http.asked[1]
    home_b = {b["name"]: b for b in doc["banners"] if b["page"] == "home"}
    assert home_b["360-Azar-W2-Pakanplast-HomeB"]["seen"] == 2 and home_b["360-Azar-W1-Persil-HomeA"]["seen"] == 2
    assert home_b["weekend"]["seen"] == 4 and home_b["weekend"]["loads"] == 4
    assert doc["pages"] == {"home": {"loads": 4}, "store": {"loads": 4}, "search": {"loads": 4}}


def test_snappmarket_without_token_is_reported_not_forced():
    from app.connectors.http import CollectionError

    class Refuses:
        raw = []

        def get(self, url):
            raise CollectionError("AUTH_REQUIRED", "HTTP 401: access requires authorisation")
    doc = pc.collect_snappmarket(Refuses(), AT)
    assert doc["status"] == "AUTH_REQUIRED" and doc["banners"] == []


# ---------------------------------------------------------------- summary and database
def _okala_doc():
    bans = bs.ok_banners(fx("okala_widgets_home.json"), "home", AT, {})
    bans.append({**bans[2], "key": "ok-x", "advertiser": "اکتیو", "share_class": "C", "exposure": 25,
                 "placement_type": "slider_c", "house": False, "title": "active-HomeC", "zone": "banner_pair-9"})
    return {"platform": "okala", "status": "ok", "observed_at": AT, "banners": bans}


def test_summary_weights_banners_by_exposure_and_leaves_house_promotions_out():
    sm = pc.summary(_okala_doc())
    rows = {r["brand"]: r for r in sm["brands"]}
    assert sm["house"] == 2
    assert rows["پریل"]["banners"] == 2 and (rows["پریل"]["A"], rows["پریل"]["B"]) == (1, 1) and rows["پریل"]["weight"] == 1.5
    assert rows["اکتیو"]["own"] and rows["اکتیو"]["weight"] == 0.25
    total = sm["total_weight"]
    assert total == pytest.approx(1 + 1 + 1.5 + 1 + 0.25 + 0.25)       # cif, mazmaz, pril, domestos, pakanplast(C), active(C)
    assert rows["پریل"]["share"] == round(100 * 1.5 / total, 1)


def test_db_rows_are_stored_once(v2_engine):
    doc = _okala_doc()
    doc["sponsored"] = [{"page": "search:مایع لباسشویی", "brand": "سافتلن"}, {"page": "category:x", "brand": None}]
    rows = pc.db_rows(doc, "market_checks/2026-12-03/placements-okala.json")
    assert len(rows) == len(doc["banners"]) + 1                          # the empty sponsored row is not a placement
    assert len({(r["placement_type"], r["page"], r["position"]) for r in rows}) == len(rows)
    first = pc.store_db(doc, "e", engine=v2_engine)
    again = pc.store_db(doc, "e", engine=v2_engine)
    assert first["valid"] == len(rows) and first["rejected"] == 0
    assert again["valid"] == 0 and again["duplicates"] == len(rows)
    with v2_engine.connect() as c:
        kw = c.execute(select(media_placements).where(media_placements.c.placement_type == "keyword")).mappings().one()
    assert (kw["advertiser"], kw["page"]) == ("سافتلن", "search:مایع لباسشویی/sponsored_brand")


def test_sponsored_rows_come_from_the_days_brand_file(tmp_path):
    d = tmp_path / "2026-12-03"
    d.mkdir()
    (d / "brands-digikala.json").write_text(json.dumps({"scopes": {
        "category": {"sponsored_by_category": {"clothes-detergents": "سافتلن"}},
        "kw:مایع لباسشویی": {"sponsored": "سافتلن"}, "kw:نرم کننده": {"sponsored": None}}}, ensure_ascii=False), encoding="utf-8")
    assert pc.sponsored_from_brands(d) == [{"page": "category:clothes-detergents", "brand": "سافتلن"},
                                           {"page": "search:مایع لباسشویی", "brand": "سافتلن"},
                                           {"page": "search:نرم کننده", "brand": None}]
