"""Manual live check of the Okala and Snapp Market collectors, from your own machine.

    python -m app.connectors.market_check okala --category textile-detergent --brand اکتیو
    python -m app.connectors.market_check snappmarket --category tissues-household-cleaning --sub laundry-detergent --brand اکتیو
    python -m app.connectors.market_check snappmarket --q "مایع لباسشویی" --brand اکتیو
    python -m app.connectors.market_check snappmarket --suggest "مایع لباسشویی"
    python -m app.connectors.market_check snappmarket --list-categories

Nothing is stored in the database; the raw answers are saved under data/runtime/market_check/
(git-ignored). Same polite client as the app (robots.txt, minimum interval, backoff, identifiable
User-Agent; set HTTP_CONTACT in .env). No login, cookies or tokens. The location defaults to the point
each site uses before a shopper picks an address; pass --lat/--lon for another area.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from collections import defaultdict
from dataclasses import replace
from datetime import datetime
from pathlib import Path

from app.config import load_settings
from app.connectors import okala_public as ok
from app.connectors import snappmarket_public as sm
from app.connectors.base import Capability
from app.connectors.http import CollectionError, PoliteHttpClient
from app.connectors.platforms import get_connector

OUT_DIR = Path(__file__).resolve().parents[2] / "data" / "runtime" / "market_check"
MODULES = {"okala": ok, "snappmarket": sm}


def _fmt(v):
    return f"{v:,.0f}" if v else "-"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("platform", choices=sorted(MODULES))
    ap.add_argument("--category", help="category slug (okala: textile-detergent; snappmarket: tissues-household-cleaning)")
    ap.add_argument("--sub", help="snappmarket sub-category slug, e.g. laundry-detergent")
    ap.add_argument("--q", help="snappmarket: search text")
    ap.add_argument("--suggest", help="snappmarket: show the site's search suggestions for this text and stop")
    ap.add_argument("--top-keywords", action="store_true", help="snappmarket: show the site's top keywords and stop")
    ap.add_argument("--list-categories", action="store_true", help="snappmarket: list category / sub-category slugs and stop")
    ap.add_argument("--pages", type=int, default=1)
    ap.add_argument("--lat", type=float)
    ap.add_argument("--lon", type=float)
    ap.add_argument("--brand", help="brand to locate (matched in the product name), e.g. اکتیو")
    ap.add_argument("--show", type=int, default=15)
    ap.add_argument("--base-url")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    mod = MODULES[a.platform]
    s = load_settings()
    ps = s.platforms[a.platform]
    base = a.base_url or ps.public_base_url or mod.DEFAULT_BASE_URL
    s = replace(s, platforms={**s.platforms, a.platform: replace(ps, public_collection_enabled=True, public_base_url=base)})
    loc = {k: v for k, v in (("lat", a.lat), ("lon", a.lon)) if v is not None}
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    stamp = f"{a.platform}-{datetime.now():%Y%m%d-%H%M%S}"

    if a.list_categories:
        if a.platform != "snappmarket":
            ap.error("--list-categories exists only for snappmarket (Okala: the part after okala.com/browse/)")
        return list_categories(s, base, loc, OUT_DIR / f"{stamp}-categories.json")

    if a.suggest or a.top_keywords:
        if a.platform != "snappmarket":
            ap.error("--suggest / --top-keywords exist only for snappmarket")
        try:
            url = sm.suggest_url(base, a.suggest, loc) if a.suggest else sm.top_keywords_url(base, loc)
        except ValueError as e:
            ap.error(str(e))
        print(f"  GET {url}\n")
        try:
            r = PoliteHttpClient(s).get(url)
            words = sm.parse_suggestions(r.text)
        except CollectionError as e:
            print(f"status   : {e.status}\nreason   : {e.reason}")
            return 1
        (OUT_DIR / f"{stamp}-keywords.json").write_text(r.text, encoding="utf-8")
        print("keywords, in the order the site suggests them (an order, not search volumes):")
        for i, w in enumerate(words, 1):
            print(f"  {i:>2}. {w}")
        return 0

    params = {"category": a.category, "sub_category": a.sub, "q": a.q, "pages": a.pages, **loc}
    params = {k: v for k, v in params.items() if v not in (None, "")}
    try:
        urls = mod.build_urls(base, params)
    except ValueError as e:
        ap.error(str(e))
    print(f"base URL : {base}\nUser-Agent: {s.http_user_agent}\nrequests : {len(urls)} "
          f"(min interval {s.http_min_interval_s:g}s)")
    for u in urls:
        print(f"  GET {u}")
    print()
    res = get_connector(a.platform, s).fetch(Capability.SEARCH_RESULTS, **params)
    dump = OUT_DIR / f"{stamp}.json"
    dump.write_text(json.dumps({"status": res.status.value, "reason": res.reason, "params": params,
                                "duplicates_dropped": res.duplicates_dropped,
                                "raw": res.raw, "records": res.records}, ensure_ascii=False, indent=1,
                               default=str), encoding="utf-8")
    recs = res.records
    print(f"status   : {res.status.value}\nreason   : {res.reason}\nrecords  : {len(recs)}  (prices in toman)")
    if res.duplicates_dropped:
        print(f"repeats  : {res.duplicates_dropped} offer(s) the site served twice were dropped (first position kept,"
              " so the list of positions can skip numbers)")
    if not recs:
        if res.status.value == "AVAILABLE":
            hint = ("python -m app.connectors.market_check snappmarket --list-categories"
                    if a.platform == "snappmarket" else "the part after okala.com/browse/ or okala.com/category/")
            print("\nthe site answered, but with an empty list. The site does not report unknown names as errors,"
                  f"\nso check the spelling of the category / sub-category slug ({hint}).")
        print(f"\nraw answers saved to {dump}")
        return 0 if res.status.value == "AVAILABLE" else 1

    if a.platform == "okala":
        stores = {r["store_id"]: r["store_name"] for r in recs}
        print(f"stores   : {len(stores)} serving this point; first store's shelf:")
        first = recs[0]["store_id"]
        rows = [r for r in recs if r["store_id"] == first]
    else:
        print(f"results  : {recs[0]['total_items']:,.0f} in total; {len(recs)} distinct offers in the order shown:")
        rows = recs
        if a.q and len(urls) > 1:
            print("  note: text-search order shifts a little between requests, so pages fetched 5s apart can\n"
                  "        repeat or skip items; treat positions past the first page as approximate")
    for r in rows[: a.show]:
        disc = f"-{r['discount_percent_shown']:.0f}%" if r.get("discount_percent_shown") else ""
        print(f"  {r['result_rank']:>3}  {_fmt(r['sale_price']):>10}  {_fmt(r['list_price']):>10} {disc:>5}  "
              f"{r['availability']:<12} {(r['title'] or '')[:48]}")

    if a.brand:
        hit = [r for r in recs if a.brand in (r["title"] or "") or a.brand == (r.get("brand") or "")]
        print(f"\n'{a.brand}': {len(hit)} of {len(recs)} records ({len(hit) / len(recs):.0%})")
        if a.platform == "okala":
            per_store = defaultdict(list)
            for r in hit:
                per_store[r["store_id"]].append(r["result_rank"])
            print(f"  carried by {len(per_store)} of {len(stores)} stores; best shelf position per store: "
                  f"{sorted(min(v) for v in per_store.values())[:20]}")
            by_product = defaultdict(list)
            for r in hit:
                if r["sale_price"]:
                    by_product[r["title"]].append(r["sale_price"])
            print("  price across stores (min / median / max, toman):")
            for t, ps_ in sorted(by_product.items(), key=lambda kv: -len(kv[1]))[:8]:
                print(f"    {len(ps_):>2} stores  {_fmt(min(ps_)):>9} / {_fmt(statistics.median(ps_)):>9} / "
                      f"{_fmt(max(ps_)):>9}  {t[:45]}")
            n_disc = sum(1 for r in hit if r["list_price"])
            print(f"  on discount: {n_disc} of {len(hit)} offers")
        else:
            names = {r["title"] for r in hit}
            if len(names) < len(hit):
                print(f"  {len(names)} different products (the same product from different shops counts once here)")
            print(f"  positions: {[r['result_rank'] for r in hit]}")
    print(f"\nraw answers saved to {dump}")
    return 0


def list_categories(s, base: str, loc: dict, dump: Path) -> int:
    url = sm.categories_url(base, loc)
    print(f"  GET {url}\n")
    try:
        r = PoliteHttpClient(s).get(url)
        cats = sm.parse_categories(r.text)
    except CollectionError as e:
        print(f"status   : {e.status}\nreason   : {e.reason}")
        return 1
    dump.write_text(r.text, encoding="utf-8")
    for c in cats:
        print(f"{c['slug']:<36} {c['title']}")
        for x in c["sub"]:
            print(f"    --sub {x['slug']:<28} {x['title']}")
    print("\nuse: --category <slug> [--sub <sub-slug>]")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
