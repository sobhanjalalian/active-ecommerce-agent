"""Active's own website (active.ir): the official product list, saved as a dated file.

    python -m app.connectors.active_site run          # read the catalogue today and save it
    python -m app.connectors.active_site show         # print what the latest saved copy says

Why: the market pages compare Active with other brands. This file tells us what Active itself says it sells
(88 products on 2 Dec 2026), so the report can show which of Active's own categories are missing or thin on
each shop, and which "Active" offers are not in the official list.

What is read: only the public product list that the site itself advertises in its page head
(`/wp-json/wc/store/v1/products`, the WooCommerce Store API). No login, no cookies, no prices (the site shows
none). Every request goes through PoliteHttpClient: robots.txt, at least 5 s between requests, back-off.
The company facts (producer, factory, distributor, shops, group) were read once from the site's own "about"
pages and are carried forward from the previous saved copy; edit market_checks/active_site/<date>.json by hand
if the company pages change. Manual tool, like the other collectors: never called by the app or the graded demo.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DIR = ROOT / "market_checks" / "active_site"
BASE = "https://www.active.ir"
PRODUCTS = BASE + "/wp-json/wc/store/v1/products?per_page=100&page={page}"
TOP = re.compile(r"^بهداشت ")           # parent groups (house, clothes, skin, hair, baby) are not product categories


def _fix(s: str) -> str:
    return (re.sub(r"&#0?38;|&amp;", "&", s or "").replace("ي", "ی").replace("ك", "ک")
            .replace("&#8211;", "-").strip())


def parse_products(pages: list[list[dict]]) -> list[list]:
    """[[id, name, "leaf category|leaf category"]] sorted by id; parent groups are dropped."""
    out = {}
    for page in pages:
        for p in page:
            cats = [_fix(c["name"]) for c in p.get("categories", [])]
            out[p["id"]] = [p["id"], re.sub(r"\s+", " ", _fix(p["name"])), "|".join(c for c in cats if not TOP.match(c))]
    return sorted(out.values(), key=lambda r: r[0])


def categories(products: list[list]) -> list[list]:
    n: dict[str, int] = {}
    for _id, _name, c in products:
        for x in filter(None, c.split("|")):
            n[x] = n.get(x, 0) + 1
    return sorted(([k, v] for k, v in n.items()), key=lambda kv: (-kv[1], kv[0]))


def latest(directory: Path | None = None) -> dict | None:
    files = sorted((directory or DIR).glob("????-??-??.json"))
    return json.loads(files[-1].read_text(encoding="utf-8")) if files else None


def collect(client, previous: dict | None = None) -> dict:
    """client: anything with get(url) -> object with .text (PoliteHttpClient)."""
    pages = []
    for page in range(1, 6):                                    # 88 products today; 5 pages of 100 is a hard stop
        batch = json.loads(client.get(PRODUCTS.format(page=page)).text)
        if not isinstance(batch, list):
            raise RuntimeError("active.ir: unexpected product answer")
        pages.append(batch)
        if len(batch) < 100:
            break
    products = parse_products(pages)
    if not products:
        raise RuntimeError("active.ir: no products found")
    prev = previous or {}
    return {"source": BASE + "/", "observed_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "how": "WooCommerce Store API (public, advertised in the page head); robots.txt honoured; no login",
            "company": prev.get("company", {}), "menu_categories": prev.get("menu_categories", []),
            "categories": categories(products), "products": products}


def save(day: str, doc: dict, directory: Path | None = None) -> Path:
    d = directory or DIR
    d.mkdir(parents=True, exist_ok=True)
    out = d / f"{day}.json"
    out.write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return out


def run(day: str) -> int:
    from app.config import load_settings
    from app.connectors.http import CollectionError, PoliteHttpClient
    client = PoliteHttpClient(load_settings())
    prev = latest()
    try:
        doc = collect(client, prev)
    except (CollectionError, RuntimeError, ValueError) as e:
        print(f"failed: {e}")
        return 1
    out = save(day, doc)
    print(f"{len(doc['products'])} products, {len(doc['categories'])} categories -> {out.relative_to(ROOT)}")
    if prev:
        old = {r[0]: r[1] for r in prev["products"]}
        new = {r[0]: r[1] for r in doc["products"]}
        for i in sorted(new.keys() - old.keys()):
            print(f"  new on the site: {new[i]}")
        for i in sorted(old.keys() - new.keys()):
            print(f"  gone from the site: {old[i]}")
    return 0


def show() -> int:
    d = latest()
    if not d:
        print("no saved copy yet: run  python -m app.connectors.active_site run")
        return 1
    print(f"{d['source']}  observed {d['observed_at']}\n{len(d['products'])} products")
    for name, n in d["categories"]:
        print(f"  {n:3d}  {name}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="read the official product list and save it")
    r.add_argument("--date", default=datetime.now().strftime("%Y-%m-%d"))
    sub.add_parser("show", help="print the latest saved copy")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    return run(a.date) if a.cmd == "run" else show()


if __name__ == "__main__":
    raise SystemExit(main())
