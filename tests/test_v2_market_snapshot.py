"""market_snapshot: summaries, the brand-name ambiguity rule, import of saved answers, compare. No internet."""

import json
from pathlib import Path

from app.connectors import market_snapshot as ms

COMP = ["پرسیل", "امو"]


def _rec(i, title, sale, lst=None, pid=None):
    return {"platform_product_id": pid or f"s-{i}", "result_rank": i, "title": title, "sale_price": sale,
            "list_price": lst, "total_items": 100, "observed_at": "2026-12-01T15:00:00+00:00",
            "location": {"lat": 35.7, "lon": 51.4}}


CHECK = {"id": "q", "platform": "snappmarket", "params": {"q": "مایع لباسشویی", "pages": 1}}


def test_brand_name_inside_a_competitors_title_is_not_counted():
    recs = [_rec(1, "مایع پرسیل", 10), _rec(2, "مایع اکتیو", 8), _rec(3, "مایع اکتیو امو", 9), _rec(4, "مایع اکتیو", 8, pid="s-2")]
    s = ms.summarise(CHECK, recs, "اکتیو", COMP)
    assert s["offers"] == 3 and s["duplicates_dropped"] == 1
    assert s["brand"]["positions"] == [2] and s["brand"]["ambiguous"] == [{"rank": 3, "title": "مایع اکتیو امو"}]
    assert s["competitors_in_top30"] == {"پرسیل": 1, "امو": 1}


def test_okala_uses_the_sites_brand_field_when_present():
    base = {"store_name": "x", "observed_at": "t", "location": None}
    recs = [{**base, "platform_product_id": "a@1", "store_id": "1", "result_rank": 1, "title": "مایع اکتیو", "brand": None,
             "sale_price": 100.0, "list_price": 120.0},
            {**base, "platform_product_id": "b@1", "store_id": "1", "result_rank": 2, "title": "امو سری اکتیو", "brand": "امو",
             "sale_price": 90.0, "list_price": None},
            {**base, "platform_product_id": "a@2", "store_id": "2", "result_rank": 3, "title": "مایع اکتیو", "brand": None,
             "sale_price": 140.0, "list_price": None}]
    s = ms.summarise({"id": "o", "platform": "okala", "params": {}}, recs, "اکتیو", COMP)
    b = s["brand"]
    assert s["stores"] == 2 and b["offers"] == 2 and b["stores_carrying"] == 2 and b["discounted_offers"] == 1
    assert b["prices"]["مایع اکتیو"] == {"stores": 2, "min": 100.0, "median": 120.0, "max": 140.0}


def test_import_then_compare(tmp_path, monkeypatch, capsys):
    snap, dumps = tmp_path / "market_checks", tmp_path / "dumps"
    snap.mkdir(), dumps.mkdir()
    (snap / "checks.json").write_text(json.dumps({"brand": "اکتیو", "competitors": COMP, "checks": [
        CHECK, {"id": "sg", "platform": "snappmarket", "kind": "suggest", "params": {"suggest": "مایع"}}]}), encoding="utf-8")
    monkeypatch.setattr(ms, "SNAP_DIR", snap)
    monkeypatch.setattr(ms, "CHECKS_FILE", snap / "checks.json")

    def dump(day, recs, words):
        (dumps / f"snappmarket-{day}-100000.json").write_text(json.dumps(
            {"status": "AVAILABLE", "params": CHECK["params"], "raw": [], "records": recs}), encoding="utf-8")
        (dumps / f"snappmarket-{day}-100100-keywords.json").write_text(json.dumps(
            {"status": True, "suggested_keywords": words}), encoding="utf-8")
    dump("20261201", [_rec(1, "مایع پرسیل", 10), _rec(2, "مایع اکتیو", 8)], ["مایع پرسیل", "مایع اکتیو"])
    dump("20261215", [_rec(1, "مایع اکتیو", 7), _rec(2, "مایع پرسیل", 10)], ["مایع اکتیو", "مایع پرسیل", "مایع کودک"])
    assert ms.import_dumps("2026-12-01", dumps) == 0 and ms.import_dumps("2026-12-15", dumps) == 0
    assert (snap / "2026-12-01" / "raw" / "q.json.gz").exists()
    capsys.readouterr()
    ms.compare("2026-12-01", "2026-12-15")
    out = capsys.readouterr().out
    assert "first brand position: 2 -> 1" in out and "rank 2 -> 1, price 8 -> 7" in out
    assert "brand keyword rank: 2 -> 1" in out and "new keywords: ['مایع کودک']" in out


def test_the_committed_checks_file_is_valid():
    doc = ms.load_checks()
    assert doc["brand"] == "اکتیو" and len(doc["checks"]) >= 8
    assert all(c["platform"] in ("okala", "snappmarket") for c in doc["checks"])
