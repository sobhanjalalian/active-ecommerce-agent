"""Golden test set: hand-checked answers for the rules that read product titles.

The agent's numbers are only as good as three small readings of each offer: which KIND of product it is,
how BIG it is (to get a price per kilo or litre) and which BRAND it is. The answers in
tests/golden/golden_set.json were checked by hand (kinds of the active.ir titles come from the site's own
categories, not from our rules), so this module can say how often the rules are right and which titles they get wrong.

    python -m app.intelligence.golden          # accuracy and every mistake

The test suite fails when accuracy drops, so a change to a rule cannot silently make the reports worse.
"""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path

from app.intelligence.brand_market import brand_of, kind_of, parse_size

PATH = Path(__file__).resolve().parents[2] / "tests" / "golden" / "golden_set.json"


def load(path: Path | None = None) -> dict:
    return json.loads((path or PATH).read_text(encoding="utf-8"))


def _size(title: str):
    s = parse_size(title)
    return None if s is None else [round(s[0], 3), s[1]]


def _pct(a: int, b: int) -> float | None:
    return None if not b else round(100 * a / b, 1)


def score(doc: dict | None = None) -> dict:
    doc = doc or load()
    kinds = [e for e in doc["kinds"] if not e.get("amb")]
    wrong_kind, per_kind, per_src = [], defaultdict(lambda: [0, 0]), defaultdict(lambda: [0, 0])
    for e in kinds:
        got = kind_of(e["t"])
        ok = got == e["kind"]
        for bucket, key in ((per_kind, e["kind"]), (per_src, e["src"])):
            bucket[key][0] += 1
            bucket[key][1] += ok
        if not ok:
            wrong_kind.append({"title": e["t"], "want": e["kind"], "got": got})
    sized = [e for e in kinds if "size" in e]
    wrong_size = []
    for e in sized:
        got = _size(e["t"])
        if got != e["size"]:
            wrong_size.append({"title": e["t"], "want": e["size"], "got": got})
    wrong_brand = [{"title": t, "field": f, "want": b, "got": brand_of(f, t)} for f, t, b in doc["brands"] if brand_of(f, t) != b]
    gaps = [{"title": t, "brand": b, "got": brand_of(f, t)} for f, t, b in doc["brand_gaps"]]
    found = sum(1 for g in gaps if g["got"] == g["brand"])
    return {
        "kind": {"n": len(kinds), "right": len(kinds) - len(wrong_kind), "pct": _pct(len(kinds) - len(wrong_kind), len(kinds)),
                 "wrong": wrong_kind, "by_kind": {k: {"n": v[0], "right": v[1]} for k, v in sorted(per_kind.items())},
                 "by_source": {k: {"n": v[0], "right": v[1]} for k, v in sorted(per_src.items())}},
        "size": {"n": len(sized), "right": len(sized) - len(wrong_size), "pct": _pct(len(sized) - len(wrong_size), len(sized)),
                 "wrong": wrong_size},
        "brand": {"n": len(doc["brands"]), "right": len(doc["brands"]) - len(wrong_brand),
                  "pct": _pct(len(doc["brands"]) - len(wrong_brand), len(doc["brands"])), "wrong": wrong_brand},
        "brand_gaps": {"n": len(gaps), "found": found, "missing": [g for g in gaps if g["got"] != g["brand"]]},
        "not_scored": [{"title": e["t"], "why": e["amb"]} for e in doc["kinds"] if e.get("amb")],
    }


def main() -> None:
    r = score()
    print(f"دسته‌ی محصول: {r['kind']['right']} از {r['kind']['n']} درست ({r['kind']['pct']}%)")
    for src, v in r["kind"]["by_source"].items():
        print(f"   {src}: {v['right']} از {v['n']}")
    print(f"اندازه‌ی بسته: {r['size']['right']} از {r['size']['n']} درست ({r['size']['pct']}%)")
    print(f"برند از عنوان: {r['brand']['right']} از {r['brand']['n']} درست ({r['brand']['pct']}%)")
    print(f"برندهای خارج از فهرست: {r['brand_gaps']['found']} از {r['brand_gaps']['n']} شناخته شد")
    for key in ("kind", "size", "brand"):
        for w in r[key]["wrong"]:
            print(f"   اشتباه ({key}):", w)
    for g in r["brand_gaps"]["missing"]:
        print("   برند ناشناخته:", g["brand"], "←", g["title"])
    print(f"{len(r['not_scored'])} عنوان مبهم شمرده نشد")


if __name__ == "__main__":
    main()
