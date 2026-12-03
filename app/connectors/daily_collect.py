"""Daily brand collection: Active and the other brands on Okala, Snapp Market and Digikala, saved as dated files.

    python -m app.connectors.daily_collect run                       # all three platforms, today's date
    python -m app.connectors.daily_collect run --platform digikala   # one platform
    python -m app.connectors.daily_collect show                      # print the brand report of the latest day
    python -m app.connectors.daily_collect show 2026-12-02
    run_daily.bat                                                    # Windows: the same, from the project folder

One run writes market_checks/<date>/brands-<platform>.json (numbers per brand, per product kind and per
search keyword; see app/intelligence/brand_market.py for what is counted), keywords-<platform>.json (every
result of every search word, rank by rank, and the words the search box suggests; Snapp Market and Digikala)
and, with --raw, the sites' answers gzipped next to it. With --db the ranks also go to the keyword_rankings table.
The questions asked are fixed in market_checks/daily.json, so each day can be compared with the day before.
The panel pages «وضعیت برند و بازار» and «بنرها و کلمات جست‌وجو» read these files.

This is a manual tool, like market_check and market_snapshot: it uses the same polite client (anonymous, no
login, no cookies, robots.txt, at least 5 s between requests to one site, back-off) and is never called by
the app or by the graded demo, which keeps using simulated data only. One platform takes about 1-3 minutes.
A platform that fails (blocked, changed answer) is reported and skipped; the others are still saved.
"""

from __future__ import annotations

import argparse
import gzip
import json
import sys
from dataclasses import replace
from datetime import datetime
from pathlib import Path

from app.intelligence import brand_market as bm
from app.intelligence import search_watch as sw

ROOT = Path(__file__).resolve().parents[2]
SNAP_DIR = ROOT / "market_checks"
CONFIG = SNAP_DIR / "daily.json"
ORDER = ["okala", "snappmarket", "digikala"]


def load_config(path: Path | None = None) -> dict:
    return json.loads((path or CONFIG).read_text(encoding="utf-8"))


# ---------------------------------------------------------------- one platform
def default_base_url(platform: str) -> str:
    """The public address each shop's own pages call; used when <P>_PUBLIC_BASE_URL is not set in .env."""
    from app.connectors import digikala_public, okala_public, snappmarket_public
    mods = {"digikala": digikala_public, "okala": okala_public, "snappmarket": snappmarket_public}
    return mods[platform].DEFAULT_BASE_URL if platform in mods else ""


class _Fetcher:
    """connector.fetch() with the platform switched on for this run only, and every raw answer remembered."""

    def __init__(self, platform: str, settings):
        from app.connectors.platforms import get_connector
        ps = replace(settings.platforms[platform], public_collection_enabled=True,
                     public_base_url=settings.platforms[platform].public_base_url or default_base_url(platform))
        self.s = replace(settings, platforms={**settings.platforms, platform: ps})
        self.platform, self.connector, self.ps = platform, get_connector(platform, self.s), ps
        self.raw: list[dict] = []

    def records(self, **params) -> list[dict]:
        from app.connectors.base import Capability
        res = self.connector.fetch(Capability.SEARCH_RESULTS, **params)
        if res.status.value != "AVAILABLE":
            from app.connectors.http import CollectionError
            # the daily run uses the public pages only, so report why they are not usable (not the optional API)
            reason = next((m.reason for m in self.connector.method_statuses(Capability.SEARCH_RESULTS)
                           if m.method == "public_web"), res.reason)
            raise CollectionError(res.status.value, f"{self.platform} {params}: {reason}")
        self.raw.extend(res.raw if isinstance(res.raw, list) else [res.raw])
        return res.records

    def get_text(self, url: str) -> str:
        from app.connectors.http import PoliteHttpClient
        r = PoliteHttpClient(self.s).get(url)
        self.raw.append({"url": url, "status_code": r.status_code, "body": r.text})
        return r.text


def _ctx_total(part):
    return part[0].get("total_items") if part else None


def collect_okala(f: _Fetcher, cfg: dict, kws: list[str]) -> dict:
    """Every listed category page is one request; all offers are pooled and sorted into product kinds by title."""
    c = cfg["okala"]
    recs, src, loc = [], [], None
    for slug in c["categories"]:
        part = f.records(category=slug, pages=1)
        loc = loc or ([part[0]["location"]["lat"], part[0]["location"]["lon"]] if part else None)
        o = bm.offers_from_records("okala", part)
        src.append([slug, len(o)])
        recs += part
    offers = bm.offers_from_records("okala", recs)
    return {"platform": "okala", "location": loc,
            "scopes": {"category": bm.scope(offers, {"slug": ",".join(c["categories"]), "sources": src})},
            "active_products": bm.active_rows(offers)[:45], "evidence": bm.evidence(offers),
            "stores": bm.store_view(offers, store_meta(recs))}


def store_meta(recs: list[dict]) -> dict[str, dict]:
    """Name, distance, rating and list position of every Okala store, from its records."""
    out = {}
    for r in recs:
        sid = r.get("store_id")
        if sid and sid not in out:
            out[sid] = {"name": r.get("store_name"), "distance_km": r.get("store_distance_km"), "rate": r.get("store_rate"),
                        "position": r.get("store_position")}
    return out


def collect_snapp(f: _Fetcher, cfg: dict, kws: list[str]) -> dict:
    from app.connectors import snappmarket_public as sm
    c = cfg["snappmarket"]
    offers, src = [], []
    for sub, pages in c["sub_categories"]:
        recs, page, total = [], 0, None
        while page < pages:
            take = min(5, pages - page)
            part = f.records(category=c["category"], sub_category=sub, page=page, pages=take, size=50)
            recs += part
            total = _ctx_total(part) or total
            page += take
            if len(part) < take * 50:
                break
        src.append([sub, len(recs), total])
        offers += bm.offers_from_records("snappmarket", recs)
    for q in c["search"]:                                       # personal care has no category page we know of: search results
        part = f.records(q=q, pages=c["search_pages"], size=10)
        src.append(["search:" + q, len(part), _ctx_total(part)])
        offers += bm.offers_from_records("snappmarket", part)
    scopes = {"category": bm.scope(offers, {"slug": ",".join(x[0] for x in c["sub_categories"]), "sources": src})}
    entries = {}
    for q in kws:
        part = f.records(q=q, pages=c["keyword_pages"], size=10)
        kw = bm.offers_from_records("snappmarket", part)
        scopes["kw:" + q] = bm.kw_scope(kw, {"total": _ctx_total(part)})
        entries[q] = sw.keyword_entry("snappmarket", part, total=_ctx_total(part), url=f"{sm.WEB_BASE_URL}/search?query={q}")
    sugg = []
    for q in c["suggest"]:
        sugg.append({"q": q, "words": sm.parse_suggestions(f.get_text(sm.suggest_url(f.ps.public_base_url or sm.DEFAULT_BASE_URL, q)))})
    return {"platform": "snappmarket", "location": [sm.DEFAULT_LAT, sm.DEFAULT_LON], "scopes": scopes,
            "active_products": bm.active_rows(offers)[:45], "suggestions": sugg, "evidence": bm.evidence(offers),
            "keyword_doc": sw.keyword_doc("snappmarket", "", entries, sugg, [sm.DEFAULT_LAT, sm.DEFAULT_LON])}


def dk_pages(f, pages: int, **params) -> list[dict]:
    """Digikala serves at most MAX_PAGES pages per request, so a longer listing is asked for in chunks."""
    from app.connectors.digikala_public import MAX_PAGES
    out, page = [], 1
    while page <= pages:
        n = min(MAX_PAGES, pages - page + 1)
        out += f.records(page=page, pages=n, **params)
        page += n
    return out


def collect_digikala(f: _Fetcher, cfg: dict, kws: list[str]) -> dict:
    c = cfg["digikala"]
    offers, src, spons = [], [], {}
    for slug, pages in c["categories"]:
        part = dk_pages(f, pages, category=slug)
        src.append([slug, len(part), _ctx_total(part)])
        sp = next((r["sponsored_brand"] for r in part if r.get("sponsored_brand")), None)
        if sp:
            spons[slug] = sp
        offers += bm.offers_from_records("digikala", part)
    scopes = {"category": bm.scope(offers, {"slug": ",".join(x[0] for x in c["categories"]), "sources": src,
                                            "sponsored": spons.get("clothes-detergents"), "sponsored_by_category": spons})}
    entries = {}
    for q in kws:
        part = dk_pages(f, c["keyword_pages"], q=q)
        kw = bm.offers_from_records("digikala", part)
        sponsored = next((r["sponsored_brand"] for r in part if r.get("sponsored_brand")), None)
        scopes["kw:" + q] = bm.kw_scope(kw, {"total": _ctx_total(part), "sponsored": sponsored})
        entries[q] = sw.keyword_entry("digikala", part, total=_ctx_total(part), sponsored=sponsored,
                                      url=f"https://www.digikala.com/search/?q={q}")
    sugg = []
    for q in c.get("suggest", []):                     # what the search box suggests while a shopper types
        from app.connectors import banner_sources as bs
        try:
            sugg.append({"q": q, "words": bs.dk_suggestions(f.get_text(bs.dk_autocomplete_url(q, f.ps.public_base_url or bs.DK_BASE)))})
        except Exception as e:                         # noqa: BLE001 - suggestions are a bonus; the brand numbers still count
            print(f"(suggestions for {q!r} skipped: {e}) ", end="")
    return {"platform": "digikala", "location": None, "scopes": scopes, "active_products": bm.active_rows(offers)[:45],
            "suggestions": sugg, "evidence": bm.evidence(offers), "keyword_doc": sw.keyword_doc("digikala", "", entries, sugg)}


COLLECT = {"okala": collect_okala, "snappmarket": collect_snapp, "digikala": collect_digikala}


# ---------------------------------------------------------------- run
def save(day: str, doc: dict, raw: list | None = None) -> Path:
    d = SNAP_DIR / day
    d.mkdir(parents=True, exist_ok=True)
    doc = dict(doc)
    evidence = doc.pop("evidence", None)             # the brand list is learned from it: kept in its own file
    if evidence:
        (d / f"evidence-{doc['platform']}.json").write_text(json.dumps(evidence, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    kwdoc = doc.pop("keyword_doc", None)             # every result of every search word, rank by rank
    if kwdoc:
        kwdoc = {**kwdoc, "observed_at": doc.get("observed_at")}
        (d / f"keywords-{doc['platform']}.json").write_text(json.dumps(kwdoc, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    out = d / f"brands-{doc['platform']}.json"
    out.write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    if raw:
        (d / "raw").mkdir(exist_ok=True)
        with gzip.open(d / "raw" / f"brands-{doc['platform']}.json.gz", "wt", encoding="utf-8") as g:
            json.dump(raw, g, ensure_ascii=False)
    return out


def run(day: str, platforms: list[str], keep_raw: bool, config: Path | None = None, db: bool = False,
        report: list | None = None) -> int:
    """`report`, when given, receives one outcome per platform (app.intelligence.run_health.outcome)."""
    from app.config import load_settings
    from app.intelligence import run_health as rh
    cfg = load_config(config)
    kws = cfg["keywords"]
    s = load_settings()
    failed = []
    for p in platforms:
        print(f"- {p}: ", end="", flush=True)
        f = _Fetcher(p, s)
        try:
            doc = COLLECT[p](f, cfg, kws)
        except Exception as e:                                   # noqa: BLE001 - reported, the other platforms still run
            print(f"failed ({e})")
            failed.append(p)
            if report is not None:
                report.append(rh.outcome("brands", p, *rh.classify(e)))
            continue
        doc["observed_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
        doc["fields"], doc["product_fields"] = bm.FIELDS, bm.PFIELDS
        kwdoc = doc.get("keyword_doc")
        out = save(day, doc, f.raw if keep_raw else None)
        c = doc["scopes"]["category"]
        print(f"{c['n']} offers, {c['brands_total']} brands, {len(doc['scopes']) - 1} keywords -> {out.relative_to(ROOT)}")
        if report is not None:
            report.append(rh.outcome("brands", p, rows=c["n"], keywords=len((kwdoc or {}).get("keywords") or {})))
        if db and kwdoc and kwdoc.get("keywords"):
            res = sw.store_db({**kwdoc, "observed_at": doc["observed_at"]})
            print(f"  database (keyword ranks): {res.get('valid', 0)} new rows, {res.get('duplicates', 0)} already stored, {res.get('rejected', 0)} rejected")
    if failed:
        print(f"\nnot saved: {failed}")
    return 1 if failed else 0


def show(day: str | None) -> int:
    from app.intelligence import brand_report as br
    days = br.days()
    if not days:
        print("no brand snapshot yet: run  python -m app.connectors.daily_collect run")
        return 1
    day = day or days[0]
    rep = br.report(day)
    print(f"brand report {day} (previous: {rep['previous']})")
    q = rep["quality"]
    print(f"data quality: {q['level']} " + " ".join(f"{p['platform']}={p['level']}" for p in q["platforms"]))
    for p in q["platforms"]:
        for c in p["checks"]:
            if c["level"] in ("warn", "bad"):
                print(f"  [{c['level']}] {p['platform']}: {c['text']}")
    print()
    for i in rep["insights"]:
        print(f"[{i['tone']}] {i['text']}" + (f"  ({i['caution']})" if i.get("caution") else ""))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="collect today's numbers and save them")
    r.add_argument("--platform", nargs="+", choices=ORDER, default=ORDER)
    r.add_argument("--date", default=datetime.now().strftime("%Y-%m-%d"))
    r.add_argument("--raw", action="store_true", help="also keep the sites' answers (gzipped; Digikala is about 1 MB a day)")
    r.add_argument("--db", action="store_true", help="also store every search result rank in the database (table keyword_rankings)")
    sh = sub.add_parser("show", help="print the sentences of the brand report")
    sh.add_argument("date", nargs="?")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    return run(a.date, a.platform, a.raw, db=a.db) if a.cmd == "run" else show(a.date)


if __name__ == "__main__":
    raise SystemExit(main())
