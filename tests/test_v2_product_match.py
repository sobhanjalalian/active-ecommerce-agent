"""Product matching across shops: statuses, barcode rules, order independence, and real titles of 2 Dec 2026."""

import json
from pathlib import Path

import pytest

from app.intelligence import product_match as pm

ROOT = Path(__file__).resolve().parents[1]
SNAP = ROOT / "market_checks" / "2026-12-02"


def st(a, b, ga=None, gb=None):
    return pm.compare(a, b, ga, gb)["status"]


def test_same_title_with_latin_and_persian_letters_is_matched():
    r = pm.compare("شامپو بدن کرمی اکتیو مدل Peach And Almond وزن 400 گرم", "شامپو بدن Peach & Almond اکتیو 400 گرمی")
    assert r["status"] == pm.MATCHED and r["basis"] == "title"


def test_colour_in_two_alphabets_is_the_same_word():
    assert st("شیشه پاک کن اکتیو مدل Blue حجم 500 میلی لیتر", "شیشه پاک کن آبی اکتیو 500 میلی لیتری") == pm.MATCHED


def test_different_colour_is_a_mismatch_not_a_candidate():
    r = pm.compare("مایع دستشویی صدفی آبی اکتیو 3.75 کیلوگرمی", "مایع دستشویی صدفی بنفش اکتیو 3.75 کیلوگرمی")
    assert r["status"] == pm.MISMATCH and "رنگ" in r["reasons"][0]


def test_pack_of_two_is_not_the_single_pack():
    r = pm.compare("پاک کننده چند منظوره اکتیو کد01 حجم 700 میلی لیتر",
                   "پاک کننده چند منظوره اکتیو کد01 حجم 700 میلی لیتر مجموعه 2 ععدی")
    assert r["status"] == pm.MISMATCH


def test_different_size_of_same_line_is_a_mismatch():
    assert st("مایع ظرفشویی اکتیو مدل Lemon حجم 750 میلی لیتر", "مایع ظرفشویی اکتیو مدل Lemon حجم 3500 میلی لیتر") == pm.MISMATCH


def test_grams_against_millilitres_waits_for_a_person():
    r = pm.compare("شامپو بدن اکتیو مدل Red حجم 400 میلی لیتر", "شامپو بدن اکتیو مدل Red 400 گرمی")
    assert r["status"] == pm.CANDIDATE and "میلی‌لیتر" in r["reasons"][0]


def test_missing_size_is_ambiguous():
    assert st("شامپو بدن اکتیو مدل Red", "شامپو بدن اکتیو مدل Red حجم 400 میلی لیتر") == pm.AMBIGUOUS


def test_other_kind_or_unrelated_words_are_unmatched():
    assert st("شامپو بدن اکتیو مدل Red 400 گرمی", "مایع ظرفشویی اکتیو مدل Red 400 گرمی") == pm.UNMATCHED
    assert st("شامپو بدن اکتیو مدل Red 400 گرمی", "شامپو بدن اکتیو مدل Mineral Ocean 400 گرمی") == pm.UNMATCHED


def test_equal_barcodes_are_matched_even_when_titles_differ():
    r = pm.compare("پودر اکتیو الف 500 گرمی", "لباسشویی دستی اکتیو ب 500 گرمی", "6260000000019", "6260000000019")
    assert r["status"] == pm.MATCHED and r["basis"] == "gtin"


def test_different_barcodes_are_a_mismatch_even_when_titles_agree():
    t = "شامپو بدن اکتیو مدل Red 400 گرمی"
    assert st(t, t, "6260000000019", "6260000000026") == pm.MISMATCH


def test_equal_barcode_but_different_size_is_left_to_a_person():
    r = pm.compare("شامپو بدن اکتیو مدل Red 400 گرمی", "شامپو بدن اکتیو مدل Red 800 گرمی", "6260000000019", "6260000000019")
    assert r["status"] == pm.CANDIDATE


def test_a_barcode_that_is_not_a_gtin_is_ignored():
    a = "6260000000019"
    assert pm.clean_gtin(a[:-1] + str((int(a[-1]) + 1) % 10)) is None          # wrong check digit = typo, not a barcode
    assert pm.clean_gtin("123") is None and pm.clean_gtin(None) is None and pm.clean_gtin("۶۲۶۰۰۰۰۰۰۰۰۱۹") == "6260000000019"
    t = "شامپو بدن اکتیو مدل Red 400 گرمی"
    assert st(t, t, "123", "456") == pm.MATCHED          # junk barcodes do not create a MISMATCH


def test_groups_hold_one_title_per_shop_and_do_not_depend_on_input_order():
    a = ["شامپو بدن اکتیو مدل Red 400 گرمی", "شامپو بدن اکتیو مدل Green 400 گرمی"]
    b = ["شامپو بدن قرمز اکتیو 400 گرمی", "شامپو بدن سبز اکتیو 400 گرمی"]
    c = ["شامپو بدن اکتیو مدل Green وزن 400 گرم"]
    def shape(g):
        return sorted(tuple(sorted(x["platforms"].items())) for x in g)
    one = pm.match_platforms({"A": a, "B": b, "C": c})
    two = pm.match_platforms({"C": c, "B": b[::-1], "A": a[::-1]})
    assert shape(one) == shape(two)
    for g in one:
        assert len(g["platforms"]) == len(set(g["platforms"]))
    red = next(g for g in one if "A" in g["platforms"] and "Red" in g["platforms"]["A"])
    assert red["platforms"]["B"].startswith("شامپو بدن قرمز") and "C" not in red["platforms"]
    green = next(g for g in one if "Green" in g["platforms"].get("A", ""))
    assert set(green["platforms"]) == {"A", "B", "C"}


def test_a_single_title_is_unmatched_and_says_what_it_nearly_matched():
    g = pm.match_platforms({"A": ["مایع ظرفشویی اکتیو مدل Lemon حجم 750 میلی لیتر"],
                            "B": ["مایع ظرفشویی لیمو اکتیو 3.5 کیلوگرمی"]})
    assert [x["status"] for x in g] == [pm.UNMATCHED, pm.UNMATCHED]
    assert any("MISMATCH" in n for x in g for n in x["notes"])


def test_summary_counts():
    g = pm.match_platforms({"A": ["شامپو بدن اکتیو مدل Red 400 گرمی", "مایع ظرفشویی اکتیو مدل Lemon 750 گرمی"],
                            "B": ["شامپو بدن قرمز اکتیو 400 گرمی"]})
    s = pm.summary(g)
    assert s["shops"] == 2 and s["on_all"] == 1 and s["on_one"] == 1 and s["groups"] == 2


@pytest.mark.skipif(not (SNAP / "brands-okala.json").exists(), reason="saved market answers not present")
def test_real_active_titles_of_2_dec_2026():
    titles = {}
    for p in ("okala", "snappmarket", "digikala"):
        titles[p] = [r[0] for r in json.loads((SNAP / f"brands-{p}.json").read_text(encoding="utf-8"))["active_products"]]
    g = pm.match_platforms(titles, anchor="okala")
    s = pm.summary(g)
    assert s["shops"] == 3
    assert sum(len(x["platforms"]) for x in g) == sum(len(set(v)) for v in titles.values())     # every title is in exactly one group
    for x in g:
        assert len(x["platforms"]) == len(set(x["platforms"]))
    # reviewed by hand on 2 Dec 2026: these pairs are the same product and none of the four colours was crossed
    joined = {frozenset(x["platforms"].values()) for x in g if len(x["platforms"]) > 1}
    assert frozenset({"شامپو بدن کرمی اکتیو مدل Peach And Almond وزن 400 گرم", "شامپو بدن Peach & Almond اکتیو 400 گرمی"}) in joined
    for x in g:
        if len(x["platforms"]) > 1:
            cols = {tuple(sorted(pm.signature(t).words & pm._COLOURS)) for t in x["platforms"].values()}
            cols.discard(())
            assert len(cols) <= 1, x
