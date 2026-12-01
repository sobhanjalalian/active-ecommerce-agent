"""Media planning (banners + search keywords): formulas, knapsack optimality, slot rule, honesty rules,
the media agent and the /api/v2/media routes."""

import itertools

import pytest
from fastapi.testclient import TestClient

from api import auth
from api.main import app
from app import api_v2
from app.media import model as m

M = 0.30


def item(iid, **kw):
    base = dict(item_id=iid, platform="digikala", placement="carousel", title=iid, page="home", price=10_000_000,
                period_days=7, daily_page_views=100_000, ctr=0.01, cvr=0.05, average_order_value=300_000)
    return m.parse_item({**base, **kw})


def test_formulas_for_a_banner_and_a_keyword():
    e = m.evaluate(item("B", placement="slider_c"), gross_margin=M)
    assert e["impressions"] == 100_000 * 0.25 * 7 and e["loads_to_first_view"] == 4
    assert e["clicks"] == pytest.approx(1750) and e["orders"] == pytest.approx(87.5)
    assert e["revenue"] == 26_250_000 and e["contribution"] == round(26_250_000 * M - 10_000_000)
    assert e["roas"] == pytest.approx(2.625)
    k = m.evaluate(item("K", placement="keyword", monthly_searches=30_000, relevance=0.5, incrementality=0.4,
                        daily_page_views=None), gross_margin=M)
    assert k["impressions"] == 3_500 and k["orders"] == pytest.approx(3_500 * 0.01 * 0.05 * 0.4)


def test_break_even_ctr_gives_zero_contribution():
    it = item("X")
    be = m.evaluate(it, gross_margin=M)["break_even_ctr"]
    it.ctr = be
    assert abs(m.evaluate(it, gross_margin=M)["contribution"]) <= it.price * 1e-4


def test_scenarios_scale_rates():
    it = item("X")
    c, b, o = (m.evaluate(it, gross_margin=M, scenario=s)["orders"] for s in ("conservative", "balanced", "optimistic"))
    assert c < b < o and c == pytest.approx(b * 0.56) and o == pytest.approx(b * 1.32)


@pytest.mark.parametrize("bad,msg", [({"placement": "popup"}, "placement"), ({"platform": "amazon"}, "platform"),
                                     ({"ctr": 1.5}, "ctr"), ({"price": 0}, "price"),
                                     ({"daily_page_views": None}, "daily_page_views")])
def test_rate_card_validation(bad, msg):
    with pytest.raises(m.RateCardError, match=msg):
        item("X", **bad)


def test_sample_rate_card_is_simulated_and_valid():
    doc = m.load_sample()
    assert doc["origin"] == "SIMULATED" and len(doc["items"]) >= 15
    assert {i.placement for i in doc["items"]} == set(m.PLACEMENT_TYPES)
    assert {i.platform for i in doc["items"]} == set(m.PLATFORMS)


def _brute_force(items, budget):
    ev = {i.item_id: m.evaluate(i, gross_margin=M) for i in items}
    cand = [i for i in items if i.available and ev[i.item_id]["contribution"] > 0]
    best = 0
    for r in range(len(cand) + 1):
        for combo in itertools.combinations(cand, r):
            slots = [m._slot(i) for i in combo]
            if len(set(slots)) < len(slots) or sum(m._units(i.price) for i in combo) * m.GRID > budget:
                continue
            best = max(best, sum(ev[i.item_id]["contribution"] for i in combo))
    return best


@pytest.mark.parametrize("budget", [20e6, 45e6, 80e6, 150e6])
def test_plan_is_optimal_against_brute_force(budget):
    items = [i for i in m.load_sample()["items"] if i.platform != "digikala"]      # small enough to enumerate
    p = m.plan(items, budget, gross_margin=M)
    assert p["totals"]["contribution"] == pytest.approx(_brute_force(items, budget))
    assert p["totals"]["spend"] <= budget


def test_one_slider_per_page_and_honest_exclusions():
    p = m.plan(m.load_sample()["items"], 5e9, gross_margin=M)       # budget is no constraint
    slots = [(x["platform"], x["page"]) for x in p["selected"] if x["placement"].startswith("slider_")]
    assert len(slots) == len(set(slots))
    why = {x["item_id"]: x["reason"] for x in p["not_selected"]}
    assert "already bought" in why["DK-KW-SOFTENER"]
    assert "not positive" in why["DK-STORE"]
    assert all(x["contribution"] > 0 for x in p["selected"])


def test_must_include_exclude_platforms_and_infeasible():
    items = m.load_sample()["items"]
    p = m.plan(items, 100e6, gross_margin=M, must_include=["DK-STORE"], exclude=["SM-CAR-CLEAN"], platforms=["digikala", "snappmarket"])
    ids = {x["item_id"] for x in p["selected"]}
    assert "DK-STORE" in ids and "SM-CAR-CLEAN" not in ids and not any(i.startswith("OK-") for i in ids)
    bad = m.plan(items, 10e6, gross_margin=M, must_include=["DK-SLA-HOME"])
    assert bad["status"] == "INFEASIBLE" and not bad["selected"]
    with pytest.raises(ValueError, match="unknown"):
        m.plan(items, 1e8, gross_margin=M, exclude=["NOPE"])


def test_keywords_ranked_with_verdicts():
    kws = m.rank_keywords(m.load_sample()["items"], gross_margin=M)
    assert all(k["placement"] == "keyword" for k in kws)
    assert kws[-1]["verdict"] == "unavailable"
    avail = [k for k in kws if k["available"]]
    assert [k["contribution"] for k in avail] == sorted((k["contribution"] for k in avail), reverse=True)
    brand = next(k for k in kws if k["item_id"] == "DK-KW-BRAND")
    assert brand["incrementality"] == 0.3


# ---------------------------------------------------------------- HTTP + agent
@pytest.fixture()
def client(v2_engine, tmp_path, monkeypatch):
    monkeypatch.setattr(auth, "REVOKED", tmp_path / "revoked.json")
    auth._fail.clear()
    app.dependency_overrides[api_v2.engine] = lambda: v2_engine
    c = TestClient(app)
    assert c.post("/api/v2/media/plan", json={"budget": 1e8}).status_code == 401
    assert c.post("/api/auth/login", json={"email": auth.admin_email(),
                                           "password": auth.DEFAULT_PASSWORD}).status_code == 200
    yield c
    app.dependency_overrides.clear()


def test_media_routes_and_pending_recommendation(client):
    rc = client.get("/api/v2/media/rate-card").json()
    assert rc["origin"] == "SIMULATED" and rc["placement_types"]["slider_b"]["show_probability"] == 0.5
    ev = client.post("/api/v2/media/evaluate", json={}).json()
    assert len(ev["items"]) == len(rc["items"])
    kw = client.post("/api/v2/media/keywords", json={"scenario": "optimistic"}).json()
    assert kw["items"] and kw["scenario"] == "optimistic"

    r = client.post("/api/v2/media/plan", json={"budget": 250_000_000}).json()
    assert set(r["scenarios"]) == {"conservative", "balanced", "optimistic"} and r["origin"] == "SIMULATED"
    assert r["scenarios"]["balanced"]["totals"]["spend"] <= 250_000_000
    recs = client.get("/api/v2/recommendations", params={"agent": "media"}).json()["items"]
    assert len(recs) == 1 and recs[0]["approval_status"] == "PENDING" and "تعرفه نمونه است" in recs[0]["finding"]
    assert "سامانه چیزی رزرو نمی‌کند" in recs[0]["suggested_action"]
    ok = client.post(f"/api/v2/recommendations/{recs[0]['recommendation_id']}/approve", json={"note": "test"})
    assert ok.status_code == 200
    assert any(a["action"] == "media.plan" for a in client.get("/api/v2/audit").json())


def test_custom_rate_card_is_marked_imported_and_validated(client):
    mine = [{"item_id": "MY-1", "platform": "okala", "placement": "carousel", "price": 5_000_000,
             "daily_page_views": 50_000, "ctr": 0.01, "cvr": 0.05, "average_order_value": 300_000}]
    r = client.post("/api/v2/media/plan", json={"budget": 10_000_000, "items": mine}).json()
    assert r["origin"] == "IMPORTED" and [x["item_id"] for x in r["scenarios"]["balanced"]["selected"]] == ["MY-1"]
    bad = client.post("/api/v2/media/plan", json={"budget": 1e7, "items": [{**mine[0], "daily_page_views": None}]})
    assert bad.status_code == 422
    assert client.post("/api/v2/media/plan", json={"budget": 1e7, "exclude": ["NOPE"]}).status_code == 422
