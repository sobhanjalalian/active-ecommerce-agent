"""Brand agent: every gap of Active against its rivals (shop, kind, Okala store) with cause and action, the scorecard,
the plan, and the recommendations in the approval queue with the manager's decisions fed back."""

import json
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import select

from app.agents import brand_agent as ba
from app.agents import recommendations as reco
from app.db import scrape_runs
from app.intelligence import brand_health as bh
from app.intelligence import brand_market as bm
from app.intelligence import brand_report as br
from app.intelligence import run_store
from tests.test_v2_brand_market import OK_URL, OKALA, offers

NOW = datetime(2026, 12, 4, 10, 0, tzinfo=timezone.utc)
ROOT = Path(__file__).resolve().parents[1]


def row(brand, offers, place, *, products=5, share=None, unit=500_000, idx=None, disc_share=20, disc_pct=10.0,
        in_stock=100.0, rank_med=10.0, stores=None, own=False):
    return {"brand": brand, "own": own, "offers": offers, "products": products, "stores": stores, "share": share,
            "disc_share": disc_share, "disc_pct": disc_pct, "unit": unit, "unit_n": 10, "price_index": idx,
            "price_doubt": False, "in_stock": in_stock, "rank_med": rank_med, "rank_best": 1, "top10": 3, "place": place}


def rep(**over):
    liquid = {"offers": 200, "brands_total": 12, "own_place": 2, "rows": [
        row("پرسیل", 90, 1, products=17, share=45.0, unit=400_000, idx=80, disc_share=60, disc_pct=15.0, rank_med=5.0),
        row("اکتیو", 40, 2, products=6, share=20.0, unit=500_000, disc_share=10, disc_pct=5.0, in_stock=80.0,
            rank_med=20.0, own=True),
        row("سافتلن", 30, 3, products=8, share=15.0, unit=550_000, idx=110)]}
    powder = {"offers": 100, "brands_total": 8, "own_place": 1, "rows": [
        row("اکتیو", 40, 1, products=6, share=40.0, own=True), row("تاژ", 30, 2, share=30.0, idx=120)]}
    dish = {"offers": 50, "brands_total": 5, "own_place": None, "rows": [row("پریل", 30, 1, share=60.0)]}
    r = {"date": "2026-12-04", "previous": "2026-12-03",
         "league": {"okala": {"all": {"offers": 350, "brands_total": 20, "own_place": 2, "rows": [
             row("پرسیل", 120, 1, share=34.0), row("اکتیو", 80, 2, share=23.0, own=True)]},
             "liquid": liquid, "powder": powder, "dish": dish}},
         "catalog": {"rows": [{"kind": "dish", "official": 4}, {"kind": "liquid", "official": 12}]},
         "changes": [{"platform": "okala", "kind": "liquid", "label": "", "share": [25.0, 20.0], "disc_share": [40, 10],
                      "unit": [480_000, 500_000], "rank_med": [15, 20], "place": [1, 2]}],
         "products": {"okala": [{"title": "مایع لباسشویی اکتیو آبی", "out_n": 3, "in_n": 0}]},
         "keywords": [{"keyword": "مایع لباسشویی", "platforms": {"okala": {"own_first": None, "looked_at": 30, "leader": "پرسیل"}}}],
         "quality": {"platforms": [{"platform": "okala", "level": "high", "checks": []}]},
         "stores": None, "stores_before": None}
    r.update(over)
    return r


def by_code(a):
    return {f["id"]: f for f in a["findings"]}


# ---------------------------------------------------------------- Okala stores
def test_store_view_finds_missing_core_products_and_dearer_prices():
    sv = bm.store_view(offers("okala", OK_URL, OKALA), {"56038": {"name": "هایپر نمونه", "position": 1}})
    assert sv["stores"] == 4 and sv["core_n"] == 5 and sv["core_need"] == 2
    rows = {r["store"]: r for r in sv["rows"]}
    assert rows["56038"]["name"] == "هایپر نمونه" and sv["rows"][0]["store"] == "56038"     # site order first
    assert rows["56038"]["missing_core_n"] == 2
    assert rows["56038"]["dearer"] == [["مایع لباسشویی اکتیو سبز 2.5 کیلوگرمی", 735600, 603168]]
    assert rows["4957"]["leader"] == "پرسیل" and rows["4957"]["own"] == 4
    assert bm.store_view(offers("okala", OK_URL, OKALA)[:0]) == {"stores": 0, "core": [], "rows": []}


def test_store_problems_become_one_finding_per_store():
    sv = {"stores": 3, "core": ["a", "b", "c"], "core_n": 3, "rows": [
        {"store": "1", "name": "فروشگاه یک", "offers": 30, "brands": 5, "own": 0, "own_products": 0, "own_out": 0,
         "out_titles": [], "missing_core": [], "missing_core_n": 0, "dearer": [], "dearer_n": 0, "leader": "پرسیل",
         "leader_n": 12, "kinds_without_own": ["liquid"]},
        {"store": "2", "name": "فروشگاه دو", "offers": 30, "brands": 5, "own": 6, "own_products": 4, "own_out": 2,
         "out_titles": ["x", "y"], "missing_core": ["a", "b", "c"], "missing_core_n": 3,
         "dearer": [["a", 115, 100]], "dearer_n": 1, "leader": "پرسیل", "leader_n": 14, "kinds_without_own": ["powder"]},
        {"store": "3", "name": None, "offers": 30, "brands": 5, "own": 8, "own_products": 5, "own_out": 0, "out_titles": [],
         "missing_core": [], "missing_core_n": 0, "dearer": [], "dearer_n": 0, "leader": "پرسیل", "leader_n": 9,
         "kinds_without_own": []}]}
    before = {"rows": [{"store": "1", "own": 7}]}
    a = bh.analyse(rep(stores=sv, stores_before=before))
    f = by_code(a)
    one = f["STORE:okala:1"]
    assert one["severity"] == "high" and "روز قبل 7 پیشنهاد اکتیو داشت" in one["detail"]
    two = f["STORE:okala:2"]
    assert two["severity"] == "medium"
    for part in ("3 محصول اصلی", "2 از 6 پیشنهاد اکتیو ناموجود", "گران‌تر از بقیه", "پرسیل با 14", "پودر لباسشویی"):
        assert part in two["detail"], part
    assert "STORE:okala:3" not in f
    st = {s["store"]: s for s in a["stores"]}
    assert st["3"]["status"] == "ok" and st["3"]["name"] == "فروشگاه 3" and st["2"]["status"] == "medium"
    assert any("در 1 از 3 فروشگاه اکتیو کامل" in g for g in a["strengths"])


# ---------------------------------------------------------------- shops and kinds
def test_every_factor_is_checked_with_cause_and_action():
    a = bh.analyse(rep())
    f = by_code(a)
    share = f["SHARE:okala:liquid"]
    assert share["severity"] == "medium" and "رتبه‌ی 2" in share["detail"] and "پرسیل با 45.0%" in share["detail"]
    assert "6 محصول در برابر 17" in share["cause"]
    assert f["ASSORTMENT:okala:liquid"]["severity"] == "medium"
    price = f["PRICE:okala:liquid"]
    assert price["severity"] == "high" and "20% گران‌تر" in price["detail"]               # main rival, index 80
    disc = f["DISCOUNT:okala:liquid"]
    assert disc["severity"] == "medium" and "60%" in disc["detail"] and "15.0%" in disc["detail"]
    assert f["STOCK:okala:liquid"]["severity"] == "medium"                               # 80% in stock
    assert f["SHELF:okala:liquid"]["severity"] == "medium" and "قفسه‌ی فروشگاه‌ها" in f["SHELF:okala:liquid"]["detail"]
    absent = f["ABSENT:okala:dish"]
    assert absent["severity"] == "medium" and "4 محصول رسمی" in absent["action"]
    tr = f["TREND:okala:liquid"]
    assert "از 25.0% به 20.0%" in tr["detail"] and "از 1 به 2" in tr["detail"] and "از 40% به 10%" in tr["detail"]
    assert f["PRODUCTS_OUT:okala"]["detail"].endswith("مایع لباسشویی اکتیو آبی.")
    assert f["SEARCH_ABSENT:okala"]["queue"] is False
    assert all(x["cause"] and x["action"] and x["impact"] for x in a["findings"])
    assert not any(x["kind"] == "all" and x["factor"] in ("price", "discount", "stock", "shelf") for x in a["findings"])
    assert any("powder" not in x["id"] or x["factor"] != "share" for x in a["findings"])
    assert any("تاژ 20% گران‌تر از اکتیو" in g for g in a["strengths"])
    assert any("پودر لباسشویی: اکتیو با 40.0% از پیشنهادها اول است" in g for g in a["strengths"])


def test_scorecard_and_plan():
    a = bh.analyse(rep())
    sc = {(r["kind"], r["factor"]): r for r in a["scorecard"]}
    assert sc[("liquid", "price")]["verdict"] == "behind" and sc[("liquid", "price")]["rival_brand"] == "پرسیل"
    assert sc[("powder", "share")]["verdict"] == "ahead"
    assert ("all", "price") not in sc and sc[("all", "share")]["verdict"] == "behind"
    assert a["ahead"] >= 1 and a["behind"] >= 4
    assert a["plan"][0]["score"] >= a["plan"][-1]["score"]
    assert {p["factor"] for p in a["plan"]} >= {"price", "stock", "presence"}
    assert all(p["steps"] and p["where"] for p in a["plan"])
    assert a["counts"]["high"] >= 1


def test_weak_data_is_said():
    a = bh.analyse(rep(quality={"platforms": [{"platform": "okala", "level": "low",
                                               "checks": [{"level": "bad", "text": "نصف دسته‌ها خالی بودند."}]}]}))
    assert by_code(a)["DATA:okala"]["severity"] == "medium"


# ---------------------------------------------------------------- the agent and the approval queue
def _pending(c):
    return {(r["entity_type"], r["entity_id"]): r for r in reco.list_recommendations(c, status="PENDING", agent="brand", limit=200)["items"]}


def test_agent_queues_big_gaps_one_by_one_and_small_ones_together(v2_engine):
    with v2_engine.begin() as c:
        brief = ba.run(c, rep(), {"run_id": "RUN-1"}, now=NOW)
        got = _pending(c)
    assert ("brand", "okala:liquid:PRICE") in got and ("brand", "okala:dish:ABSENT") in got
    p = got[("brand", "okala:liquid:PRICE")]
    assert p["severity"] == "high" and p["evidence"][0]["cause"] and p["suggested_action"].startswith("قیمت هر کیلو")
    assert not any(k[1].startswith("okala:all:SEARCH") for k in got)                     # search stays with the market agent
    small = [r for k, r in got.items() if k[0] == "brand_small"]
    assert len(small) == 1 and small[0]["suggested_action"].startswith("این کارها به مسئول فروش اکالا")
    assert brief["headline"].startswith(f"{sum(brief['counts'].values())} کمبود نسبت به رقبا")
    assert len(brief["created"]) == len(got) and brief["plan"] and brief["scorecard"] and brief["llm"] is None


def test_two_runs_do_not_repeat_and_changed_numbers_replace(v2_engine):
    with v2_engine.begin() as c:
        first = ba.run(c, rep(), None, now=NOW)
        again = ba.run(c, rep(), None, now=NOW + timedelta(hours=7))
        assert again["created"] == [] and again["unchanged"] == len(first["created"])
        cheaper = rep()
        cheaper["league"]["okala"]["liquid"]["rows"][0]["price_index"] = 70
        third = ba.run(c, cheaper, None, now=NOW + timedelta(hours=8))
        got = _pending(c)
    assert [x["entity_type"] for x in third["created"]] == ["brand"]
    assert "30% گران‌تر" in got[("brand", "okala:liquid:PRICE")]["finding"]


def test_decisions_are_respected_and_followed_up(v2_engine):
    with v2_engine.begin() as c:
        ba.run(c, rep(), None, now=NOW)
        got = _pending(c)
        reco.decide(c, got[("brand", "okala:liquid:PRICE")]["recommendation_id"], "manager@active", approve=False,
                    note="قیمت ثابت می‌ماند")
        reco.decide(c, got[("brand", "okala:liquid:STOCK")]["recommendation_id"], "manager@active", approve=True)
    fixed = rep()
    fixed["league"]["okala"]["liquid"]["rows"][1]["in_stock"] = 100.0
    with v2_engine.begin() as c:
        brief = ba.run(c, fixed, None, now=datetime.now(timezone.utc) + timedelta(days=1))
        got = _pending(c)
    why = {s["entity"]: s["why"] for s in brief["suppressed"]}
    assert why["brand:okala:liquid:PRICE"] == "rejected" and ("brand", "okala:liquid:PRICE") not in got
    fol = {f["entity"]: f for f in brief["followups"]}
    assert fol["brand:okala:liquid:STOCK"]["solved"] and fol["brand:okala:liquid:STOCK"]["today"] == "امروز این مشکل دیده نشد."


def test_real_day_end_to_end(v2_engine, tmp_path, monkeypatch):
    """The saved collection of 2 Dec 2026 through report -> analysis -> queue (no store block in that day's files)."""
    src = ROOT / "market_checks" / "2026-12-02"
    if not (src / "brands-okala.json").exists():
        pytest.skip("no saved collection")
    day = tmp_path / "2026-12-02"
    day.mkdir()
    for f in src.glob("brands-*.json"):
        shutil.copy(f, day / f.name)
    monkeypatch.setattr(br, "SNAP_DIR", tmp_path)
    r = br.report("2026-12-02", tmp_path)
    with v2_engine.begin() as c:
        brief = ba.run(c, r, None, now=NOW)
    assert brief["counts"]["high"] + brief["counts"]["medium"] >= 5 and brief["plan"]
    assert all("نامشخص" not in f["detail"] or f["factor"] == "data" for f in brief["findings"][:20])
    json.dumps(brief, ensure_ascii=False, default=str)


def test_daily_run_keeps_both_agents_on_the_run(v2_engine, tmp_path, monkeypatch):
    import app.db
    from app.connectors import daily_all
    from app.intelligence import daily_compare as dc
    from tests.test_v2_market_agent import FakeSites
    src = ROOT / "market_checks" / "2026-12-02"
    if not (src / "brands-okala.json").exists():
        pytest.skip("no saved collection")
    (tmp_path / "2026-12-02").mkdir()
    for f in src.glob("brands-*.json"):
        shutil.copy(f, tmp_path / "2026-12-02" / f.name)
    for mod in (daily_all, dc, br):
        monkeypatch.setattr(mod, "SNAP_DIR", tmp_path)
    monkeypatch.setattr(app.db, "get_engine", lambda: v2_engine)
    sites = FakeSites({("brands", "okala"): [300], ("brands", "digikala"): [400], ("banners", "okala"): [20],
                       ("active_site", "active"): [1]})
    code = daily_all.run("2026-12-02", daily_all.STEPS, db=True, parts=sites.parts(), sleep=lambda s: None)
    assert code == 0
    with v2_engine.connect() as c:
        run = run_store.latest(c)[0]
        assert c.execute(select(scrape_runs.c.run_id)).all()
    assert run_store.brief(run, "market") and run_store.brief(run, "brand")["created"]
    assert (tmp_path / "2026-12-02" / "brand_brief.json").exists()
    assert run_store.brief({"agent": {"agent": "market", "headline": "x"}}, "market")["headline"] == "x"   # older rows


def test_api_brand_agent(v2_engine, monkeypatch, tmp_path):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from api import auth
    from api.main import app
    from app import api_v2
    src = ROOT / "market_checks" / "2026-12-02"
    if not (src / "brands-okala.json").exists():
        pytest.skip("no saved collection")
    (tmp_path / "2026-12-02").mkdir()
    for f in src.glob("brands-*.json"):
        shutil.copy(f, tmp_path / "2026-12-02" / f.name)
    monkeypatch.setattr(br, "SNAP_DIR", tmp_path)
    monkeypatch.setattr(auth, "REVOKED", tmp_path / "revoked.json")
    auth._fail.clear()
    app.dependency_overrides[api_v2.engine] = lambda: v2_engine
    try:
        cl = TestClient(app)
        assert cl.get("/api/v2/market/brand-agent").status_code == 401
        cl.post("/api/auth/login", json={"email": auth.admin_email(), "password": auth.DEFAULT_PASSWORD})
        assert cl.get("/api/v2/market/brand-agent").json()["brief"] is None
        brief = cl.post("/api/v2/market/brand-agent/run").json()
        assert brief["created"] and brief["plan"]
        st = cl.get("/api/v2/market/brand-agent").json()
        assert st["brief"]["day"] == "2026-12-02" and len(st["pending"]) == len(brief["created"])
    finally:
        app.dependency_overrides.clear()
