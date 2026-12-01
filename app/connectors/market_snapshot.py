"""Dated market snapshots: run the same set of public checks again later and compare with an earlier day.

    python -m app.connectors.market_snapshot run                 # all checks in market_checks/checks.json
    python -m app.connectors.market_snapshot run --only snapp-q-laundry-baby
    python -m app.connectors.market_snapshot show 2026-12-01
    python -m app.connectors.market_snapshot compare 2026-12-01 2026-12-15
    python -m app.connectors.market_snapshot import-dumps --date 2026-12-01   # from market_check's saved answers

A snapshot is a folder market_checks/<date>/ with summary.json (numbers that are compared) and raw/
(the site's answers, gzipped, so a summary can be rebuilt). The checks are defined once, in
market_checks/checks.json, so every later run asks exactly the same questions at the same location.

This is a manual tool, like market_check: it uses the same polite client (robots.txt, 5 s between
requests, no login, no cookies) and is never called by the app or the graded demo. Positions in text
search past the first page are approximate (the site's order shifts between requests).
"""

from __future__ import annotations

import argparse
import gzip
import json
import statistics
import sys
from collections import Counter, defaultdict
from dataclasses import replace
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SNAP_DIR = ROOT / "market_checks"
CHECKS_FILE = SNAP_DIR / "checks.json"
DUMPS_DIR = ROOT / "data" / "runtime" / "market_check"
TOP_N = 15


# ---------------------------------------------------------------- checks
def load_checks(path: Path | None = None) -> dict:
    doc = json.loads((path or CHECKS_FILE).read_text(encoding="utf-8"))
    ids = [c["id"] for c in doc["checks"]]
    if len(ids) != len(set(ids)):
        raise ValueError("check ids must be unique")
    return doc


def _dedupe(records: list[dict]) -> tuple[list[dict], int]:
    seen, out = set(), []
    for r in records:
        k = r.get("platform_product_id")
        if k is not None and k in seen:
            continue
        seen.add(k)
        out.append(r)
    return out, len(records) - len(out)


# ---------------------------------------------------------------- summaries
def _brand_hit(r: dict, brand: str, competitors: list[str]) -> str | None:
    """'yes', 'ambiguous' (another brand's name is also in the title), or None."""
    title = r.get("title") or ""
    if r.get("brand"):                                    # Okala: the site's own brand field
        return "yes" if r["brand"] == brand else None
    if brand not in title:
        return None
    return "ambiguous" if any(c in title for c in competitors if c != brand) else "yes"


def summarise(check: dict, records: list[dict], brand: str, competitors: list[str],
              duplicates_dropped: int = 0) -> dict:
    records, extra = _dedupe(records)
    duplicates_dropped += extra
    out = {"id": check["id"], "platform": check["platform"], "params": check["params"],
           "observed_at": records[0]["observed_at"] if records else None,
           "location": records[0].get("location") if records else None,
           "offers": len(records), "duplicates_dropped": duplicates_dropped}
    if check["platform"] == "okala":
        return {**out, **_okala(records, brand, competitors)}
    hits = [(r, _brand_hit(r, brand, competitors)) for r in records]
    mine = [r for r, h in hits if h == "yes"]
    top30 = records[:30]
    out.update({
        "total_items": records[0].get("total_items") if records else 0,
        "top": [{"rank": r["result_rank"], "title": r["title"], "sale": r["sale_price"], "list": r["list_price"]}
                for r in records[:TOP_N]],
        "brand": {"name": brand, "offers": len(mine), "share": round(len(mine) / len(records), 4) if records else 0,
                  "distinct_products": len({r["title"] for r in mine}),
                  "first_position": mine[0]["result_rank"] if mine else None,
                  "positions": [r["result_rank"] for r in mine],
                  "products": [{"rank": r["result_rank"], "title": r["title"], "sale": r["sale_price"],
                                "list": r["list_price"]} for r in mine],
                  "ambiguous": [{"rank": r["result_rank"], "title": r["title"]} for r, h in hits if h == "ambiguous"]},
        "competitors_in_top30": {c: n for c in competitors if c != brand
                                 if (n := sum(1 for r in top30 if c in (r["title"] or "")))},
    })
    return out


def _okala(records: list[dict], brand: str, competitors: list[str]) -> dict:
    stores = {r["store_id"]: r["store_name"] for r in records}
    mine = [r for r in records if _brand_hit(r, brand, competitors) == "yes"]
    per_store = defaultdict(list)
    for r in mine:
        per_store[r["store_id"]].append(r["result_rank"])
    prices = defaultdict(list)
    for r in mine:
        if r["sale_price"]:
            prices[r["title"]].append(r["sale_price"])
    by_brand = Counter(r.get("brand") or "?" for r in records)
    disc_by_brand = Counter(r.get("brand") or "?" for r in records if r.get("list_price"))
    return {
        "stores": len(stores),
        "brand": {"name": brand, "offers": len(mine), "share": round(len(mine) / len(records), 4) if records else 0,
                  "stores_carrying": len(per_store),
                  "best_shelf_position_per_store": sorted(min(v) for v in per_store.values()),
                  "discounted_offers": sum(1 for r in mine if r["list_price"]),
                  "prices": {t: {"stores": len(v), "min": min(v), "median": statistics.median(v), "max": max(v)}
                             for t, v in sorted(prices.items(), key=lambda kv: -len(kv[1]))}},
        "offers_by_brand": dict(by_brand.most_common(12)),
        "discounted_offers_by_brand": dict(disc_by_brand.most_common(12)),
    }


def summarise_keywords(check: dict, words: list[str], brand: str, observed_at: str | None) -> dict:
    rank = next((i for i, w in enumerate(words, 1) if brand in w), None)
    return {"id": check["id"], "platform": check["platform"], "params": check["params"], "observed_at": observed_at,
            "keywords": words, "brand_keyword_rank": rank}


# ---------------------------------------------------------------- snapshot files
def _save(date: str, summaries: list[dict], raws: dict[str, object], meta: dict) -> Path:
    d = SNAP_DIR / date
    (d / "raw").mkdir(parents=True, exist_ok=True)
    for cid, raw in raws.items():
        with gzip.open(d / "raw" / f"{cid}.json.gz", "wt", encoding="utf-8") as f:
            json.dump(raw, f, ensure_ascii=False)
    old = {}
    if (d / "summary.json").exists():                     # running one check again keeps the others
        old = {s["id"]: s for s in json.loads((d / "summary.json").read_text(encoding="utf-8"))["checks"]}
    old.update({s["id"]: s for s in summaries})
    doc = {"date": date, **meta, "checks": list(old.values())}
    (d / "summary.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    return d


def load_snapshot(date: str) -> dict:
    p = SNAP_DIR / date / "summary.json"
    if not p.exists():
        raise SystemExit(f"no snapshot for {date} (expected {p})")
    return json.loads(p.read_text(encoding="utf-8"))


# ---------------------------------------------------------------- run (live)
def run(date: str, only: list[str] | None) -> int:
    from app.config import load_settings
    from app.connectors import snappmarket_public as sm
    from app.connectors.base import Capability
    from app.connectors.http import CollectionError, PoliteHttpClient
    from app.connectors.platforms import get_connector

    doc = load_checks()
    checks = [c for c in doc["checks"] if not only or c["id"] in only]
    if only and len(checks) != len(only):
        raise SystemExit(f"unknown check id(s): {sorted(set(only) - {c['id'] for c in checks})}")
    s = load_settings()
    summaries, raws, failed = [], {}, []
    for c in checks:
        p = c["platform"]
        ps = s.platforms[p]
        s2 = replace(s, platforms={**s.platforms, p: replace(ps, public_collection_enabled=True)})
        print(f"- {c['id']}: ", end="", flush=True)
        if c.get("kind") == "suggest":
            try:
                r = PoliteHttpClient(s2).get(sm.suggest_url(ps.public_base_url or sm.DEFAULT_BASE_URL, c["params"]["suggest"]))
                words = sm.parse_suggestions(r.text)
            except (CollectionError, Exception) as e:            # noqa: BLE001 - reported, the run goes on
                print(f"failed ({e})"); failed.append(c["id"]); continue
            summaries.append(summarise_keywords(c, words, doc["brand"], datetime.now().astimezone().isoformat()))
            raws[c["id"]] = json.loads(r.text)
            print(f"{len(words)} keywords")
            continue
        res = get_connector(p, s2).fetch(Capability.SEARCH_RESULTS, **c["params"])
        if res.status.value != "AVAILABLE":
            print(f"{res.status.value}: {res.reason}"); failed.append(c["id"]); continue
        summaries.append(summarise(c, res.records, doc["brand"], doc["competitors"], res.duplicates_dropped))
        raws[c["id"]] = {"params": c["params"], "raw": res.raw}
        print(f"{len(res.records)} offers")
    if summaries:
        d = _save(date, summaries, raws, {"source": "live run", "brand": doc["brand"]})
        print(f"\nsaved {len(summaries)} check(s) to {d}")
    if failed:
        print(f"not saved (see reasons above): {failed}")
    return 1 if failed else 0


# ---------------------------------------------------------------- import market_check dumps
def import_dumps(date: str, dumps_dir: Path | None = None) -> int:
    """Build a snapshot from market_check's saved answers of that day (latest answer per check)."""
    doc = load_checks()
    day = date.replace("-", "")
    files = sorted((dumps_dir or DUMPS_DIR).glob(f"*-{day}-*.json"))
    summaries, raws = [], {}
    for c in doc["checks"]:
        found = None
        for f in files:
            if not f.name.startswith(c["platform"]):
                continue
            d = json.loads(f.read_text(encoding="utf-8"))
            if c.get("kind") == "suggest":
                if f.name.endswith("-keywords.json") and isinstance(d, dict) and "suggested_keywords" in d:
                    found = (f, d)
            elif isinstance(d, dict) and d.get("status") == "AVAILABLE" and _same(d.get("params"), c["params"]):
                found = (f, d)
        if not found:
            print(f"- {c['id']}: no saved answer for {date}")
            continue
        f, d = found
        if c.get("kind") == "suggest":
            hh = f.name.split("-")[2]
            summaries.append(summarise_keywords(c, d["suggested_keywords"], doc["brand"], f"{date}T{hh[:2]}:{hh[2:4]} (local time)"))
            raws[c["id"]] = d
        else:
            summaries.append(summarise(c, d["records"], doc["brand"], doc["competitors"], d.get("duplicates_dropped", 0)))
            raws[c["id"]] = {"params": d["params"], "raw": d["raw"]}
        print(f"- {c['id']}: {f.name}")
    if not summaries:
        return 1
    d = _save(date, summaries, raws, {"source": "imported from market_check answers", "brand": doc["brand"]})
    print(f"\nsaved {len(summaries)} check(s) to {d}")
    return 0


def _same(a: dict | None, b: dict) -> bool:
    norm = lambda p: {k: v for k, v in (p or {}).items() if k != "pages" and v not in (None, "")}  # noqa: E731
    return norm(a) == norm(b) and (a or {}).get("pages", 1) == b.get("pages", 1)


# ---------------------------------------------------------------- show / compare
def _f(v):
    return "-" if v is None else f"{v:,.0f}" if isinstance(v, (int, float)) else str(v)


def show(date: str) -> int:
    snap = load_snapshot(date)
    print(f"snapshot {date} ({snap.get('source')}), brand {snap.get('brand')}\n")
    for s in snap["checks"]:
        print(f"[{s['id']}] {s['platform']} {s['params']}  at {s.get('observed_at')}")
        if "keywords" in s:
            print(f"  keywords: {s['keywords']}\n  brand keyword rank: {s['brand_keyword_rank']}\n")
            continue
        b = s["brand"]
        if s["platform"] == "okala":
            print(f"  stores {s['stores']}, offers {s['offers']}; brand {b['offers']} offers ({b['share']:.0%}) in "
                  f"{b['stores_carrying']} stores, {b['discounted_offers']} discounted")
        else:
            print(f"  total {_f(s['total_items'])}, offers {s['offers']}; brand {b['offers']} ({b['share']:.0%}), "
                  f"first at {b['first_position']}, positions {b['positions']}")
            if b["ambiguous"]:
                print(f"  not counted (another brand in the name): {[a['title'] for a in b['ambiguous']]}")
        print()
    return 0


def compare(a: str, b: str) -> int:
    A, B = load_snapshot(a), load_snapshot(b)
    sa, sb = {s["id"]: s for s in A["checks"]}, {s["id"]: s for s in B["checks"]}
    print(f"compare {a} -> {b}\n")
    for cid in [c for c in sa if c in sb]:
        x, y = sa[cid], sb[cid]
        print(f"[{cid}]")
        if "keywords" in x:
            print(f"  brand keyword rank: {x['brand_keyword_rank']} -> {y['brand_keyword_rank']}")
            new, gone = [w for w in y["keywords"] if w not in x["keywords"]], [w for w in x["keywords"] if w not in y["keywords"]]
            if new or gone:
                print(f"  new keywords: {new}\n  gone: {gone}")
            print()
            continue
        bx, by = x["brand"], y["brand"]
        print(f"  brand offers: {bx['offers']} -> {by['offers']}   share: {bx['share']:.0%} -> {by['share']:.0%}")
        if x["platform"] == "okala":
            print(f"  stores: {x['stores']} -> {y['stores']}   carrying the brand: {bx['stores_carrying']} -> "
                  f"{by['stores_carrying']}   discounted brand offers: {bx['discounted_offers']} -> {by['discounted_offers']}")
            for t in sorted(set(bx["prices"]) | set(by["prices"])):
                p, q = bx["prices"].get(t), by["prices"].get(t)
                if p and q and p["median"] != q["median"]:
                    print(f"  median price {_f(p['median'])} -> {_f(q['median'])} ({(q['median'] / p['median'] - 1):+.1%})  {t[:50]}")
                elif bool(p) != bool(q):
                    print(f"  {'new' if q else 'gone'}: {t[:60]}")
            dx, dy = x["discounted_offers_by_brand"], y["discounted_offers_by_brand"]
            moved = {k: (dx.get(k, 0), dy.get(k, 0)) for k in set(dx) | set(dy) if dx.get(k, 0) != dy.get(k, 0)}
            if moved:
                print(f"  discounted offers by brand (before, after): {moved}")
        else:
            print(f"  total results: {_f(x['total_items'])} -> {_f(y['total_items'])}   first brand position: "
                  f"{bx['first_position']} -> {by['first_position']}")
            print(f"  positions: {bx['positions']} -> {by['positions']}")
            px = {p["title"]: p for p in bx["products"]}
            py = {p["title"]: p for p in by["products"]}
            for t in sorted(set(px) | set(py)):
                p, q = px.get(t), py.get(t)
                if p and q and (p["rank"], p["sale"]) != (q["rank"], q["sale"]):
                    print(f"  {t[:50]}: rank {p['rank']} -> {q['rank']}, price {_f(p['sale'])} -> {_f(q['sale'])}")
                elif bool(p) != bool(q):
                    print(f"  {'new' if q else 'gone'}: {t[:60]}")
            top_x, top_y = [t["title"] for t in x["top"][:3]], [t["title"] for t in y["top"][:3]]
            if top_x != top_y:
                print(f"  top 3 was: {top_x}\n  top 3 now: {top_y}")
            cx, cy = x["competitors_in_top30"], y["competitors_in_top30"]
            moved = {k: (cx.get(k, 0), cy.get(k, 0)) for k in set(cx) | set(cy) if cx.get(k, 0) != cy.get(k, 0)}
            if moved:
                print(f"  competitors in top 30 (before, after): {moved}")
        print()
    only = sorted(set(sa) ^ set(sb))
    if only:
        print(f"in only one of the two snapshots: {only}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="run the checks live and save today's snapshot")
    r.add_argument("--only", nargs="+", help="check ids from checks.json")
    r.add_argument("--date", default=datetime.now().strftime("%Y-%m-%d"))
    sh = sub.add_parser("show")
    sh.add_argument("date")
    c = sub.add_parser("compare")
    c.add_argument("before")
    c.add_argument("after")
    im = sub.add_parser("import-dumps", help="build a snapshot from market_check's saved answers")
    im.add_argument("--date", required=True)
    im.add_argument("--dir", type=Path)
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if a.cmd == "run":
        return run(a.date, a.only)
    if a.cmd == "show":
        return show(a.date)
    if a.cmd == "compare":
        return compare(a.before, a.after)
    return import_dumps(a.date, a.dir)


if __name__ == "__main__":
    raise SystemExit(main())
