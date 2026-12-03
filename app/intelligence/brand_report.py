"""The manager's brand report: Active against the other brands, from the dated daily snapshots.

Reads market_checks/<date>/brands-<platform>.json (written by app.connectors.daily_collect, or by the
console version scripts/market_lib.js + market_runner.js) and answers four questions:

  1. who is on the shelf of each shop and how big is each brand (offers, shops, share),
  2. is Active cheaper or dearer per kilo / litre, and who discounts deeper and more often,
  3. where does Active appear when a shopper searches a keyword, and who is above it,
  4. what changed since the previous day.

Everything is computed from stored numbers; nothing here touches the network or the database, and the
graded demo does not read it. The sentences in `insights` come from fixed rules (below), not from a model.
"""

from __future__ import annotations

import json
from pathlib import Path

from app.intelligence import data_quality as dq
from app.intelligence.brand_market import FIELDS, KFIELDS, KIND_FA, OTHER, OWN, PFIELDS, kind_of

ROOT = Path(__file__).resolve().parents[2]
SNAP_DIR = ROOT / "market_checks"
PLATFORM_FA = {"okala": "اکالا", "snappmarket": "اسنپ‌مارکت", "digikala": "دیجی‌کالا"}
ORDER = ["okala", "snappmarket", "digikala"]
from app.intelligence.brand_market import KINDS  # noqa: E402

KIND_ORDER = ["all", *KINDS]
CORE = ("liquid", "powder")        # kinds that get a sentence about Active's rank even when nothing is wrong
MIN_UNITS = 3          # price per kilo / litre needs at least this many readable offers behind it
PLAUSIBLE = (50, 200)  # a price index outside this range is almost always a pack size read wrongly: shown, but flagged
SHOW = 10              # brands shown per table


# ---------------------------------------------------------------- reading
def days() -> list[str]:
    return sorted((d.name for d in SNAP_DIR.glob("????-??-??") if list(d.glob("brands-*.json"))), reverse=True)


def load_day(day: str, base: Path | None = None) -> dict[str, dict]:
    d = (base or SNAP_DIR) / day
    out = {}
    for p in ORDER:
        f = d / f"brands-{p}.json"
        if f.exists():
            out[p] = json.loads(f.read_text(encoding="utf-8"))
    return out


def _row(arr: list, fields: list[str]) -> dict:
    return dict(zip(fields, arr))


def _brands(block: dict, fields: list[str] = FIELDS) -> dict[str, dict]:
    return {name: _row(a, fields) for name, a in (block.get("brands") or {}).items()}


# ---------------------------------------------------------------- league table
def _pct(a, b):
    return None if not b else round(100 * a / b, 1)


def league(block: dict) -> dict:
    """Rows for one listing (all brands, or one kind): share, discount, price per kg/l and index against Active."""
    br = _brands(block)
    total = block.get("n") or sum(v["n"] for v in br.values())
    own = br.get(OWN)
    rows = []
    for name, v in br.items():
        known = v["in_n"] + v["out_n"]
        idx = None
        if own and own["unit_med"] and v["unit_med"] and own["unit_n"] >= MIN_UNITS and v["unit_n"] >= MIN_UNITS:
            idx = round(100 * v["unit_med"] / own["unit_med"])
        rows.append({
            "brand": name, "own": name == OWN, "offers": v["n"], "products": v["products"], "stores": v["stores"],
            "share": _pct(v["n"], total), "disc_share": _pct(v["disc"], v["n"]), "disc_pct": v["disc_pct"],
            "unit": v["unit_med"], "unit_n": v["unit_n"], "price_index": idx,
            "price_doubt": idx is not None and not PLAUSIBLE[0] <= idx <= PLAUSIBLE[1],
            "in_stock": _pct(v["in_n"], known) if known else None,
            "rank_med": v["rank_med"], "rank_best": v["rank_best"], "top10": v["top10"],
        })
    rows.sort(key=lambda r: -r["offers"])
    shown = rows[:SHOW]
    if own and not any(r["own"] for r in shown):
        shown.append(next(r for r in rows if r["own"]))
    for i, r in enumerate(rows, 1):
        r["place"] = i
    return {"offers": total, "brands_total": block.get("brands_total") or len(br), "rows": shown,
            "own_place": next((r["place"] for r in rows if r["own"]), None)}


def leagues(doc: dict) -> dict:
    cat = doc["scopes"]["category"]
    out = {"all": league(cat)}
    for k, b in (cat.get("kinds") or {}).items():
        out[k] = league(b)
    return out


# ---------------------------------------------------------------- keywords
def keywords(docs: dict[str, dict]) -> list[dict]:
    names = []
    for p in ORDER:
        for s in (docs.get(p) or {}).get("scopes", {}):
            if s.startswith("kw:") and s[3:] not in names:
                names.append(s[3:])
    out = []
    for k in names:
        per = {}
        for p in ORDER:
            sc = ((docs.get(p) or {}).get("scopes") or {}).get("kw:" + k)
            if not sc:
                continue
            br = _brands(sc, KFIELDS)
            own = br.get(OWN)
            top = sc.get("top") or []
            lead = top[0][1] if top else None
            above = sorted({t[1] for t in top if own and t[0] < own["rank_best"] and t[1] not in (OWN, OTHER)})
            per[p] = {"total": sc.get("total"), "looked_at": sc.get("n"), "own_first": own["rank_best"] if own else None,
                      "own_count": own["n"] if own else 0, "own_price": own["sale_med"] if own else None,
                      "leader": lead, "above": above, "top": top[:5], "sponsored": sc.get("sponsored")}
        out.append({"keyword": k, "platforms": per})
    return out


# ---------------------------------------------------------------- products
def products(docs: dict[str, dict]) -> dict:
    return {p: [_row(a, PFIELDS) for a in (docs[p].get("active_products") or [])] for p in ORDER if p in docs}


# ---------------------------------------------------------------- one line per product kind (all of Active's categories)
def overview(lg: dict[str, dict]) -> list[dict]:
    """For each product kind and platform: where Active stands among the brands and who leads."""
    out = []
    for kind in KINDS:
        per = {}
        for p in ORDER:
            L = (lg.get(p) or {}).get(kind)
            if not L or L["offers"] < 20:
                continue
            rows = sorted(L["rows"], key=lambda r: r["place"])
            own = next((r for r in rows if r["own"]), None)
            lead = next((r for r in rows if r["brand"] != OTHER), None)
            rivals = [r for r in rows if not r["own"] and r["brand"] != OTHER and r["offers"] >= 5
                      and r["price_index"] and not r["price_doubt"]]
            main = max(rivals, key=lambda r: r["offers"], default=None)
            per[p] = {"offers": L["offers"], "brands_total": L["brands_total"],
                      "place": own["place"] if own else None, "share": own["share"] if own else None,
                      "own_offers": own["offers"] if own else 0,
                      "leader": lead["brand"] if lead else None, "leader_share": lead["share"] if lead else None,
                      "rival": main["brand"] if main else None, "rival_index": main["price_index"] if main else None}
        if per and any(v["own_offers"] for v in per.values()):
            out.append({"kind": kind, "label": KIND_FA[kind], "platforms": per})
    return out


# ---------------------------------------------------------------- Active's own catalogue (active.ir) against the market
def catalog(base: Path | None = None) -> dict | None:
    """Latest saved copy of Active's official site: company facts and the product list."""
    files = sorted(((base or SNAP_DIR) / "active_site").glob("????-??-??.json"))
    if not files:
        return None
    return json.loads(files[-1].read_text(encoding="utf-8")) | {"day": files[-1].stem}


def coverage(lg: dict[str, dict], cat: dict | None) -> dict | None:
    """Per product kind: how many products Active lists officially, and how many distinct ones each site shows."""
    if not cat:
        return None
    off: dict[str, int] = {}
    for _id, name, _c in cat["products"]:
        k = kind_of(name)
        off[k] = off.get(k, 0) + 1
    rows = []
    for kind in [*KINDS, "stain", "other"]:
        per = {}
        for p in ORDER:
            L = (lg.get(p) or {}).get(kind)
            own = next((r for r in (L or {}).get("rows", []) if r["own"]), None)
            if L:
                per[p] = {"seen": own["products"] if own else 0, "offers": own["offers"] if own else 0}
        official = off.get(kind, 0)
        if official or any(v["seen"] for v in per.values()):
            rows.append({"kind": kind, "label": KIND_FA[kind], "official": official, "platforms": per,
                         "not_official": official == 0 and any(v["seen"] for v in per.values())})
    return {"day": cat.get("day"), "observed_at": cat.get("observed_at"), "products": len(cat["products"]),
            "company": cat["company"], "menu": cat["menu_categories"], "rows": rows}


# ---------------------------------------------------------------- sentences (fixed rules)
def _fa(n, d=0):
    return f"{n:,.{d}f}"


def insights(docs: dict[str, dict], lg: dict[str, dict], kw: list[dict]) -> list[dict]:
    out = []
    for p in ORDER:
        if p not in lg:
            continue
        name = PLATFORM_FA[p]
        for kind in KINDS:
            L = lg[p].get(kind)
            if not L or L["offers"] < 20:
                continue
            own = next((r for r in L["rows"] if r["own"]), None)
            if not own:
                if kind in CORE:
                    out.append({"tone": "info", "platform": p, "kind": kind,
                                "text": f"در {name} در بخش «{KIND_FA[kind]}» محصول اکتیو دیده نشد."})
                continue
            if kind in CORE:
                out.append({"tone": "info", "platform": p, "kind": kind,
                            "text": f"{name}، {KIND_FA[kind]}: اکتیو {_fa(own['share'], 1)}% از پیشنهادها را دارد و بین برندها "
                                    f"رتبه‌ی {own['place']} است."})
            real = [r for r in L["rows"] if not r["own"] and r["brand"] != OTHER and r["offers"] >= 5]
            rivals = [r for r in real if r["price_index"] and not r["price_doubt"]]
            if own["unit_n"] >= MIN_UNITS and rivals:
                top = max(rivals, key=lambda r: r["offers"])
                if top["price_index"] >= 105:
                    out.append({"tone": "good", "platform": p, "kind": kind,
                                "text": f"{name}، {KIND_FA[kind]}: قیمت هر کیلو یا لیتر {top['brand']} (پرتعدادترین رقیب) "
                                        f"{top['price_index'] - 100}% بیشتر از اکتیو است."})
                elif top["price_index"] <= 95:
                    out.append({"tone": "warn", "platform": p, "kind": kind,
                                "text": f"{name}، {KIND_FA[kind]}: قیمت هر کیلو یا لیتر {top['brand']} (پرتعدادترین رقیب) "
                                        f"{100 - top['price_index']}% کمتر از اکتیو است."})
            deeper = [r for r in real if own["disc_pct"] is not None and r["disc_pct"] and r["disc_share"] is not None
                      and r["disc_share"] >= 30 and r["disc_pct"] > own["disc_pct"] + 3]
            if deeper:
                r = max(deeper, key=lambda r: r["offers"])
                out.append({"tone": "warn", "platform": p, "kind": kind,
                            "text": f"{name}، {KIND_FA[kind]}: {r['brand']} در {_fa(r['disc_share'])}% از پیشنهادهایش تخفیف می‌دهد "
                                    f"(میانه‌ی {_fa(r['disc_pct'], 1)}%)؛ اکتیو {_fa(own['disc_share'] or 0)}% با میانه‌ی "
                                    f"{_fa(own['disc_pct'] or 0, 1)}%."})
            if own["in_stock"] is not None and own["in_stock"] < 95:
                out.append({"tone": "warn", "platform": p, "kind": kind,
                            "text": f"{name}، {KIND_FA[kind]}: فقط {_fa(own['in_stock'])}% پیشنهادهای اکتیو موجود است."})
    cat = ((docs.get("okala") or {}).get("scopes") or {}).get("category")
    if cat and cat.get("stores"):
        b = _brands(cat)
        own, top = b.get(OWN), max((v for n, v in b.items() if n not in (OWN, OTHER)), key=lambda v: v["stores"], default=None)
        if own:
            tone = "warn" if own["stores"] < 0.8 * cat["stores"] else "info"
            out.append({"tone": tone, "platform": "okala", "kind": None,
                        "text": f"اکالا: اکتیو در {own['stores']} از {cat['stores']} فروشگاه نزدیک این نقطه موجود است"
                                + (f" (پرتعدادترین رقیب در {top['stores']} فروشگاه)." if top else ".")})
    for k in kw:
        for p, v in k["platforms"].items():
            name = PLATFORM_FA[p]
            if v["own_first"] is None:
                out.append({"tone": "warn", "platform": p, "kind": None,
                            "text": f"{name}، جست‌وجوی «{k['keyword']}»: در {v['looked_at']} نتیجه‌ی اول اکتیو نیست."})
            elif v["own_first"] > 10 and v["leader"] != OWN:
                out.append({"tone": "warn", "platform": p, "kind": None,
                            "text": f"{name}، جست‌وجوی «{k['keyword']}»: اولین اکتیو در جایگاه {v['own_first']} است "
                                    f"({'، '.join(v['above'][:3]) or v['leader']} بالاترند)."})
    for p in ORDER:
        sp = ((docs.get(p) or {}).get("scopes", {}).get("category") or {}).get("sponsored")
        if sp:
            out.append({"tone": "info", "platform": p, "kind": None,
                        "text": f"{PLATFORM_FA[p]}: جایگاه تبلیغاتی دسته‌ی شوینده‌ی لباس امروز برای «{sp}» است."})
    order = {"warn": 0, "good": 1, "info": 2}
    out.sort(key=lambda i: order[i["tone"]])
    return out


# ---------------------------------------------------------------- change since the previous day
def changes(cur: dict[str, dict], prev: dict[str, dict]) -> list[dict]:
    rows = []
    for p in ORDER:
        if p not in cur or p not in prev:
            continue
        for kind, label in (("all", "همه"), *((k, KIND_FA[k]) for k in KINDS)):
            a, b = leagues(cur[p]).get(kind), leagues(prev[p]).get(kind)
            if not a or not b:
                continue
            ra = next((r for r in a["rows"] if r["own"]), None)
            rb = next((r for r in b["rows"] if r["own"]), None)
            if not ra or not rb:
                continue
            rows.append({"platform": p, "kind": kind, "label": label,
                         "share": [rb["share"], ra["share"]], "disc_share": [rb["disc_share"], ra["disc_share"]],
                         "unit": [rb["unit"], ra["unit"]], "rank_med": [rb["rank_med"], ra["rank_med"]],
                         "place": [b["own_place"], a["own_place"]]})
    return rows


# ---------------------------------------------------------------- how far each sentence can be trusted
def add_caution(ins: list[dict], q: dict) -> list[dict]:
    """Beside every sentence of a shop whose data is weak, say so (the sentence itself is not changed)."""
    plats = {p["platform"]: p for p in q["platforms"]}
    for i in ins:
        p = plats.get(i.get("platform"))
        msgs = []
        if p and p["level"] == "low":
            msgs.append("اعتماد به داده‌ی این فروشگاه امروز پایین است؛ برای تصمیم از آن استفاده نکنید.")
        elif p and p["level"] == "medium":
            msgs.append("اعتماد به داده‌ی این فروشگاه امروز متوسط است.")
        flag = (p or {}).get("kind_flags", {}).get(i.get("kind"))
        if flag:
            msgs.append(f"برند {flag['unknown']}٪ از پیشنهادهای این بخش نامشخص است؛ سهم برندها کمتر از واقعیت است.")
        i["caution"] = " ".join(msgs) or None
    return ins


# ---------------------------------------------------------------- the report
def report(day: str, base: Path | None = None) -> dict:
    docs = load_day(day, base)
    if not docs:
        raise FileNotFoundError(day)
    lg = {p: leagues(d) for p, d in docs.items()}
    kw = keywords(docs)
    all_days = sorted(d.name for d in (base or SNAP_DIR).glob("????-??-??") if list(d.glob("brands-*.json")))
    prev_day = next((d for d in reversed(all_days) if d < day), None)
    prev_docs = load_day(prev_day, base) if prev_day else None
    q = dq.quality(day, docs, prev_docs, newest=day == all_days[-1], config=dq.load_config(base or SNAP_DIR))
    return {
        "date": day, "own": OWN, "days": list(reversed(all_days)), "previous": prev_day,
        "platforms": [{"platform": p, "label": PLATFORM_FA[p], "observed_at": docs[p].get("observed_at"),
                       "offers": docs[p]["scopes"]["category"]["n"], "listing_total": docs[p]["scopes"]["category"].get("total"),
                       "brands_total": docs[p]["scopes"]["category"].get("brands_total"),
                       "slug": docs[p]["scopes"]["category"].get("slug"), "location": docs[p].get("location"),
                       "suggestions": docs[p].get("suggestions"), "sponsored": docs[p]["scopes"]["category"].get("sponsored"),
                       "sources": [{"name": x[0], "offers": x[1], "total": x[2] if len(x) > 2 else None}
                                   for x in docs[p]["scopes"]["category"].get("sources") or []]}
                      for p in ORDER if p in docs],
        "kinds": [{"key": k, "label": "همه" if k == "all" else KIND_FA[k]} for k in KIND_ORDER],
        "league": lg, "overview": overview(lg), "catalog": coverage(lg, catalog(base)), "keywords": kw, "products": products(docs), "insights": add_caution(insights(docs, lg, kw), q),
        "quality": q,
        "changes": changes(docs, prev_docs) if prev_docs else [],
        "stores": (docs.get("okala") or {}).get("stores"),
        "stores_before": ((prev_docs or {}).get("okala") or {}).get("stores"),
    }
