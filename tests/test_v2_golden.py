"""The golden set (tests/golden/golden_set.json): accuracy of the title rules, in Python and in the console version."""

import json
import shutil
import subprocess
from collections import Counter
from pathlib import Path

import pytest

from app.intelligence import brand_market as bm
from app.intelligence import golden

ROOT = Path(__file__).resolve().parents[1]
NODE = shutil.which("node")
DOC = golden.load()


def test_golden_set_is_big_and_covers_every_kind():
    kinds = Counter(e["kind"] for e in DOC["kinds"] if not e.get("amb"))
    assert len([e for e in DOC["kinds"] if not e.get("amb")]) >= 200
    assert set(kinds) <= {*bm.KINDS, "stain", "other"}
    for k in ("liquid", "powder", "softener", "pods", "dish", "hand_wash", "surface", "toilet",
              "body_shampoo", "hair_shampoo", "baby_shampoo", "tissue", "liquid_baby", "hair_conditioner", "sanitiser", "soap"):
        assert kinds.get(k, 0) >= 1, k
    assert {e["src"] for e in DOC["kinds"]} == {"active.ir", "okala", "snappmarket", "digikala"}
    assert all(e.get("amb") for e in DOC["kinds"] if e["kind"] is None)           # nothing is left unlabelled by accident


def test_every_rule_is_right_on_the_golden_set():
    r = golden.score(DOC)
    assert r["kind"]["wrong"] == [] and r["kind"]["pct"] == 100.0
    assert r["size"]["wrong"] == [] and r["size"]["n"] >= 100
    assert r["brand"]["wrong"] == []


def test_brands_missing_from_our_list_are_counted_not_hidden():
    r = golden.score(DOC)
    assert r["brand_gaps"]["n"] == 3 and r["brand_gaps"]["found"] == 0            # when the list learns one, raise this
    assert {g["brand"] for g in r["brand_gaps"]["missing"]} == {"هم", "سوسمی", "یکتا"}


def test_the_score_notices_a_wrong_rule(monkeypatch):
    monkeypatch.setattr(golden, "kind_of", lambda t: "other")
    r = golden.score(DOC)
    assert r["kind"]["pct"] < 50 and r["kind"]["wrong"]


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_console_version_gives_the_same_answers_on_the_golden_set():
    titles = [e["t"] for e in DOC["kinds"]]
    brands = [[f, t] for f, t, _ in DOC["brands"] + DOC["brand_gaps"]]
    js = r"""
global.window = globalThis; require(process.argv[1]);
const d = JSON.parse(require('fs').readFileSync(process.argv[2], 'utf8'));
MK.addLexicon(d.lexicon);                      // the saved brand list, as the browser run gets it
console.log(JSON.stringify({
  kinds: d.titles.map(t => MK.kindOf(t)), sizes: d.titles.map(t => MK.parseSize(t)),
  brands: d.brands.map(([f, t]) => MK.brandOf(f, t))}));
"""
    tmp = ROOT / "tests" / "golden" / "_titles.json"
    lexicon = [[b[0], b[1]] for b in json.loads((ROOT / "market_checks" / "brand_lexicon.json").read_text(encoding="utf-8"))["brands"]]
    tmp.write_text(json.dumps({"titles": titles, "brands": brands, "lexicon": lexicon}, ensure_ascii=False), encoding="utf-8")
    try:
        out = json.loads(subprocess.run([NODE, "-e", js, str(ROOT / "scripts" / "market_lib.js"), str(tmp)],
                                        capture_output=True, text=True, check=True).stdout)
    finally:
        tmp.unlink(missing_ok=True)
    assert out["kinds"] == [bm.kind_of(t) for t in titles]
    for t, s in zip(titles, out["sizes"]):
        p = bm.parse_size(t)
        assert (None if p is None else {"amt": p[0], "pack": p[1]}) == s, t
    assert out["brands"] == [bm.brand_of(f, t) for f, t in brands]
