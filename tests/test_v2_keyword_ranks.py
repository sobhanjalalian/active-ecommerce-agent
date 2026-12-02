"""Keyword rank logic (pure): snapshots, the brand's best rank, and what changed between two looks."""

from datetime import datetime, timedelta, timezone

from app.intelligence import keyword_ranks as kr

T0 = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)


def row(run, rank, pid, title, brand=None, day=0, sponsored=False, platform="okala", keyword="مایع لباسشویی"):
    return {"run_id": run, "platform": platform, "keyword": keyword, "platform_product_id": pid, "title": title,
            "brand": brand, "rank": rank, "is_sponsored": sponsored, "observed_at": T0 + timedelta(days=day),
            "origin": "LIVE"}


def snap(run, items, day=0, **kw):
    return {"run_id": run, "at": T0 + timedelta(days=day), "origin": "LIVE",
            "rows": [row(run, i + 1, pid, title, brand, day, **kw) for i, (pid, title, brand) in enumerate(items)]}


A = ("a1", "مایع لباسشویی اکتیو 1.5 لیتری", None)
B = ("b1", "مایع لباسشویی سافتلن 1 لیتری", "سافتلن")
C = ("c1", "مایع لباسشویی پرسیل 2 لیتری", "پرسیل")
D = ("d1", "مایع لباسشویی لطیفه 1 لیتری", "لطیفه")


def test_own_summary_finds_the_brand_by_title_or_brand_field():
    s = kr.own_summary(snap("r1", [B, C, A]))
    assert (s["own_best"], s["own_count"], s["leader_brand"], s["own_top3"]) == (3, 1, "سافتلن", 1)
    s = kr.own_summary(snap("r1", [B, ("a2", "مایع", "اکتیو")]))
    assert s["own_best"] == 2
    assert kr.own_summary(snap("r1", [B, C]))["own_best"] is None


def test_sponsored_position_is_kept_apart_from_the_organic_one():
    s = kr.own_summary({"rows": [row("r", 1, "a1", "مایع لباسشویی اکتیو 1 لیتری", sponsored=True),
                                 row("r", 2, "b1", "مایع سافتلن", "سافتلن"),
                                 row("r", 3, "a2", "مایع لباسشویی اکتیو 2 لیتری")]})
    assert s["own_best"] == 1 and s["own_best_organic"] == 3 and s["own_sponsored"] is True


def test_a_drop_of_three_or_more_is_reported_two_is_not():
    prev = snap("r1", [A, B, C, D, ("e1", "x", "پرسیل"), ("f1", "y", "لطیفه")])
    cur = snap("r2", [B, C, D, A, ("e1", "x", "پرسیل"), ("f1", "y", "لطیفه")], day=1)           # A: 1 -> 4
    ev = kr.changes(prev, cur)
    assert [(e["type"], e["old"], e["new"]) for e in ev if e["product"] == "a1"] == [(kr.DROPPED, 1, 4)]
    cur2 = snap("r2", [B, C, A, D, ("e1", "x", "پرسیل"), ("f1", "y", "لطیفه")], day=1)          # A: 1 -> 3 (two ranks)
    assert not [e for e in kr.changes(prev, cur2) if e["product"] == "a1"]
    assert [e["type"] for e in kr.changes(cur, prev) if e["product"] == "a1"] == [kr.IMPROVED]


def test_new_leader_is_reported_when_a_rival_takes_first_place():
    prev = snap("r1", [A, B, C])
    cur = snap("r2", [B, A, C], day=1)
    ev = [e for e in kr.changes(prev, cur) if e["type"] == kr.NEW_LEADER]
    assert len(ev) == 1 and (ev[0]["old"], ev[0]["new"]) == ("اکتیو", "سافتلن")
    assert not [e for e in kr.changes(cur, prev) if e["type"] == kr.NEW_LEADER]        # own brand taking the lead is not a warning


def test_entered_and_left_only_count_inside_the_window_both_looks_cover():
    deep = snap("r1", [B, C, D, ("e1", "x", "پرسیل"), ("f1", "y", "لطیفه"), A])             # A at 6
    short = snap("r2", [B, C, D], day=1)                                                       # only 3 results served
    assert not [e for e in kr.changes(deep, short) if e["type"] == kr.LEFT]                  # 6 > window of 3: unknown, not gone
    gone = snap("r2", [B, C, D, ("e1", "x", "پرسیل"), ("f1", "y", "لطیفه"), ("g1", "z", "پرسیل")], day=1)
    assert [e["type"] for e in kr.changes(deep, gone) if e["product"] == "a1"] == [kr.LEFT]
    assert [e["type"] for e in kr.changes(gone, deep) if e["product"] == "a1"] == [kr.ENTERED]


def test_snapshots_group_by_run_and_keep_the_best_rank_of_a_repeated_product():
    rows = [row("r1", 2, "a1", "اکتیو"), row("r1", 5, "a1", "اکتیو"), row("r1", 1, "b1", "سافتلن", "سافتلن"),
            row("r2", 1, "a1", "اکتیو", day=1)]
    s = kr.snapshots(rows)[("okala", "مایع لباسشویی")]
    assert [x["run_id"] for x in s] == ["r1", "r2"] and [r["rank"] for r in s[0]["rows"]] == [1, 2]


def test_snapshots_are_kept_apart_per_shop_and_keyword():
    rows = [row("r1", 1, "a1", "اکتیو", platform="okala"), row("r2", 1, "a1", "اکتیو", platform="digikala"),
            row("r3", 1, "a1", "اکتیو", keyword="پودر")]
    assert len(kr.snapshots(rows)) == 3


def test_overview_first_look_has_no_changes_and_second_has_a_list():
    r1 = [row("r1", 1, "a1", "اکتیو")]
    assert kr.overview(r1)[0]["changes"] is None
    both = r1 + [row("r2", 1, "b1", "سافتلن", "سافتلن", day=1), row("r2", 2, "a1", "اکتیو", day=1)]
    o = kr.overview(both)[0]
    assert o["snapshots"] == 2 and o["own_best"] == 2 and o["leader_brand"] == "سافتلن"
    assert [e["type"] for e in o["changes"]] == [kr.NEW_LEADER]


def test_history_lists_each_look_oldest_first():
    rows = [row("r2", 3, "a1", "اکتیو", day=1), row("r1", 1, "a1", "اکتیو")]
    h = kr.history(kr.snapshots(rows)[("okala", "مایع لباسشویی")])
    assert [(x["run_id"], x["own_best"]) for x in h] == [("r1", 1), ("r2", 3)]
