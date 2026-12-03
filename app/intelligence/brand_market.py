"""Brand view of the public market: one small "offer" per product listing, grouped by brand.

Takes what the collectors read from Okala, Snapp Market and Digikala (the normalised records of
app/connectors/*_public.py) and turns them into numbers that can be compared brand against brand:
how many offers, how many shops, how deep the discounts are, what a kilo or litre costs, how often it is
in stock and where it shows up on the shelf or in a search.

These are the SAME rules as scripts/market_lib.js (the console version used on days the Python collector
cannot run). tests/test_v2_brand_market.py runs both on the same saved answers and requires equal numbers,
so a change here must be made there too.

Nothing in this module touches the network or the database; it is not used by the graded demo.
"""

from __future__ import annotations

import json
import math
import re
import statistics
from collections import Counter
from pathlib import Path
from typing import Iterable

OWN = "اکتیو"
OTHER = "سایر/نامشخص"

# canonical name -> aliases (whole words after norm()). The brand FIELD a site sends always wins over this list.
BRANDS: list[tuple[str, list[str]]] = [
    ("اکتیو", ["اکتیو", "active"]),
    ("پرسیل", ["پرسیل", "persil"]), ("امو", ["امو", "emo"]), ("سافتلن", ["سافتلن", "softlan"]),
    ("تست", ["تست", "test"]), ("کامفورت", ["کامفورت", "comfort"]), ("تاژ", ["تاژ", "taj"]),
    ("آریل", ["آریل", "ariel"]), ("سپید", ["سپید"]), ("فیروز", ["فیروز"]),
    ("مای بیبی", ["مای بیبی"]), ("پینو بیبی", ["پینو بیبی"]), ("بوژنه", ["بوژنه"]),
    ("گلرنگ", ["گلرنگ"]), ("بینگو", ["بینگو"]), ("هوم پلاس", ["هوم پلاس"]),
    ("برف", ["سوپر برف", "برف"]), ("استونیش", ["استونیش"]), ("رافونه", ["رافونه"]),
    ("گلنار", ["گلنار"]), ("کالگون", ["کالگون"]), ("پورکس", ["پورکس", "purex"]),
    ("ورنل", ["ورنل", "vernel"]), ("دامستوس", ["دامستوس", "دومستوس"]), ("هوم کر", ["هوم کر"]),
    ("پریل", ["پریل"]), ("ژاول", ["ژاول"]), ("سان کلین", ["سان کلین"]), ("ایزی", ["ایزی"]),
    ("ونیش", ["ونیش", "vanish"]), ("یوموش", ["یوموش"]), ("لنور", ["لنور", "lenor"]),
    ("نویتکس", ["نویتکس"]), ("دورتو", ["دورتو"]), ("دوسی", ["دوسی"]), ("بابلینی", ["بابلینی"]),
    ("جانسون", ["جانسون"]),
    ("فینیش", ["فینیش", "finish"]), ("فیری", ["فیری", "fairy"]), ("لوفانته", ["لوفانته"]), ("تاو پاک", ["تاو پاک", "تاوپاک"]),
    ("فست دراپ", ["فست دراپ"]), ("کلارو", ["کلارو"]), ("خاکستر", ["خاکستر"]), ("تمنا", ["تمنا"]),
    ("سیف", ["سیف"]), ("من", ["من"]), ("صاف", ["صاف"]), ("کاسپین", ["کاسپین"]), ("پور چوز", ["پور چوز", "پورچوز"]),
    ("الترا کلین راشا", ["الترا کلین راشا"]), ("آسور", ["آسور"]), ("وایتکس", ["وایتکس"]), ("اسپروکس", ["اسپروکس"]),
    ("درماکلین", ["درماکلین"]), ("هندولوژی", ["هندولوژی"]), ("باما", ["باما", "bama"]), ("اوک شاین", ["اوک شاین"]),
    ("اوه", ["اوه"]), ("شون", ["شون"]), ("داو", ["داو", "dove"]), ("لوکس", ["لوکس", "lux"]), ("پرژک", ["پرژک"]),
    ("کلییر", ["کلییر", "clear"]), ("مای", ["مای"]), ("بیول", ["بیول"]), ("صحت", ["صحت"]), ("فولیکا", ["فولیکا"]),
    ("مورینگا امو", ["مورینگا امو"]), ("ویتاپلکس", ["ویتاپلکس"]), ("ماکسیمیلیان", ["ماکسیمیلیان"]),
    ("بیوکسین", ["بیوکسین"]), ("پرایم", ["پرایم"]), ("سینره", ["سینره"]), ("سریتا", ["سریتا"]), ("لپیور", ["لپیور"]),
    ("هیدرودرم", ["هیدرودرم"]), ("دیپ سنس", ["دیپ سنس"]), ("ایروکس", ["ایروکس"]), ("بیبی لند", ["بیبی لند"]),
    ("سیوند", ["سیوند"]), ("لاوسی", ["لاوسی"]), ("الوینا", ["الوینا"]), ("نیوآ", ["نیوآ", "نیوا", "nivea"]),
    ("رکسونا", ["رکسونا"]), ("لافارر", ["لافارر"]), ("پاپیا", ["پاپیا"]), ("فول تایم", ["فول تایم"]), ("تنو", ["تنو"]),
    ("کیولین", ["کیولین"]), ("چشمک", ["چشمک"]), ("دافی", ["دافی"]), ("بیوتی سکرت", ["بیوتی سکرت"]),
    ("کوپاکلین", ["کوپاکلین"]), ("بی تا", ["بی تا"]), ("دنیم", ["دنیم"]), ("مانا", ["مانا"]), ("مالوچسکا", ["مالوچسکا"]),
    ("لروکس", ["لروکس"]), ("لطیفه", ["لطیفه"]), ("رخشا", ["رخشا"]), ("سانلایت", ["سانلایت"]),
]
MISC = {"متفرقه", "سایر", "نامشخص", "بدون برند", "other", ""}
KINDS = ["liquid", "liquid_baby", "powder", "softener", "pods", "dish", "hand_wash", "surface", "toilet",
         "body_shampoo", "hair_shampoo", "baby_shampoo", "tissue", "hair_conditioner", "sanitiser", "soap"]
KIND_FA = {"liquid": "مایع لباسشویی", "liquid_baby": "مایع لباسشویی کودک", "powder": "پودر لباسشویی",
           "softener": "نرم‌کننده لباس", "pods": "قرص و کپسول لباسشویی", "stain": "لکه‌بر",
           "dish": "شوینده‌ی ظرف", "hand_wash": "مایع و فوم دستشویی", "surface": "پاک‌کننده‌ی سطوح و شیشه",
           "toilet": "جرم‌گیر، سفیدکننده و توالت", "body_shampoo": "شامپو بدن", "hair_shampoo": "شامپو مو",
           "baby_shampoo": "شامپو کودک", "tissue": "دستمال کاغذی", "hair_conditioner": "نرم‌کننده‌ی مو",
           "sanitiser": "ضدعفونی‌کننده", "soap": "صابون", "other": "سایر"}
FIELDS = ["n", "products", "stores", "disc", "disc_pct", "sale_med", "unit_med", "unit_n", "in_n", "out_n",
          "rank_best", "rank_med", "top10"]
PFIELDS = ["title", "n", "stores", "sale_min", "sale_med", "sale_max", "disc", "unit", "in_n", "out_n", "rank_best"]
KFIELDS = ["n", "rank_best", "rank_med", "sale_med", "unit_med", "disc"]

_DIGITS = {c: str(i) for i, c in enumerate("۰۱۲۳۴۵۶۷۸۹")} | {c: str(i) for i, c in enumerate("٠١٢٣٤٥٦٧٨٩")}


def norm(s) -> str:
    s = "" if s is None else str(s)
    s = "".join(_DIGITS.get(c, c) for c in s)
    s = s.replace("٫", ".").replace("،", ",").replace("٬", ",").replace("ي", "ی").replace("ك", "ک")
    s = re.sub("[‌‏‎]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _build_alias() -> list:
    return sorted(((c, " " + norm(a).lower() + " ") for c, al in BRANDS for a in al), key=lambda x: -len(x[1]))


_ALIAS = _build_alias()

# The brand list can grow without touching the code: market_checks/brand_lexicon.json (see app/intelligence/brand_lexicon.py).
# Same entries are given to the console version with MK.addLexicon(...).
LEXICON_FILE = Path(__file__).resolve().parents[2] / "market_checks" / "brand_lexicon.json"


def add_lexicon(entries) -> int:
    """Add [[brand, [aliases...], origin?], ...]; a brand that is already known only gets its new aliases. Returns how many aliases were new."""
    global _ALIAS
    known = {c: al for c, al in BRANDS}
    added = 0
    for e in entries:
        c, al = e[0], list(e[1])
        have = {norm(a).lower() for a in known.get(c, [])}
        new = [a for a in al if norm(a).lower() not in have]
        if not new:
            continue
        added += len(new)
        if c in known:
            known[c].extend(new)
        else:
            known[c] = list(new)
            BRANDS.append((c, known[c]))
    _ALIAS = _build_alias()
    return added


def load_lexicon(path: Path | None = None) -> int:
    f = path or LEXICON_FILE
    if not f.exists():
        return 0
    return add_lexicon(json.loads(f.read_text(encoding="utf-8")).get("brands") or [])


def brand_of(field, title) -> str:
    """The site's own brand field if it has one, else the brand named in the title."""
    f = re.sub(r"^[0-9]+\s+", "", norm(field))
    if f and f not in MISC:
        probe = " " + f.lower() + " "
        for c, a in _ALIAS:
            if probe == a:
                return c
        return f
    t = " " + norm(title).lower() + " "
    hits = [c for c, a in _ALIAS if a in t]
    others = [c for c in hits if c != OWN]
    if others:                                   # "اکتیو امو" is Emo's product: another brand's name beats "active"
        return others[0]
    return OWN if hits else OTHER


_SIZE = re.compile(r"([0-9]+(?:\.[0-9]+)?)\s*(کیلوگرمی|کیلوگرم|کیلویی|کیلو|گرمی|گرم|لیتری|لیتر|میلی ?لیتری|میلی ?لیتر|ml|cc|kg|g)(?![a-zا-ی])")
_PACK1 = re.compile(r"بسته\s*([0-9]+)\s*ع+د+ی")        # «ععدی» is a typing slip seen on Digikala
_PACK2 = re.compile(r"([0-9]+)\s*(?:ع+د+ی|تایی)")


def parse_size(title) -> tuple[float, int] | None:
    """(kg or litre, pack count) from a title, or None."""
    t = norm(title).lower()
    m = _SIZE.search(t)
    if not m:
        return None
    v, u = float(m.group(1)), m.group(2)
    if re.match(r"^(کیلو|kg)", u):
        amt = v
    elif re.match(r"^(میلی|ml|cc)", u):
        amt = v / 1000
    elif u.startswith("لیتر"):
        amt = v
    else:
        amt = v / 1000
    if not amt > 0 or amt > 50:
        return None
    p = _PACK1.search(t) or _PACK2.search(t)
    pack = max(1, min(int(p.group(1)), 24)) if p else 1
    return amt, pack


def unit_price(sale, title) -> float | None:
    s = parse_size(title)
    return sale / (s[0] * s[1]) if s and sale and sale > 0 else None


# Things the shops put on the same shelf that are not detergents: they have no league, whatever words they share with one
# («اسپری سوسک‌کش» is not a surface cleaner, «پد ظرفشویی» is not a dish liquid, «دستمال میکروفایبر» is not tissue paper).
_NOT_DETERGENT = re.compile(
    r"حشره ?کش|سوسک ?کش|مورچه|پشه ?کش|عنکبوت ?کش|بید ?کش|ضد ?بید|نفتالین|موش ?کش"
    r"|خوشبو ?کننده (?:هوا|خودرو|ماشین|کمد|عروسکی|کارتی|لباس)(?!.*نرم ?کننده)|یدک خوشبو|ژل خوشبو|محلول خوشبو|بوگیر|(?:^| )عود(?: |$)|چوبین عود"
    r"|(?:^| )(?:پد|سیم|اسکاچ|ابر|اسفنج|لیف|فرچه|دستکش)(?: |$)|ابر و سیم|شیشه ?شوی دسته|(?:^| )جارو(?: |$)"
    r"|میکرو ?فایبر|دستمال (?:جادویی|مرطوب|نظافت|آبگیری|نانو|محافظ رنگ|جذب رنگ)|colour catcher"
)


def kind_of(title) -> str:
    """What kind of product a title is: comparisons only make sense inside one kind."""
    t = norm(title)
    if _NOT_DETERGENT.search(t.lower()):
        return "other"
    if re.search(r"ظرف ?شویی|شوینده ظروف", t):
        return "dish"
    if "شامپو" in t:
        if re.search(r"فرش|موکت|مبل|خودرو|ماشین", t):
            return "surface"
        if re.search(r"کودک|نوزاد|بچه|بیبی|baby", t, re.I):
            return "baby_shampoo"
        return "body_shampoo" if re.search(r"شامپو بدن|شامپو صورت|صورت و بدن|ژل دوش|حمام|body", t, re.I) else "hair_shampoo"
    if "دستمال" in t:
        return "tissue"
    if re.search(r"دست ?شویی|صابون مایع|فوم دست", t):
        return "hand_wash"
    if re.search(r"ضد ?عفونی ?کننده (?:فوری )?دست|ژل ضد ?عفونی|(?:اسپری|محلول) ضد ?عفونی ?کننده دست", t):
        return "sanitiser"
    if re.search(r"کاندیشنر|conditioner", t, re.I) or (re.search(r"نرم ?کننده", t) and re.search(r"(?:^| )(?:مو|موی|موها|موهای)(?: |$)", t)):
        return "hair_conditioner"
    if re.search(r"نرم ?کننده|(?:خوشبو ?کننده|گرانول خوشبو).*(?:لباس|حوله|پارچه|رخت)", t) and not re.search(r"حاوی نرم ?کننده", t):
        return "softener"                            # «مایع لباسشویی حاوی نرم‌کننده» is still a laundry liquid
    if re.search(r"لکه ?بر", t):
        return "stain"
    if re.search(r"کپسول|قرص|(?:^| )پاد(?: |$)|ژل کپسول", t):
        return "pods"
    if "پودر" in t:
        return "powder"
    if "مایع" in t and re.search(r"لباس ?شویی|ماشینی|(?:تیره|رنگین|مشکی|مشکین) ?شوی", t):
        return "liquid_baby" if re.search(r"کودک|نوزاد|بیبی|baby", t, re.I) else "liquid"
    if re.search(r"صابون(?!ی)", t):
        return "soap"                                # bar soap («صابون مایع» is caught above as hand_wash; «رشته صابونی» is a powder)
    if re.search(r"جرم ?گیر|سفید ?کننده|لوله ?باز ?کن|توالت|سرویس بهداشتی|وایتکس|ژاول|رسوب", t):
        return "toilet"
    if re.search(r"اسپری|شیشه ?پاک|شیشه ?شوی|پاک ?کننده|چند ?منظوره|سطوح|تمیز ?کننده|چربی ?بر|فرش", t):
        return "surface"
    return "other"


def evidence(offers: list[dict], top: int = 600) -> dict:
    """What the brand list is learned from: every brand name the shop wrote, and the titles whose brand stayed unknown."""
    names = Counter(o["brand"] for o in offers)
    unk = Counter((norm(o["title"]), o["kind"]) for o in offers if o["brand"] == OTHER)
    return {"brands": dict(names.most_common()), "unknown_total": sum(unk.values()), "unknown_distinct": len(unk),
            "unknown": [[t, k, n] for (t, k), n in unk.most_common(top)]}


def offer(brand, title, sale, list_, av, rank, store=None) -> dict:
    if list_ is not None and sale is not None and list_ <= sale:
        list_ = None                              # never invent a discount
    return {"brand": brand, "title": title or "", "sale": sale, "list": list_, "av": av, "rank": rank,
            "store": None if store is None else str(store), "unit": unit_price(sale, title), "kind": kind_of(title)}


# ---------------------------------------------------------------- connector records -> offers
_AV = {"in_stock": "in", "out_of_stock": "out"}


def offers_from_records(platform: str, records: Iterable[dict]) -> list[dict]:
    """Normalised records of app/connectors/<platform>_public.py -> offers.

    Okala and Snapp Market keep the shelf / result position the site served; Digikala records are numbered
    in the order they were read (page after page)."""
    out = []
    for i, r in enumerate(records, start=1):
        title = (r.get("title") or "").strip()
        if platform == "okala":
            out.append(offer(brand_of(r.get("brand"), title), title, r.get("sale_price"), r.get("list_price"),
                             _AV.get(r.get("availability"), "?"), r.get("result_rank"), r.get("store_id")))
        elif platform == "snappmarket":
            out.append(offer(brand_of("", title), title, r.get("sale_price"), r.get("list_price"), "?", r.get("result_rank")))
        else:
            out.append(offer(brand_of(r.get("brand"), title), title, r.get("sale_price"), r.get("list_price"),
                             _AV.get(r.get("availability"), "out" if r.get("digikala_status") else "?"), i))
    return out


# ---------------------------------------------------------------- aggregation
def _r0(x):
    return None if x is None else int(math.floor(x + 0.5))


def _r1(x):
    return None if x is None else math.floor(x * 10 + 0.5) / 10


def median(vals) -> float | None:
    v = sorted(x for x in vals if x is not None and math.isfinite(x))
    return statistics.median(v) if v else None


def aggregate(offers: list[dict]) -> dict:
    by: dict[str, list[dict]] = {}
    for o in offers:
        by.setdefault(o["brand"], []).append(o)
    brands = {}
    for b, L in by.items():
        disc = [o for o in L if o["list"] is not None and o["sale"] is not None and o["list"] > o["sale"]]
        ranks = [o["rank"] for o in L]
        brands[b] = {
            "n": len(L),
            "products": len({norm(o["title"]) for o in L}),
            "stores": len({o["store"] for o in L if o["store"] is not None}),
            "disc": len(disc),
            "disc_pct": _r1(median([100 * (o["list"] - o["sale"]) / o["list"] for o in disc])),
            "sale_med": _r0(median([o["sale"] for o in L])),
            "unit_med": _r0(median([o["unit"] for o in L])),
            "unit_n": sum(1 for o in L if o["unit"] is not None),
            "in_n": sum(1 for o in L if o["av"] == "in"),
            "out_n": sum(1 for o in L if o["av"] == "out"),
            "rank_best": min(ranks),
            "rank_med": _r1(median(ranks)),
            "top10": sum(1 for r in ranks if r <= 10),
        }
    return {"n": len(offers), "stores": len({o["store"] for o in offers if o["store"] is not None}), "brands": brands}


def aggregate_all(offers: list[dict]) -> dict:
    out = aggregate(offers)
    out["kinds"] = {}
    for k in KINDS:
        L = [o for o in offers if o["kind"] == k]
        if L:
            out["kinds"][k] = aggregate(L)
    out["kind_counts"] = {}
    for o in offers:
        out["kind_counts"][o["kind"]] = out["kind_counts"].get(o["kind"], 0) + 1
    return out


def products_of(offers: list[dict], brand: str = OWN) -> list[dict]:
    g: dict[str, list[dict]] = {}
    for o in offers:
        if o["brand"] == brand:
            g.setdefault(norm(o["title"]), []).append(o)
    rows = []
    for t, L in g.items():
        sales = [o["sale"] for o in L if o["sale"] is not None]
        rows.append({
            "title": t, "n": len(L), "stores": len({o["store"] for o in L if o["store"] is not None}),
            "sale_min": _r0(min(sales)) if sales else None, "sale_med": _r0(median(sales)),
            "sale_max": _r0(max(sales)) if sales else None,
            "disc": sum(1 for o in L if o["list"] is not None and o["sale"] is not None and o["list"] > o["sale"]),
            "unit": _r0(median([o["unit"] for o in L])),
            "in_n": sum(1 for o in L if o["av"] == "in"), "out_n": sum(1 for o in L if o["av"] == "out"),
            "rank_best": min(o["rank"] for o in L)})
    rows.sort(key=lambda r: (-r["n"], r["title"]))
    return rows


def top_of(offers: list[dict], k: int = 10) -> list[list]:
    return [[o["rank"], o["brand"], None if o["sale"] is None else _r0(o["sale"])]
            for o in sorted(offers, key=lambda o: o["rank"])[:k]]


# ---------------------------------------------------------------- what is stored (same shape as the console version)
def _pick(b: dict) -> list:
    return [b[f] for f in FIELDS]


def compact(agg: dict, keep: int) -> dict:
    rows = sorted(agg["brands"].items(), key=lambda kv: -kv[1]["n"])
    # the own brand and the «unknown» row are always kept: the data-quality gate reads the unknown share from here
    brands = {name: _pick(v) for i, (name, v) in enumerate(rows) if i < keep or name in (OWN, OTHER)}
    return {"n": agg["n"], "stores": agg["stores"], "brands": brands, "brands_total": len(rows)}


def scope(offers: list[dict], extra: dict | None = None) -> dict:
    """A whole shelf / category listing: all brands, and the same inside each product kind."""
    a = aggregate_all(offers)
    kinds = {k: compact(a["kinds"][k], 8) for k in KINDS if k in a["kinds"]}
    out = {"n": a["n"], "stores": a["stores"], "kind_counts": a["kind_counts"], "brands": compact(a, 14)["brands"],
           "brands_total": len(a["brands"]), "kinds": kinds}
    out.update(extra or {})
    return out


def kw_scope(offers: list[dict], extra: dict | None = None) -> dict:
    """The first results of one search: who is in them and where."""
    a = aggregate(offers)
    rows = sorted(a["brands"].items(), key=lambda kv: kv[1]["rank_best"])
    brands = {n: [v[f] for f in KFIELDS] for n, v in rows[:8]}
    if OWN not in brands and OWN in a["brands"]:
        brands[OWN] = [a["brands"][OWN][f] for f in KFIELDS]
    out = {"n": a["n"], "brands": brands, "top": top_of(offers, 10)}
    out.update(extra or {})
    return out


# ---------------------------------------------------------------- one row per store (Okala: every store that serves the point)
CORE_SHARE = 0.5        # an Active product sold in at least this share of the stores is one every store should have
DEAR = 1.05             # a price this much above the product's median over the stores (at least 3 prices) counts as dearer


def store_view(offers: list[dict], meta: dict[str, dict] | None = None, top: int = 8) -> dict:
    """Active in each store against the brands next to it: is it there, which of its usual products are missing,
    which are out of stock or dearer than in the other stores, and who leads the shelf. Only Okala says which store
    an offer is in; for the other shops this is empty."""
    meta = meta or {}
    by: dict[str, list[dict]] = {}
    for o in offers:
        if o["store"] is not None:
            by.setdefault(o["store"], []).append(o)
    if not by:
        return {"stores": 0, "core": [], "rows": []}
    own_in: dict[str, set] = {}
    prices: dict[str, list[float]] = {}
    for sid, L in by.items():
        for o in L:
            if o["brand"] == OWN:
                t = norm(o["title"])
                own_in.setdefault(t, set()).add(sid)
                if o["sale"]:
                    prices.setdefault(t, []).append(o["sale"])
    need = max(2, math.ceil(CORE_SHARE * len(by)))
    core = sorted((t for t, ss in own_in.items() if len(ss) >= need), key=lambda t: (-len(own_in[t]), t))
    med = {t: median(v) for t, v in prices.items() if len(v) >= 3}
    rows = []
    for sid, L in by.items():
        m = meta.get(sid) or {}
        mine = [o for o in L if o["brand"] == OWN]
        titles = {norm(o["title"]) for o in mine}
        cnt = Counter(o["brand"] for o in L if o["brand"] not in (OWN, OTHER))
        kinds_rival = Counter(o["kind"] for o in L if o["brand"] not in (OWN, OTHER))
        kinds_own = {o["kind"] for o in mine}
        dearer = []
        for o in mine:
            t = norm(o["title"])
            if o["sale"] and t in med and med[t] and o["sale"] >= DEAR * med[t]:
                dearer.append([t, _r0(o["sale"]), _r0(med[t])])
        ranks = [o["rank"] for o in mine if o["rank"] is not None]
        lead = cnt.most_common(1)[0] if cnt else None
        rows.append({
            "store": sid, "name": m.get("name"), "position": m.get("position"), "distance_km": m.get("distance_km"),
            "rate": m.get("rate"), "offers": len(L), "brands": len(cnt) + (1 if mine else 0),
            "own": len(mine), "own_products": len(titles),
            "own_share": _r1(100 * len(mine) / len(L)) if L else None,
            "own_in": sum(1 for o in mine if o["av"] == "in"), "own_out": sum(1 for o in mine if o["av"] == "out"),
            "out_titles": sorted({norm(o["title"]) for o in mine if o["av"] == "out"})[:top],
            "own_disc": sum(1 for o in mine if o["list"] is not None and o["sale"] is not None and o["list"] > o["sale"]),
            "own_rank_best": min(ranks) if ranks else None, "own_rank_med": _r1(median(ranks)),
            "leader": lead[0] if lead else None, "leader_n": lead[1] if lead else 0,
            "rivals": [[b, n] for b, n in cnt.most_common(4)],
            "missing_core": [t for t in core if t not in titles][:top], "missing_core_n": sum(1 for t in core if t not in titles),
            "dearer": sorted(dearer, key=lambda d: -d[1] / d[2])[:top], "dearer_n": len(dearer),
            "kinds_without_own": [k for k, n in kinds_rival.most_common() if k not in kinds_own and k != "other" and n >= 3][:top],
        })
    rows.sort(key=lambda r: (r["position"] is None, r["position"] or 0, r["store"]))
    return {"stores": len(by), "core": core[:40], "core_n": len(core), "core_need": need, "rows": rows}


def active_rows(offers: list[dict]) -> list[list]:
    return [[p[f] for f in PFIELDS] for p in products_of(offers, OWN)]


load_lexicon()                       # brands learned so far (market_checks/brand_lexicon.json), if the file exists
