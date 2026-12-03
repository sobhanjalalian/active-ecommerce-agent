"""Daily banner collection: who holds the sliders, banners and brand rows of Digikala and Okala today.

    python -m app.connectors.placements_collect run                    # all platforms, today's date
    python -m app.connectors.placements_collect run --platform okala --samples 6
    python -m app.connectors.placements_collect run --db               # also store the rows in the database
    python -m app.connectors.placements_collect show                   # brand share of banners, latest day

One run writes market_checks/<date>/placements-<platform>.json: every banner seen (page, zone, type A/B/C, brand,
title, link, picture, campaign dates) and, per brand, how many banners and how much of the page loads they take.
Endpoints and what each field means: app/connectors/banner_sources.py.

* Okala tells the share of page loads of each banner (exposure 100 / 50 / 25 = types A / B / C) and rotates the
  B and C banners between loads, so each page (home, store, search) is read `--samples` times (default 4).
* Digikala's home page is read once: its slider serves all banners on every load. Which brand bought the
  «sponsored brand» row of each category and search is already in today's brands-digikala.json
  (daily_collect), so it is copied from there instead of asking the site again.
* Snapp Market's home sections need the web app's guest token; no token is ever sent, so the platform is
  recorded as AUTH_REQUIRED (one anonymous request confirms it each day).

Same polite client as the other collectors (anonymous, no cookies, robots.txt, at least HTTP_MIN_INTERVAL_S between
requests to one host, back-off). A manual tool: never called by the app or by the graded demo.
"""

from __future__ import annotations

import argparse
import gzip
import json
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from app.connectors import banner_sources as bs
from app.intelligence.brand_market import OWN

ROOT = Path(__file__).resolve().parents[2]
SNAP_DIR = ROOT / "market_checks"
ORDER = ["okala", "digikala", "snappmarket"]
DEFAULT_SAMPLES = 4


class _Http:
    """PoliteHttpClient.get that remembers every raw answer (for --raw)."""

    def __init__(self, client):
        self.client, self.raw = client, []

    def get(self, url: str) -> str:
        r = self.client.get(url)
        self.raw.append({"url": url, "status_code": r.status_code, "body": r.text})
        return r.text


# ---------------------------------------------------------------- collection, one platform
def collect_digikala(http: _Http, observed_at: str, base: str = bs.DK_BASE) -> dict:
    widgets = bs.dk_home_widgets(http.get(bs.dk_home_url(base)))
    for w in widgets:
        if w["items"] is None:                                  # loaded by the page after the first answer
            ww = bs.dk_widget(http.get(bs.dk_widget_url(w["id"], base)))
            w["items"], w["show_type"] = ww["items"], ww["show_type"] or w["show_type"]
    banners = bs.dk_banners(widgets, observed_at)
    slots = [{"page": "home", "zone": bs._zone(w["utm"]), "banners": len(w["items"] or [])} for w in widgets]
    return {"platform": "digikala", "status": "ok", "pages": {"home": {"loads": 1}}, "banners": banners, "slots": slots}


def collect_okala(http: _Http, observed_at: str, samples: int = DEFAULT_SAMPLES, pages=tuple(bs.OK_PAGES),
                  guids: dict | None = None, base: str = bs.OK_BASE) -> dict:
    guids = guids if guids is not None else {}
    ids = bs.ok_store_ids(http.get(bs.ok_stores_url(base)))
    if not ids:
        raise RuntimeError("Okala listed no store at its default point")
    banners, slots = [], []
    for page in pages:
        loads = [bs.ok_banners(http.get(bs.ok_widgets_url(page, ids, base)), page, observed_at, guids) for _ in range(samples)]
        merged = bs.merge_loads(loads)
        banners += merged
        for zone in dict.fromkeys(b["zone"] for b in merged):
            slots.append({"page": page, "zone": zone, "banners": sum(1 for b in merged if b["zone"] == zone)})
    bs.fill_from_guids(banners, guids)
    return {"platform": "okala", "status": "ok", "stores": len(ids), "location": [bs.OK_LAT, bs.OK_LON],
            "pages": {p: {"loads": samples} for p in pages}, "banners": banners, "slots": slots}


def collect_snappmarket(http: _Http, observed_at: str) -> dict:
    from app.connectors.http import CollectionError
    try:
        http.get(bs.SM_HOME_URL)
    except CollectionError as e:
        return {"platform": "snappmarket", "status": e.status, "reason": e.reason, "banners": [], "slots": [],
                "note": "home sections need the web app's guest token; no token is sent. Type the banners in from a "
                        "screenshot (dataset media_placements) if they are needed."}
    return {"platform": "snappmarket", "status": "PARSE_ERROR", "banners": [], "slots": [],
            "reason": "answered without a token, but no parser is written for it yet; save the answer with --raw and add one"}


def sponsored_from_brands(day_dir: Path) -> list[dict]:
    """Digikala's «sponsored brand» row of each category and search word, from today's brands-digikala.json."""
    f = day_dir / "brands-digikala.json"
    if not f.exists():
        return []
    doc = json.loads(f.read_text(encoding="utf-8"))
    out = []
    cat = (doc.get("scopes") or {}).get("category") or {}
    for slug, brand in (cat.get("sponsored_by_category") or {}).items():
        out.append({"page": f"category:{slug}", "brand": brand})
    for k, sc in (doc.get("scopes") or {}).items():
        if k.startswith("kw:"):
            out.append({"page": f"search:{k[3:]}", "brand": sc.get("sponsored")})
    return out


# ---------------------------------------------------------------- summary
def summary(doc: dict) -> dict:
    """Per brand: banners, by type, and the share of the page loads its banners take (house promotions apart).

    weight = sum of exposure / 100 over the brand's banners: 1 = one banner on every load, 0.25 = a type-C banner.
    share  = the brand's weight / the weight of all brand banners (Okala's and Digikala's own promotions left out).
    """
    per: dict[str, dict] = defaultdict(lambda: {"banners": 0, "A": 0, "B": 0, "C": 0, "carousel": 0, "store": 0,
                                                "weight": 0.0, "pages": set()})
    house = 0
    for b in doc.get("banners") or []:
        if b.get("house"):
            house += 1
            continue
        name = b.get("advertiser") or "?"
        p = per[name]
        p["banners"] += 1
        if b["placement_type"] == "carousel":
            p["carousel"] += 1
        elif b["placement_type"] == "store_banner":
            p["store"] += 1
        if b.get("share_class") in ("A", "B", "C") and b["placement_type"] != "carousel":
            p[b["share_class"]] += 1
        if b["placement_type"] != "carousel":
            p["weight"] += (b.get("exposure") or 100) / 100
        p["pages"].add(b["page"])
    total = sum(v["weight"] for v in per.values())
    rows = []
    for name, v in per.items():
        rows.append({"brand": name, "own": name == OWN, **{k: v[k] for k in ("banners", "A", "B", "C", "carousel", "store")},
                     "weight": round(v["weight"], 2), "share": round(100 * v["weight"] / total, 1) if total else None,
                     "pages": sorted(v["pages"])})
    rows.sort(key=lambda r: (-r["weight"], -r["banners"], r["brand"]))
    return {"brands": rows, "house": house, "total_weight": round(total, 2),
            "own_banners": sum(r["banners"] for r in rows if r["own"])}


# ---------------------------------------------------------------- database rows
def db_rows(doc: dict, evidence: str | None = None) -> list[dict]:
    """placements-<platform>.json -> media_placements rows (one per banner; sponsored rows on Digikala too)."""
    rows = []
    pos: dict[tuple, int] = defaultdict(int)
    for b in doc.get("banners") or []:
        page = f"{b['page']}/{b['zone']}"
        pos[(b["placement_type"], page)] += 1
        rows.append({"platform": doc["platform"], "placement_type": b["placement_type"], "page": page[:120],
                     "position": pos[(b["placement_type"], page)], "advertiser": b.get("advertiser"),
                     "title": b.get("title") or b.get("name"), "target_url": b.get("target_url"),
                     "image_url": b.get("image_url"), "evidence_uri": evidence, "observed_at": doc["observed_at"]})
    for s in doc.get("sponsored") or []:
        if not s.get("brand"):
            continue
        ptype = "keyword" if s["page"].startswith("search:") else "other"
        rows.append({"platform": doc["platform"], "placement_type": ptype, "page": f"{s['page']}/sponsored_brand"[:120],
                     "position": 1, "advertiser": s["brand"], "title": f"sponsored brand: {s['brand']}",
                     "target_url": None, "image_url": None, "evidence_uri": evidence, "observed_at": doc["observed_at"]})
    return rows


def store_db(doc: dict, evidence: str | None = None, engine=None) -> dict:
    from app.config import DataOrigin
    from app.db import get_engine
    from app.ingestion.runner import ingest_rows
    rows = db_rows(doc, evidence)
    if not rows:
        return {"valid": 0, "rejected": 0, "duplicates": 0}
    return ingest_rows(engine or get_engine(), rows, dataset="media_placements", origin=DataOrigin.LIVE,
                       actor="placements_collect", source=f"public:{doc['platform']}:banners", platform=doc["platform"])


# ---------------------------------------------------------------- run
def save(day: str, doc: dict, raw: list | None = None) -> Path:
    d = SNAP_DIR / day
    d.mkdir(parents=True, exist_ok=True)
    out = d / f"placements-{doc['platform']}.json"
    out.write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    if raw:
        (d / "raw").mkdir(exist_ok=True)
        with gzip.open(d / "raw" / f"placements-{doc['platform']}.json.gz", "wt", encoding="utf-8") as g:
            json.dump(raw, g, ensure_ascii=False)
    return out


def run(day: str, platforms: list[str], samples: int = DEFAULT_SAMPLES, keep_raw: bool = False, db: bool = False,
        client=None, report: list | None = None) -> int:
    """`report`, when given, receives one outcome per platform (app.intelligence.run_health.outcome)."""
    from app.config import load_settings
    from app.intelligence import run_health as rh
    from app.connectors.http import PoliteHttpClient
    s = load_settings()
    client = client or PoliteHttpClient(s)
    guids = bs.load_guids()
    known = len(guids)
    failed = []
    for p in platforms:
        print(f"- {p} banners: ", end="", flush=True)
        http = _Http(client)
        at = datetime.now().astimezone().isoformat(timespec="seconds")
        try:
            if p == "okala":
                doc = collect_okala(http, at, samples, guids=guids)
            elif p == "digikala":
                doc = collect_digikala(http, at)
                doc["sponsored"] = sponsored_from_brands(SNAP_DIR / day)
            else:
                doc = collect_snappmarket(http, at)
        except Exception as e:                                   # noqa: BLE001 - reported, the others still run
            print(f"failed ({e})")
            failed.append(p)
            if report is not None:
                report.append(rh.outcome("banners", p, *rh.classify(e)))
            continue
        doc["observed_at"] = at
        doc["summary"] = summary(doc)
        out = save(day, doc, http.raw if keep_raw else None)
        sm = doc["summary"]
        if report is not None:
            brand_banners = [b for b in doc.get("banners") or [] if not b.get("house")]
            report.append(rh.outcome("banners", p, doc["status"] if doc["status"] != "ok" else "ok", doc.get("reason"),
                                     rows=len(doc.get("banners") or []), brand_banners=len(brand_banners),
                                     unknown_brand_banners=sum(1 for b in brand_banners if not b.get("advertiser"))))
        if doc["status"] != "ok":
            print(f"{doc['status']}: {doc.get('reason', '')[:120]} -> {out.relative_to(ROOT)}")
            continue
        print(f"{len(doc['banners'])} banners ({sm['house']} the shop's own), {len(sm['brands'])} brands, "
              f"Active {sm['own_banners']} -> {out.relative_to(ROOT)}")
        if db:
            res = store_db(doc, str(out.relative_to(ROOT)).replace("\\", "/"))
            print(f"  database: {res.get('valid', 0)} new rows, {res.get('duplicates', 0)} already stored, {res.get('rejected', 0)} rejected")
    if len(guids) > known:
        bs.save_guids(guids)
        print(f"learned {len(guids) - known} Okala advertiser id(s) -> market_checks/banner_brands.json")
    if failed:
        print(f"\nnot saved: {failed}")
    return 1 if failed else 0


def days() -> list[str]:
    return sorted((d.name for d in SNAP_DIR.glob("????-??-??") if list(d.glob("placements-*.json"))), reverse=True)


def load_day(day: str, base: Path | None = None) -> dict[str, dict]:
    d = (base or SNAP_DIR) / day
    out = {}
    for p in ORDER:
        f = d / f"placements-{p}.json"
        if f.exists():
            out[p] = json.loads(f.read_text(encoding="utf-8"))
    return out


def show(day: str | None) -> int:
    ds = days()
    if not ds:
        print("no banner collection yet: run  python -m app.connectors.placements_collect run")
        return 1
    day = day or ds[0]
    for p, doc in load_day(day).items():
        sm = doc.get("summary") or summary(doc)
        print(f"{day} {p}: {doc['status']}" + (f" ({doc.get('reason', '')[:100]})" if doc["status"] != "ok" else ""))
        for r in sm["brands"][:12]:
            print(f"  {r['brand']:<22} banners {r['banners']:>2}  A {r['A']} B {r['B']} C {r['C']}  carousel {r['carousel']}"
                  f"  share {r['share'] if r['share'] is not None else '-'}%")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="collect today's banners and save them")
    r.add_argument("--platform", nargs="+", choices=ORDER, default=ORDER)
    r.add_argument("--date", default=datetime.now().strftime("%Y-%m-%d"))
    r.add_argument("--samples", type=int, default=DEFAULT_SAMPLES, help="Okala: loads per page (banners B and C rotate)")
    r.add_argument("--raw", action="store_true", help="also keep the sites' answers (gzipped)")
    r.add_argument("--db", action="store_true", help="also store the banners in the database (table media_placements)")
    sh = sub.add_parser("show", help="print each brand's share of the banners")
    sh.add_argument("date", nargs="?")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if a.cmd == "run":
        if not 1 <= a.samples <= 10:
            ap.error("--samples must be between 1 and 10")
        return run(a.date, a.platform, a.samples, a.raw, a.db)
    return show(a.date)


if __name__ == "__main__":
    raise SystemExit(main())
