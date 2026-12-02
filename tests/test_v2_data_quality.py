"""Data-quality gate: a bad day must be called bad, a good day must not be."""

import copy
from datetime import date
from pathlib import Path

import pytest

from app.intelligence import brand_report as br
from app.intelligence import data_quality as dq
from app.intelligence.brand_market import FIELDS, OTHER, OWN

BASE = Path(__file__).resolve().parents[1] / "market_checks"
DAY = "2026-12-02"
I = {f: i for i, f in enumerate(FIELDS)}


def _docs():
    docs = br.load_day(DAY, BASE)
    if not docs:
        pytest.skip("no stored day")
    return docs


def _levels(q):
    return {p["platform"]: p["level"] for p in q["platforms"]}


def _keys(p, level):
    return {c["key"] for c in p["checks"] if c["level"] == level}


def _set_unknown(block, share):
    """Make `share` of this block's offers an unreadable brand (the row may be missing from a short list)."""
    row = block["brands"].setdefault(OTHER, [0] * len(FIELDS))
    row[I["n"]] = int(block["n"] * share)


def _weak_snapp(docs, tmp_path=None):
    """The 2 Azar picture before the brand list: 35% unreadable in Snapp, 51% in its cleaning-spray kind."""
    docs = copy.deepcopy(docs)
    cat = docs["snappmarket"]["scopes"]["category"]
    _set_unknown(cat, 0.35)
    _set_unknown(cat["kinds"]["surface"], 0.51)
    if tmp_path is not None:
        d = tmp_path / DAY
        d.mkdir(parents=True)
        for p, doc in docs.items():
            (d / f"brands-{p}.json").write_text(__import__("json").dumps(doc, ensure_ascii=False), encoding="utf-8")
    return docs


def test_stored_day_levels_and_reasons():
    docs = _docs()
    q = dq.quality(DAY, docs, None, newest=True, config=dq.load_config(BASE), today=date(2026, 12, 2))
    assert _levels(q) == {"okala": "high", "snappmarket": "high", "digikala": "high"} and q["level"] == "high"   # after the brand list
    snapp = next(p for p in q["platforms"] if p["platform"] == "snappmarket")
    assert "brand" not in _keys(snapp, "warn") and "brand" not in _keys(snapp, "bad")
    assert q["rules"]["level"] == "high" and q["rules"]["kind_pct"] == 100.0
    assert all(c["text"] for p in q["platforms"] for c in p["checks"])


def test_a_weak_brand_reading_is_medium_and_the_weak_kind_is_named():
    docs = _weak_snapp(_docs())
    q = dq.quality(DAY, docs, None, newest=True, config=dq.load_config(BASE), today=date(2026, 12, 2))
    assert _levels(q)["snappmarket"] == "medium" and q["level"] == "medium"
    snapp = next(p for p in q["platforms"] if p["platform"] == "snappmarket")
    assert _keys(snapp, "warn") == {"brand"}
    assert snapp["kind_flags"]["surface"]["unknown"] >= 40                      # the weak spot is named, not hidden


def test_a_shop_that_answered_half_the_pages_is_low():
    docs = _docs()
    prev = {"okala": copy.deepcopy(docs["okala"])}
    cur = copy.deepcopy(docs["okala"])
    cat = cur["scopes"]["category"]
    cat["n"] = cat["n"] // 2
    p = dq.check_platform("okala", cur, prev["okala"], dq.load_config(BASE))
    assert p["level"] == "low" and "volume" in _keys(p, "bad")
    cat["n"] = int(prev["okala"]["scopes"]["category"]["n"] * 0.7)             # 30% fewer: weaker, not broken
    p = dq.check_platform("okala", cur, prev["okala"], dq.load_config(BASE))
    assert p["level"] == "medium" and "volume" in _keys(p, "warn")


def test_empty_sources_and_tiny_days_are_found():
    cur = copy.deepcopy(_docs()["okala"])
    cat = cur["scopes"]["category"]
    cat["sources"] = [[s[0], 0 if i == 0 else s[1], *s[2:]] for i, s in enumerate(cat["sources"])]
    p = dq.check_platform("okala", cur, None, dq.load_config(BASE))
    assert p["level"] == "medium" and "complete" in _keys(p, "warn")
    cat["sources"] = [[s[0], 0, *s[2:]] for s in cat["sources"]]
    assert dq.check_platform("okala", cur, None, dq.load_config(BASE))["level"] == "low"
    cat["n"] = 120
    assert "complete" in _keys(dq.check_platform("okala", cur, None, None), "bad")


def test_active_disappearing_is_called_out():
    docs = _docs()
    cur = copy.deepcopy(docs["okala"])
    cat = cur["scopes"]["category"]
    own = cat["brands"][OWN]
    own[I["n"]] = max(1, own[I["n"]] // 5)
    p = dq.check_platform("okala", cur, docs["okala"], None)
    assert "own" in _keys(p, "bad") and p["level"] == "low"
    del cat["brands"][OWN]
    assert "own" in _keys(dq.check_platform("okala", cur, None, None), "bad")


def test_unreadable_brands_and_prices_lower_the_level():
    cur = copy.deepcopy(_docs()["okala"])
    cat = cur["scopes"]["category"]
    _set_unknown(cat, 0.55)
    assert "brand" in _keys(dq.check_platform("okala", cur, None, None), "bad")
    cur = copy.deepcopy(_docs()["okala"])
    for b in cur["scopes"]["category"]["kinds"].values():
        for a in b["brands"].values():
            a[I["unit_n"]] = 0
    p = dq.check_platform("okala", cur, None, None)
    assert "unit" in _keys(p, "bad") and p["level"] == "low"


def test_old_data_and_failing_rules_lower_every_shop():
    docs = _docs()
    q = dq.quality(DAY, docs, None, newest=True, today=date(2026, 12, 6))
    assert all("fresh" in _keys(p, "warn") for p in q["platforms"]) and _levels(q)["okala"] == "medium"
    q = dq.quality(DAY, docs, None, newest=False, today=date(2026, 12, 20))       # a past day is not "old"
    assert all("fresh" not in {c["key"] for c in p["checks"]} for p in q["platforms"])
    bad_rules = {"level": "low", "kind_pct": 80.0, "size_pct": 100.0, "brand_pct": 100.0, "gaps": {"n": 3, "found": 0}, "text": "x"}
    q = dq.quality(DAY, docs, None, newest=False, rules=bad_rules)
    assert set(_levels(q).values()) == {"low"} and q["level"] == "low"


def test_rules_check_uses_the_golden_set(monkeypatch):
    from app.intelligence import golden
    monkeypatch.setattr(golden, "kind_of", lambda t: "other")
    r = dq.check_rules()
    assert r["level"] == "low" and r["kind_pct"] < 50


def test_the_report_carries_the_gate_and_warns_beside_sentences(tmp_path):
    _weak_snapp(_docs(), tmp_path)
    rep = br.report(DAY, tmp_path)
    q = rep["quality"]
    assert q["label"] == "متوسط" and {p["platform"] for p in q["platforms"]} == {"okala", "snappmarket", "digikala"}
    assert all("caution" in i for i in rep["insights"])
    snapp = [i for i in rep["insights"] if i["platform"] == "snappmarket"]
    assert snapp and all(i["caution"] and "متوسط" in i["caution"] for i in snapp)
    assert any(i["kind"] == "surface" and "51" in i["caution"] for i in snapp if i["kind"] == "surface")
    assert all(i["caution"] is None for i in rep["insights"] if i["platform"] in ("okala", "digikala"))
    # the numbers themselves are untouched by the gate
    again = br.report(DAY, tmp_path)
    assert again["league"] == rep["league"] and again["overview"] == rep["overview"]


def test_the_stored_day_has_no_caution_at_all():
    rep = br.report(DAY, BASE)
    assert rep["quality"]["label"] == "بالا"
    assert all(i["caution"] is None for i in rep["insights"])
