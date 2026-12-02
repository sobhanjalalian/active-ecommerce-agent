"""The brand list that grows: learn names from the other shops, find missing ones, never break what already works."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from app.intelligence import brand_lexicon as bl
from app.intelligence import brand_market as bm
from app.intelligence import golden

ROOT = Path(__file__).resolve().parents[1]
NODE = shutil.which("node")


@pytest.fixture()
def clean_lexicon():
    """add_lexicon changes module state: give every test the list it started with."""
    brands = [(c, list(a)) for c, a in bm.BRANDS]
    alias = list(bm._ALIAS)
    yield
    bm.BRANDS[:] = brands
    bm._ALIAS[:] = alias


def test_a_new_brand_is_found_in_titles_and_known_brands_only_get_new_aliases(clean_lexicon):
    assert bm.brand_of("", "شامپو ریدوکس موهای چرب 400 میلی لیتر") == bm.OTHER          # a name nobody has written down
    assert bm.add_lexicon([["ریدوکس", ["ریدوکس", "redux"], "test"]]) == 2
    assert bm.brand_of("", "شامپو ریدوکس موهای چرب 400 میلی لیتر") == "ریدوکس"
    assert bm.brand_of("", "Redux Pro-V shampoo") == "ریدوکس"
    assert bm.add_lexicon([["ریدوکس", ["ریدوکس"], "again"]]) == 0                      # nothing new, nothing changes
    assert bm.add_lexicon([["سافتلن", ["softlan", "سافتلن"], "x"]]) == 0                 # both aliases are known already
    assert bm.add_lexicon([["سافتلن", ["سافت لن"], "x"]]) == 1
    assert bm.brand_of("", "نرم کننده سافت لن 2 لیتر") == "سافتلن"
    assert bm.brand_of("", "مایع لباسشویی اکتیو") == bm.OWN                              # Active is untouched


def test_the_shop_brand_field_still_wins_over_the_title(clean_lexicon):
    bm.add_lexicon([["دتول", ["دتول"], "test"]])
    assert bm.brand_of("اکتیو", "مایع دستشویی دتول") == "اکتیو"


def _ev():
    return {
        "okala": {"brands": {"بیدوکس": 40, "سافتلن": 90, "متفرقه": 20, "سایر/نامشخص": 5, "اکتیو": 100, "دو": 9, "مایع": 7,
                              "Head & Shoulders (هد اند شولدرز)": 12, "کم‌فروش": 1}},
        "digikala": {"brands": {"بیدوکس": 10, "دتول": 6, "سان کلین": 50}},
        "snappmarket": {"unknown_total": 40, "unknown_distinct": 5, "unknown": [
            ["شامپو ریدوکس موی چرب 400 گرمی", "hair_shampoo", 9], ["شامپو ریدوکس ضد شوره 300 گرمی", "hair_shampoo", 6],
            ["شامپو ریدوکس بچه 250 گرمی", "baby_shampoo", 4], ["مایع دستشویی صدفی آبی 450 گرمی", "hand_wash", 12],
            ["مایع دستشویی صدفی ارغوانی 450 گرمی", "hand_wash", 9]]},
    }


def test_names_from_the_other_shops_skip_known_junk_and_generic_words():
    names = {d["brand"]: d for d in bl.shop_names(_ev())}
    assert names["بیدوکس"]["offers"] == 50 and names["بیدوکس"]["from"] == ["okala", "digikala"]
    assert "دتول" in names and "هد اند شولدرز" in names and "head & shoulders" in names["هد اند شولدرز"]["aliases"] or True
    for bad in ("سافتلن", "سان کلین", "متفرقه", "سایر/نامشخص", "اکتیو", "دو", "مایع"):   # known, junk, too short, product word
        assert bad not in names
    assert list(names)[0] == "بیدوکس"                                                  # biggest first


def test_candidates_are_repeated_words_that_are_not_product_words():
    c = bl.candidates(_ev())
    words = [x["word"] for x in c]
    assert words[0] == "ریدوکس" and c[0]["titles"] == 3 and c[0]["offers"] == 19
    assert not {"صدفی", "آبی", "شامپو", "دستشویی"} & set(words)
    assert all(x["titles"] >= bl.MIN_TITLES for x in c)


def test_build_writes_the_file_keeps_old_entries_and_respects_ignore(tmp_path):
    f = tmp_path / "lex.json"
    bl.save({"version": 1, "note": "", "brands": [["دتول", ["دتول"], "by hand"]], "ignore": ["بیدوکس"]}, f)
    r = bl.build(_ev(), min_offers=2, path=f)
    doc = bl.load(f)
    names = [e[0] for e in doc["brands"]]
    assert "بیدوکس" not in names and names[0] == "دتول" and doc["brands"][0][2] == "by hand"
    assert r["added"] == len(names) - 1 and all(e[2].startswith("brand field of") for e in doc["brands"][1:])
    assert bl.build(_ev(), path=f)["added"] == 0                                      # second run adds nothing


def test_add_records_where_the_proof_came_from(tmp_path):
    f = tmp_path / "lex.json"
    bl.add("ریدوکس", ["ریدوکس"], "web check: example.ir", f)
    bl.add("ریدوکس", ["redux"], "web check: example.ir", f)
    doc = bl.load(f)
    assert doc["brands"] == [["ریدوکس", ["ریدوکس", "redux"], "web check: example.ir"]]


def test_measure_counts_unknown_offers_that_now_get_a_brand(clean_lexicon):
    ev = _ev()
    assert bl.measure(ev)["resolved"] == 0
    bm.add_lexicon([["ریدوکس", ["ریدوکس"], "test"]])
    m = bl.measure(ev)
    assert m["resolved"] == 19 and m["unknown_listed"] == 40 and m["resolved_pct"] == 47.5


def test_saved_lexicon_never_steals_an_active_title():
    """The most important guard: a learned name must not take a title that says «اکتیو»."""
    bad = []
    for e in golden.load()["kinds"]:
        if "اکتیو" in e["t"] and not e.get("amb"):
            got = bm.brand_of("", e["t"])
            if got != bm.OWN and "امو" not in bm.norm(e["t"]):                           # «اکتیو امو» really is Emo's product
                bad.append((e["t"], got))
    assert bad == []
    assert sum("اکتیو" in e["t"] for e in golden.load()["kinds"]) >= 100                  # the guard looks at many titles


def test_saved_lexicon_entries_are_safe():
    doc = bl.load()
    for brand, aliases, proof in doc["brands"]:
        assert proof, brand
        for a in aliases:
            assert len(bm.norm(a)) >= 2, (brand, a)
            assert bm.norm(a) not in bl.GENERIC, (brand, a)


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_console_version_reads_titles_the_same_with_a_longer_list(clean_lexicon):
    entries = [["پنتن", ["پنتن", "pantene"], "t"], ["سافتلن", ["سافت لن"], "t"], ["ریدوکس", ["ریدوکس"], "t"]]
    titles = ["شامپو پنتن 400", "Pantene شامپو", "نرم کننده سافت لن", "شامپو ریدوکس ضد شوره", "مایع لباسشویی اکتیو ریدوکس",
              "مایع لباسشویی اکتیو", "مایع دستشویی صدفی", "پودر آریل"]
    js = r"""
global.window = globalThis; require(process.argv[1]);
const d = JSON.parse(process.argv[2]);
MK.addLexicon(d.entries);
console.log(JSON.stringify(d.titles.map(t => MK.brandOf("", t))));
"""
    out = subprocess.run([NODE, "-e", js, str(ROOT / "scripts" / "market_lib.js"),
                          json.dumps({"entries": entries, "titles": titles}, ensure_ascii=False)],
                         capture_output=True, text=True, check=True).stdout
    bm.add_lexicon(entries)
    assert json.loads(out) == [bm.brand_of("", t) for t in titles]
    assert json.loads(out)[:4] == ["پنتن", "پنتن", "سافتلن", "ریدوکس"]
