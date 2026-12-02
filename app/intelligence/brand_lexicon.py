"""Brand list that grows: learn brand names from what the shops write, and find the ones still missing.

Snapp Market has no brand field, so the brand of each offer is read from its title with a list of brand names
(app/intelligence/brand_market.py). A short hand-made list leaves many offers "unknown" (سایر/نامشخص).
This module makes the list bigger in two ways, both written to market_checks/brand_lexicon.json:

  1. names the other two shops already give in their own brand field (Okala, Digikala): `build`
  2. names that appear again and again in the unknown titles: `candidates` lists them, a person or a web check
     confirms the brand, and `add` writes it down with where the proof came from.

    python -m app.intelligence.brand_lexicon build        # from the shops' brand fields
    python -m app.intelligence.brand_lexicon candidates   # most frequent words of the unknown titles
    python -m app.intelligence.brand_lexicon measure      # how many unknown titles the list resolves now

The data it reads is market_checks/<day>/evidence-<platform>.json, written by the daily collectors.
Nothing here touches the network.
"""

from __future__ import annotations

import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

from app.intelligence import brand_market as bm

ROOT = Path(__file__).resolve().parents[2]
SNAP_DIR = ROOT / "market_checks"
FILE = bm.LEXICON_FILE
MIN_LEN = 3                    # a shorter name matches too many unrelated titles
MIN_TITLES = 3                 # a candidate word must be seen in at least this many different titles

# Words that describe the product, not the maker: never a brand, never a candidate.
GENERIC = set("""
مایع پودر شامپو نرم کننده نرم‌کننده ظرفشویی لباسشویی دستشویی ماشین ماشینی دستی لباس حوله بدن مو سر صورت کودک بچه نوزاد
بزرگسال آقایان بانوان مردانه زنانه اسپری ژل فوم قرص کپسول پاد سطوح سطح شیشه پاک پاک‌کننده پاک‌کننده‌ی تمیزکننده جرم جرمگیر گیر
سفید سفیدکننده توالت سرویس بهداشتی دستمال کاغذی توالت رول حمام شیرآلات آشپزخانه گاز لکه لکه‌بر بر ضد ضدعفونی عفونی
مدل سری حجم وزن مقدار بسته عددی عدد تایی گرم گرمی کیلو کیلوگرم کیلوگرمی لیتر لیتری میلی لیتر میلی‌لیتر میلی لیتری
معطر رایحه عطر بو ضدبو خوشبو خوشبوکننده مخصوص مناسب برای با و یا در از به همراه شامل حاوی
لیمو لیمویی گل گلی سیب پرتقال صدفی کرمی شفاف رنگی رنگین مشکی سفید قرمز آبی سبز زرد صورتی بنفش نارنجی طلایی نقره‌ای سورمه‌ای
تیره تیره‌شوی غلیظ فوق‌العاده ویژه اقتصادی جدید اصل اصلی اورجینال فول ماکس پلاس اکسترا اکس سوپر
مرطوب مرطوب‌کننده آبرسان مغذی تقویت ترمیم روزانه معمولی خشک چرب نازک وز آسیب‌دیده رنگ‌شده
طبیعی گیاهی عصاره روغن شیر عسل بادام آلوئه‌ورا آلوئه ورا کوکونات نارگیل
جنرال ضدحساسیت ضد حساسیت ضدلک ضد لک دوست
هوا عود لایه لایه‌ای برگ برگی دستکش خانگی ساق بلند کوتاه کوچک متوسط بزرگ سایز جفت ابر استیل سخت زبر نرم پد سیم اسکاچ اسفنج
حشره‌کش حشره سوسک سوسک‌کش مورچه پشه طعمه بید ضدبید نفتالین جادویی میکروفایبر فایبر نظافت خوشبو خوشبوکننده بوگیر چوبین
رولی جیبی حوله‌ای حوله ای اقتصادی سفره آشپزخانه خودرو ماشین یدک کاره سرکه جوهرنمک پولیش براق فلزات چوب مبلمان فرش پارکت
active classic fresh soft extra plus max pro sport
""".split())


def _words(title: str) -> list[str]:
    t = bm.norm(title).lower()
    t = re.sub(r"[()\[\]{}«»\"'،,:;/\\|+*&-]+", " ", t)
    out = []
    for w in t.split():
        if re.fullmatch(r"[0-9.]+", w) or re.fullmatch(r"[0-9.]+(?:ml|g|kg|cc|l)", w):
            continue
        out.append(w)
    return out


def known_aliases() -> set[str]:
    return {a.strip() for _c, a in bm._ALIAS}                        # already normalised and lower-cased


def _clean(name: str) -> list[str]:
    """«Softlan (سافتلن)» or «سافتلن - Softlan» -> ['سافتلن', 'softlan']."""
    n = bm.norm(name)
    parts = [p.strip() for p in re.split(r"[()\[\]/|]| - ", n) if p.strip()]
    return [p for p in dict.fromkeys(parts)]


def load(path: Path | None = None) -> dict:
    f = path or FILE
    if f.exists():
        return json.loads(f.read_text(encoding="utf-8"))
    return {"version": 1, "note": NOTE, "brands": [], "ignore": []}


NOTE = ("Brand names added to the built-in list in app/intelligence/brand_market.py. Each entry is "
        "[brand, [aliases], where the proof came from]. «ignore» holds names that look like brands but are not.")


def save(doc: dict, path: Path | None = None) -> None:
    (path or FILE).write_text(json.dumps(doc, ensure_ascii=False, indent=0), encoding="utf-8")


def evidence_files(base: Path | None = None) -> dict[str, dict]:
    """Newest evidence file of each shop."""
    out = {}
    for p in ("okala", "snappmarket", "digikala"):
        files = sorted((base or SNAP_DIR).glob(f"????-??-??/evidence-{p}.json"))
        if files:
            out[p] = json.loads(files[-1].read_text(encoding="utf-8")) | {"day": files[-1].parent.name}
    return out


# ---------------------------------------------------------------- 1. names the other shops give
def shop_names(ev: dict[str, dict]) -> list[dict]:
    """Brand names written in the brand field of Okala and Digikala that our list does not know yet."""
    have = known_aliases()
    seen: dict[str, dict] = {}
    for plat in ("okala", "digikala"):
        for name, n in (ev.get(plat, {}).get("brands") or {}).items():
            if name in (bm.OTHER, bm.OWN) or bm.norm(name) in bm.MISC:
                continue
            aliases = [a for a in _clean(name) if len(a) >= MIN_LEN and a.lower() not in GENERIC and not re.fullmatch(r"[0-9. ]+", a)]
            if not aliases:
                continue
            key = aliases[0]
            if all(bm.norm(a).lower() in have for a in aliases):
                continue
            d = seen.setdefault(key, {"brand": key, "aliases": aliases, "offers": 0, "from": []})
            d["offers"] += n
            d["from"].append(plat)
    return sorted(seen.values(), key=lambda d: -d["offers"])


def build(ev: dict[str, dict] | None = None, min_offers: int = 2, path: Path | None = None) -> dict:
    """Write the shops' brand names into the lexicon file (keeps what is already there)."""
    ev = ev or evidence_files()
    doc = load(path)
    ignore = {bm.norm(x).lower() for x in doc.get("ignore", [])}
    have = {e[0] for e in doc["brands"]}
    added = []
    for d in shop_names(ev):
        if d["offers"] < min_offers or d["brand"] in have or bm.norm(d["brand"]).lower() in ignore:
            continue
        doc["brands"].append([d["brand"], d["aliases"], "brand field of " + "+".join(sorted(set(d["from"])))])
        added.append(d)
    save(doc, path)
    return {"added": len(added), "total": len(doc["brands"]), "top": [(d["brand"], d["offers"]) for d in added[:15]]}


# ---------------------------------------------------------------- 2. words still missing
def candidates(ev: dict[str, dict], platform: str = "snappmarket", top: int = 40) -> list[dict]:
    """Words (one or two) that come back in many unknown titles and are not product words."""
    rows = (ev.get(platform) or {}).get("unknown") or []
    have = known_aliases()
    weight, titles, example = Counter(), defaultdict(set), {}
    for title, kind, n in rows:
        if bm.brand_of("", title) != bm.OTHER:          # the list already names this one: only what is still unknown is a candidate
            continue
        ws = _words(title)
        grams = {w for w in ws} | {" ".join(ws[i:i + 2]) for i in range(len(ws) - 1)}
        for g in grams:
            parts = g.split()
            if any(p in GENERIC or len(p) < 2 for p in parts) or len(g) < MIN_LEN or g in have:
                continue
            weight[g] += n
            titles[g].add(title)
            example.setdefault(g, title)
    out = [{"word": g, "offers": weight[g], "titles": len(titles[g]), "example": example[g]}
           for g in weight if len(titles[g]) >= MIN_TITLES]
    out.sort(key=lambda d: (-d["titles"], -d["offers"]))
    return out[:top]


def add(brand: str, aliases: list[str], proof: str, path: Path | None = None) -> None:
    """Record a brand confirmed by a person or a web check; `proof` says where it was confirmed."""
    doc = load(path)
    for e in doc["brands"]:
        if e[0] == brand:
            e[1] = list(dict.fromkeys([*e[1], *aliases]))
            e[2] = proof if proof not in e[2] else e[2]
            break
    else:
        doc["brands"].append([brand, aliases, proof])
    save(doc, path)


def measure(ev: dict[str, dict], platform: str = "snappmarket") -> dict:
    """How many of the unknown offers get a brand with the lexicon now loaded."""
    e = ev.get(platform) or {}
    total = resolved = 0
    for title, _kind, n in e.get("unknown") or []:
        total += n
        if bm.brand_of("", title) != bm.OTHER:
            resolved += n
    return {"platform": platform, "unknown_listed": total, "unknown_total": e.get("unknown_total"), "resolved": resolved,
            "resolved_pct": round(100 * resolved / total, 1) if total else None}


def main(argv: list[str] | None = None) -> int:
    cmd = (argv or sys.argv[1:] or ["candidates"])[0]
    ev = evidence_files()
    if not ev:
        print("no evidence-<platform>.json yet: run the daily collection first")
        return 1
    if cmd == "build":
        print(build(ev))
    elif cmd == "measure":
        print(measure(ev))
    else:
        for c in candidates(ev):
            print(f"{c['word']:<24} {c['titles']:>3} عنوان  {c['offers']:>4} پیشنهاد   مثال: {c['example']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
