"""Search-rank files, the buy-or-not label of a keyword, and the day-over-day comparison (banners + keywords)."""

import json

import pytest
from sqlalchemy import select

from app.connectors import placements_collect as pc
from app.db import keyword_rankings
from app.intelligence import daily_compare as dc
from app.intelligence import search_watch as sw

D1, D2 = "2026-12-03", "2026-12-04"


def rec(pid, title, brand=None, price=100000):
    return {"platform_product_id": pid, "title": title, "brand": brand, "sale_price": price}


def kwdoc(platform, at, entries, sugg=None):
    return sw.keyword_doc(platform, at, entries, sugg or [])


# ---------------------------------------------------------------- one search word
def test_rank_rows_count_across_pages_and_keep_first_place():
    recs = [rec("a", "مایع لباسشویی پرسیل"), rec("b", "مایع لباسشویی اکتیو"), rec("a", "مایع لباسشویی پرسیل"),
            rec("c", "مایع لباسشویی سافتلن 2 لیتری")]
    rows = sw.rank_rows("snappmarket", recs)
    assert [(r[0], r[1], r[2]) for r in rows] == [(1, "a", "پرسیل"), (2, "b", "اکتیو"), (3, "c", "سافتلن")]


def test_digikala_brand_field_wins_over_title():
    rows = sw.rank_rows("digikala", [rec("d1", "مایع لباسشویی مدل Black", brand="1234 سافتلن")])
    assert rows[0][2] == "سافتلن"


@pytest.mark.parametrize("sponsored,own_rank,label", [
    (None, 7, "free_and_weak"), (None, 2, "free_and_strong"), ("سافتلن", 2, "rival_sponsor"),
    ("اکتیو", 9, "own_sponsor"), (None, None, "absent")])
def test_opportunity_labels(sponsored, own_rank, label):
    rows = [rec(str(i), "مایع لباسشویی پرسیل") for i in range(1, 12)]
    if own_rank:
        rows[own_rank - 1] = rec("own", "مایع لباسشویی اکتیو")
    lk = sw.look(sw.keyword_entry("digikala", rows, sponsored=sponsored))
    assert sw.opportunity(lk) == label


def test_keyword_rows_go_to_the_database_once(v2_engine):
    doc = kwdoc("snappmarket", "2026-12-03T10:00:00+03:30",
                {"مایع لباسشویی": sw.keyword_entry("snappmarket", [rec("snappmarket-1", "مایع لباسشویی اکتیو"),
                                                                   rec("snappmarket-2", "مایع لباسشویی پرسیل")])})
    assert sw.store_db(doc, engine=v2_engine)["valid"] == 2
    assert sw.store_db(doc, engine=v2_engine)["duplicates"] == 2
    with v2_engine.connect() as c:
        got = c.execute(select(keyword_rankings.c.rank, keyword_rankings.c.brand).order_by(keyword_rankings.c.rank)).all()
    assert [tuple(g) for g in got] == [(1, "اکتیو"), (2, "پرسیل")]


# ---------------------------------------------------------------- two days on disk
def _write(base, day, name, doc):
    (base / day).mkdir(parents=True, exist_ok=True)
    (base / day / name).write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")


def _banner(key, adv, cls="A", page="home", ptype=None, house=False, title=None):
    exp = {"A": 100, "B": 50, "C": 25}[cls]
    return {"key": key, "page": page, "zone": "banner_pair-1", "placement_type": ptype or f"slider_{cls.lower()}",
            "share_class": cls, "exposure": exp, "position": 1, "advertiser": adv, "brand_source": "label", "house": house,
            "title": title or f"{adv}-{cls}", "name": title or f"{adv}-{cls}", "target_url": "/offer/1", "image_url": None,
            "start": "2026-12-03T00:00:00", "end": "2026-12-04T23:59:59", "seen": 1, "loads": 4}


def _pdoc(platform, banners, sponsored=None):
    d = {"platform": platform, "status": "ok", "observed_at": "x", "pages": {"home": {"loads": 4}}, "banners": banners,
         "slots": [], "sponsored": sponsored or []}
    d["summary"] = pc.summary(d)
    return d


@pytest.fixture()
def two_days(tmp_path):
    base = tmp_path
    _write(base, D1, "placements-okala.json", _pdoc("okala", [_banner("ok-1", "اکتیو", "B"), _banner("ok-2", "پرسیل", "A"),
                                                              _banner("ok-3", None, "A", house=True, title="weekend")]))
    _write(base, D2, "placements-okala.json", _pdoc("okala", [_banner("ok-2", "پرسیل", "A"), _banner("ok-4", "سافتلن", "A"),
                                                              _banner("ok-5", "مزمز", "C"),
                                                              _banner("ok-3", None, "A", house=True, title="weekend")]))
    _write(base, D1, "placements-digikala.json", _pdoc("digikala", [], [{"page": "search:مایع لباسشویی", "brand": "سافتلن"}]))
    _write(base, D2, "placements-digikala.json", _pdoc("digikala", [_banner("dk-1", "اکتیو", "A")],
                                                       [{"page": "search:مایع لباسشویی", "brand": "پرسیل"}]))
    _write(base, D2, "placements-snappmarket.json", {"platform": "snappmarket", "status": "AUTH_REQUIRED",
                                                     "reason": "HTTP 401", "banners": [], "slots": []})
    lw = [rec(str(i), "مایع لباسشویی پرسیل") for i in range(1, 15)]
    day1 = list(lw)
    day1[1] = rec("own", "مایع لباسشویی اکتیو")                                       # Active 2nd yesterday
    day2 = list(lw)
    day2[8] = rec("own", "مایع لباسشویی اکتیو")                                       # 9th today
    _write(base, D1, "keywords-digikala.json", kwdoc("digikala", "a", {
        "مایع لباسشویی": sw.keyword_entry("digikala", day1, sponsored="سافتلن"),
        "نرم کننده": sw.keyword_entry("digikala", [rec("s1", "نرم کننده کامفورت")])},
        [{"q": "مایع لباسشویی", "words": ["مایع لباسشویی پرسیل", "مایع لباسشویی اکتیو"]}]))
    _write(base, D2, "keywords-digikala.json", kwdoc("digikala", "b", {
        "مایع لباسشویی": sw.keyword_entry("digikala", day2, sponsored=None),
        "نرم کننده": sw.keyword_entry("digikala", [rec("s1", "نرم کننده کامفورت")])},
        [{"q": "مایع لباسشویی", "words": ["مایع لباسشویی پرسیل", "مایع لباسشویی سافتلن"]}]))
    return base


def test_report_compares_with_the_day_before(two_days):
    rep = dc.report(D2, two_days)
    assert rep["previous"]["banners"] == D1 and rep["previous"]["keywords"] == D1
    ok = rep["banners"]["okala"]
    assert [b["advertiser"] for b in ok["new"]] == ["سافتلن", "مزمز"]
    assert [b["advertiser"] for b in ok["gone"]] == ["اکتیو"]                     # house banners are never «new» or «gone»
    own = ok["own"]
    assert own["banners"] == 0 and own["banners_before"] == 1
    assert rep["banners"]["snappmarket"]["status"] == "AUTH_REQUIRED"
    sp = rep["banners"]["digikala"]["sponsored"][0]
    assert (sp["before"], sp["brand"], sp["changed"]) == ("سافتلن", "پرسیل", True)
    kw = {r["keyword"]: r for r in rep["keywords"]["digikala"]["rows"]}
    lq = kw["مایع لباسشویی"]
    assert (lq["before"]["own_best"], lq["now"]["own_best"], lq["move"]) == (2, 9, -7)
    assert lq["opportunity"] == "free_and_weak"
    assert any(c["type"] == "DROPPED" for c in lq["changes"])
    assert kw["نرم کننده"]["opportunity"] == "absent"
    sug = rep["keywords"]["digikala"]["suggestions"][0]
    assert sug["new"] == ["مایع لباسشویی سافتلن"] and sug["gone"] == ["مایع لباسشویی اکتیو"] and sug["own_words"] == []
    k = rep["kpi"]
    assert (k["own_banners"], k["new_rival_banners"], k["opportunities"], k["own_absent"]) == (1, 2, 1, 1)


def test_sentences_say_what_changed_in_plain_persian(two_days):
    texts = [i["text"] for i in dc.report(D2, two_days)["insights"]]
    joined = "\n".join(texts)
    assert "اکالا: بنرهای اکتیو که دیروز بودند (1 بنر) امروز دیده نشدند." in texts
    assert "بنر تازه از رقیب‌های مستقیم: سافتلن (بنر نوع A در صفحه‌ی اصلی)" in joined
    assert "اولین محصول اکتیو از جایگاه 2 به 9 پایین رفت." in joined
    assert "ارزش دارد قیمت خریدش پرسیده شود" in joined
    assert "از «سافتلن» به «پرسیل» رسید" in joined
    assert "بنرهای اسنپ‌مارکت بدون ورود به حساب دیده نمی‌شوند" in joined
    tones = [i["tone"] for i in dc.report(D2, two_days)["insights"]]
    assert tones == sorted(tones, key=["warn", "good", "info"].index)             # what needs attention first


def test_first_day_has_no_changes_only_the_picture(two_days):
    rep = dc.report(D1, two_days)
    assert rep["previous"]["banners"] is None
    assert rep["banners"]["okala"]["new"] == [] and rep["banners"]["okala"]["compared"] is False
    assert all(r["before"] is None for r in rep["keywords"]["digikala"]["rows"])


def test_write_makes_json_and_markdown_with_latin_digits(two_days):
    dc.write(D2, two_days)
    md = (two_days / D2 / "compare.md").read_text(encoding="utf-8")
    assert md.startswith("# مقایسه‌ی روزانه‌ی بازار — 2026-12-04")
    assert "| برند | بنر | A | B | C |" in md and "| سافتلن | 1 | 1 | 0 | 0 |" in md
    assert not any(c in md for c in "۰۱۲۳۴۵۶۷۸۹")
    assert json.loads((two_days / D2 / "compare.json").read_text(encoding="utf-8"))["date"] == D2


def test_unknown_day_is_not_found(two_days):
    with pytest.raises(FileNotFoundError):
        dc.report("2026-01-01", two_days)


# ---------------------------------------------------------------- the daily collector writes the rank files
class FakeFetcher:
    """Stands in for daily_collect._Fetcher: canned records per request, canned text per URL."""

    class PS:
        public_base_url = ""

    def __init__(self, platform):
        self.platform, self.ps, self.raw = platform, self.PS(), []

    def records(self, **p):
        if "q" in p:
            own = {"platform_product_id": f"{self.platform}-own", "title": "مایع لباسشویی اکتیو", "brand": "اکتیو",
                   "sale_price": 90000, "total_items": 40, "sponsored_brand": "سافتلن", "result_rank": 2}
            other = {"platform_product_id": f"{self.platform}-p", "title": "مایع لباسشویی پرسیل", "brand": "پرسیل",
                     "sale_price": 95000, "total_items": 40, "sponsored_brand": "سافتلن", "result_rank": 1}
            return [other, own]
        return [{"platform_product_id": f"{self.platform}-c{i}", "title": "مایع لباسشویی پرسیل", "brand": "پرسیل",
                 "sale_price": 95000, "availability": "in_stock", "result_rank": i + 1} for i in range(3)]

    def get_text(self, url):
        if "autocomplete" in url:
            return json.dumps({"data": {"categories": [{"keyword": "مایع لباسشویی اکتیو"}], "auto_complete": []}}, ensure_ascii=False)
        return json.dumps({"suggested_keywords": ["مایع لباسشویی"]}, ensure_ascii=False)


def test_daily_collect_saves_keyword_ranks_and_suggestions(tmp_path, monkeypatch):
    from app.connectors import daily_collect as dcol
    monkeypatch.setattr(dcol, "SNAP_DIR", tmp_path)
    cfg = {"snappmarket": {"category": "c", "sub_categories": [["s", 1]], "search": [], "search_pages": 1,
                           "keyword_pages": 1, "suggest": []},
           "digikala": {"categories": [["clothes-detergents", 1]], "keyword_pages": 1, "suggest": ["مایع لباس"]}}
    for p, fn in (("digikala", dcol.collect_digikala), ("snappmarket", dcol.collect_snapp)):
        doc = fn(FakeFetcher(p), cfg, ["مایع لباسشویی"])
        doc["observed_at"] = "2026-12-04T10:00:00+03:30"
        dcol.save(D2, doc)
        kd = json.loads((tmp_path / D2 / f"keywords-{p}.json").read_text(encoding="utf-8"))
        rows = kd["keywords"]["مایع لباسشویی"]["rows"]
        assert [(r[0], r[2]) for r in rows] == [(1, "پرسیل"), (2, "اکتیو")]
        assert kd["observed_at"] == "2026-12-04T10:00:00+03:30"
        assert "keyword_doc" not in json.loads((tmp_path / D2 / f"brands-{p}.json").read_text(encoding="utf-8"))
    dk = json.loads((tmp_path / D2 / "keywords-digikala.json").read_text(encoding="utf-8"))
    assert dk["keywords"]["مایع لباسشویی"]["sponsored"] == "سافتلن"
    assert dk["suggestions"] == [{"q": "مایع لباس", "words": ["مایع لباسشویی اکتیو"]}]


def test_api_serves_the_day_with_its_run(two_days, monkeypatch, v2_engine, tmp_path):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from api import auth
    from api.main import app
    from app import api_v2
    monkeypatch.setattr(dc, "SNAP_DIR", two_days)
    monkeypatch.setattr(auth, "REVOKED", tmp_path / "revoked.json")
    auth._fail.clear()
    (two_days / D2 / "run.json").write_text(json.dumps({"date": D2, "steps": [{"step": "banners", "ok": True}]}), encoding="utf-8")
    app.dependency_overrides[api_v2.engine] = lambda: v2_engine
    try:
        c = TestClient(app)
        assert c.get("/api/v2/market/ads").status_code == 401
        assert c.post("/api/auth/login", json={"email": auth.admin_email(), "password": auth.DEFAULT_PASSWORD}).status_code == 200
        assert c.get("/api/v2/market/ads").json() == [D2, D1]
        rep = c.get(f"/api/v2/market/ads/{D2}").json()
        assert rep["run"]["steps"][0]["step"] == "banners" and rep["kpi"]["own_banners"] == 1
        assert c.get(f"/api/v2/market/ads/{D1}").json()["run"] is None
        assert c.get("/api/v2/market/ads/2026-01-01").status_code == 404
    finally:
        app.dependency_overrides.clear()


# ---------------------------------------------------------------- shops' public address
def test_daily_fetcher_uses_the_shops_public_address_when_env_is_empty(monkeypatch):
    """The daily run must not need *_PUBLIC_BASE_URL in .env: it falls back to the address each shop's pages call."""
    from app.config import load_settings
    from app.connectors import daily_collect as dcol
    from app.connectors.base import Capability
    for p in ("OKALA", "SNAPPMARKET", "DIGIKALA"):
        monkeypatch.delenv(f"{p}_PUBLIC_BASE_URL", raising=False)
        monkeypatch.delenv(f"{p}_PUBLIC_COLLECTION_ENABLED", raising=False)
    s = load_settings()
    for p, url in (("okala", "https://apigateway.okala.com"), ("snappmarket", "https://svc.snapp.market"),
                   ("digikala", "https://api.digikala.com")):
        f = dcol._Fetcher(p, s)
        assert f.ps.public_base_url == url
        assert f.connector.capability_status(Capability.SEARCH_RESULTS).status.value == "AVAILABLE"


def test_digikala_listing_longer_than_five_pages_is_asked_for_in_chunks():
    """daily.json asks for 8 pages of some Digikala categories; the collector serves at most 5 per request."""
    from app.connectors import daily_collect as dcol
    from app.connectors.digikala_public import MAX_PAGES

    class F:
        calls = []

        def records(self, **p):
            assert 1 <= p["pages"] <= MAX_PAGES
            self.calls.append((p["page"], p["pages"]))
            return [{"page": p["page"] + i} for i in range(p["pages"])]

    f = F()
    out = dcol.dk_pages(f, 8, category="clothes-detergents")
    assert f.calls == [(1, 5), (6, 3)]
    assert [r["page"] for r in out] == list(range(1, 9))
    F.calls = []
    assert len(dcol.dk_pages(F(), 2, q="اکتیو")) == 2 and F.calls == [(1, 2)]
