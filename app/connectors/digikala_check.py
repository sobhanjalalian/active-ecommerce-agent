"""Manual check of the Digikala collector against the real site, from your own machine.

    python -m app.connectors.digikala_check "شامپو"
    python -m app.connectors.digikala_check --category category-shampoo --pages 2
    python -m app.connectors.digikala_check --product dkp-1234567

Nothing is stored in the database. The raw responses are saved under data/runtime/digikala_check/ so a
parser mismatch can be diagnosed (that folder is git-ignored). Uses the same polite client as the app:
robots.txt, a minimum interval between requests, retries with backoff, and an identifiable User-Agent
(set HTTP_CONTACT in .env first). This command works even while collection is disabled in .env, because
running it is itself the explicit, one-off opt-in; the app's routes stay off until .env enables them.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import replace
from datetime import datetime
from pathlib import Path

from app.config import load_settings
from app.connectors import digikala_public as dk
from app.connectors.base import Capability
from app.connectors.http import CollectionError, PoliteHttpClient
from app.connectors.platforms import get_connector

OUT_DIR = Path(__file__).resolve().parents[2] / "data" / "runtime" / "digikala_check"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("q", nargs="?", help="search text (any product, any brand)")
    ap.add_argument("--category", help="category slug, e.g. category-shampoo")
    ap.add_argument("--product", action="append", help="product id (123456 or dkp-123456); repeatable")
    ap.add_argument("--pages", type=int, default=1, help=f"listing pages (1..{dk.MAX_PAGES})")
    ap.add_argument("--base-url", default=None, help=f"default: .env value or {dk.DEFAULT_BASE_URL}")
    ap.add_argument("--show", type=int, default=10, help="rows to print")
    ap.add_argument("--path", help="probe one raw API path on the base URL (e.g. /v2/product/123/) and print "
                                   "the beginning of the answer; used to find the current endpoint shape")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")          # Persian titles in the Windows console

    s = load_settings()
    ps = s.platforms["digikala"]
    base = a.base_url or ps.public_base_url or dk.DEFAULT_BASE_URL
    s = replace(s, platforms={**s.platforms, "digikala": replace(ps, public_collection_enabled=True,
                                                                  public_base_url=base)})
    if a.path:
        return probe(s, base, a.path)
    params = {"q": a.q, "category": a.category, "product_ids": a.product, "pages": a.pages}
    params = {k: v for k, v in params.items() if v}
    cap = Capability.PRODUCTS if a.product else Capability.SEARCH_RESULTS
    try:
        urls = dk.build_urls(base, params)
    except ValueError as e:
        ap.error(str(e))
    print(f"base URL : {base}\nUser-Agent: {s.http_user_agent}\nrequests : {len(urls)} "
          f"(min interval {s.http_min_interval_s:g}s)")
    for u in urls:
        print(f"  GET {u}")
    print()

    res = get_connector("digikala", s).fetch(cap, **params)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    dump = OUT_DIR / f"{datetime.now():%Y%m%d-%H%M%S}.json"
    dump.write_text(json.dumps({"status": res.status.value, "reason": res.reason, "params": params,
                                "raw": res.raw, "records": res.records}, ensure_ascii=False, indent=1,
                               default=str), encoding="utf-8")
    print(f"status   : {res.status.value}\nreason   : {res.reason}\nrecords  : {len(res.records)}")
    for r in res.records[: a.show]:
        lp = f"{r['list_price']:,.0f}" if r["list_price"] else "-"
        sp = f"{r['sale_price']:,.0f}" if r["sale_price"] else "-"
        print(f"  {r['platform_product_id']:>14}  {sp:>12}  {lp:>12}  {r['availability']:<12}  "
              f"{(r['title'] or '')[:45]}")
    if res.records:
        print("  (prices in toman, converted from the rial values Digikala sends)")
    print(f"\nraw responses saved to {dump}")
    return 0 if res.status.value == "AVAILABLE" else 1


def probe(s, base: str, path: str) -> int:
    if not path.startswith("/") or "//" in path:
        raise SystemExit("--path must be a path on the API host, e.g. /v2/product/123/")
    url = base.rstrip("/") + path
    print(f"  GET {url}\n")
    try:
        r = PoliteHttpClient(s).get(url)
        code, body = r.status_code, r.text
    except CollectionError as e:
        code, body = e.status, e.reason
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    dump = OUT_DIR / f"probe-{datetime.now():%Y%m%d-%H%M%S}.json"
    dump.write_text(json.dumps({"url": url, "status": code, "body": body}, ensure_ascii=False), encoding="utf-8")
    print(f"status   : {code}\nbody     : {body[:800]}\n\nfull answer saved to {dump}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
