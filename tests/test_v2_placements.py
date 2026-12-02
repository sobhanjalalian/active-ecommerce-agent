"""Observed placements (pure): share, slot changes, plan check."""

from datetime import datetime, timedelta, timezone

from app.intelligence import placements as pl

T0 = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)


def r(run, ptype, pos, adv, title="بنر", page="home", day=0, platform="digikala"):
    return {"run_id": run, "platform": platform, "placement_type": ptype, "page": page, "position": pos, "advertiser": adv,
            "title": title, "observed_at": T0 + timedelta(days=day), "origin": "IMPORTED"}


def look(run, rows, day=0):
    return {"run_id": run, "at": T0 + timedelta(days=day), "origin": "IMPORTED", "rows": rows}


def test_advertiser_comes_from_the_field_then_the_title_and_unknown_is_none():
    assert pl.advertiser(r("a", "slider_a", 1, "اکتیو")) == "اکتیو"
    assert pl.advertiser(r("a", "slider_a", 1, None, title="جشنواره اکتیو")) == "اکتیو"
    assert pl.advertiser(r("a", "slider_a", 1, None, title="بنر")) is None
    assert pl.advertiser(r("a", "slider_a", 1, "سافتلن")) == "سافتلن"


def test_share_counts_the_brands_slots_per_type():
    lk = look("a", [r("a", "slider_a", 1, "اکتیو"), r("a", "slider_a", 2, "سافتلن"), r("a", "carousel", 1, "اکتیو"),
                    r("a", "carousel", 2, None)])
    s = pl.share(lk)
    assert (s["slots"], s["own"], s["own_share"], s["unknown_advertiser"]) == (4, 2, 0.5, 1)
    assert s["by_type"]["slider_a"] == {"own": 1, "slots": 2} and s["by_type"]["carousel"] == {"own": 1, "slots": 2}


def test_share_of_an_empty_look_is_unknown_not_zero():
    assert pl.share(look("a", []))["own_share"] is None


def test_changes_lost_won_appeared_removed():
    prev = look("a", [r("a", "slider_a", 1, "اکتیو"), r("a", "slider_b", 1, "پرسیل"), r("a", "carousel", 1, "اکتیو")])
    cur = look("b", [r("b", "slider_a", 1, "سافتلن"), r("b", "slider_b", 1, "اکتیو"), r("b", "store_banner", 1, "اکتیو")], day=1)
    ev = {(e["type"], tuple(e["slot"])): e for e in pl.changes(prev, cur)}
    assert ("LOST_TO_RIVAL", ("slider_a", "home", 1)) in ev and ev[("LOST_TO_RIVAL", ("slider_a", "home", 1))]["rival"] == "سافتلن"
    assert ("WON_FROM_RIVAL", ("slider_b", "home", 1)) in ev
    assert ("APPEARED", ("store_banner", "home", 1)) in ev
    assert ("REMOVED", ("carousel", "home", 1)) in ev


def test_an_unreadable_banner_is_not_counted_as_lost_or_won():
    prev = look("a", [r("a", "slider_a", 1, "اکتیو")])
    cur = look("b", [r("b", "slider_a", 1, None, title="بنر")], day=1)
    assert pl.changes(prev, cur) == []


def test_a_rival_slot_that_appears_or_goes_is_not_the_brands_business():
    assert pl.changes(look("a", [r("a", "slider_a", 1, "سافتلن")]), look("b", [r("b", "slider_b", 1, "پرسیل")], day=1)) == []


def test_plan_check_observed_not_observed_and_no_look():
    planned = [{"platform": "digikala", "placement": "slider_a", "page": "home"},
               {"platform": "digikala", "placement": "carousel", "page": "home"},
               {"platform": "digikala", "placement": "store_banner"}]
    lk = look("a", [r("a", "slider_a", 1, "اکتیو"), r("a", "carousel", 1, "سافتلن"), r("a", "store_banner", 1, "اکتیو", page="shop-1")])
    st = [x["status"] for x in pl.plan_check(planned, lk)]
    assert st == ["OBSERVED", "NOT_OBSERVED", "OBSERVED"]               # no page given = any page
    assert [x["status"] for x in pl.plan_check(planned, None)] == ["NO_LOOK"] * 3
    other_page = look("a", [r("a", "slider_a", 1, "اکتیو", page="category-x")])
    assert pl.plan_check(planned[:1], other_page)[0]["status"] == "NOT_OBSERVED"


def test_overview_and_history_per_shop():
    rows = [r("a", "slider_a", 1, "اکتیو"), r("b", "slider_a", 1, "سافتلن", day=1), r("c", "slider_a", 1, "اکتیو", platform="okala")]
    o = pl.overview(rows)
    assert [x["platform"] for x in o] == ["digikala", "okala"]
    d = next(x for x in o if x["platform"] == "digikala")
    assert d["looks"] == 2 and d["own"] == 0 and [e["type"] for e in d["changes"]] == ["LOST_TO_RIVAL"]
    assert next(x for x in o if x["platform"] == "okala")["changes"] is None
    h = pl.history(pl.looks(rows)["digikala"])
    assert [x["own"] for x in h] == [1, 0]
