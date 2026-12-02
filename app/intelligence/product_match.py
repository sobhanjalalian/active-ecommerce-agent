"""Same product on different shops: rule-based matching of offer titles, with a human in the loop.

Okala, Snapp Market and Digikala name one product differently («Peach And Almond» / «Peach & Almond»,
«حجم 400 میلی لیتر» / «400 گرمی»). This module decides, pair by pair, whether two titles are the same
product. It never decides alone when it is unsure: only a barcode (GTIN) match or an identical signature
is MATCHED; a close title is a CANDIDATE that a person confirms.

Statuses (docs/V2_DATA_PIPELINE.md, "Product matching"):
  MATCHED    same GTIN, or same kind + size + pack + the same variant words
  CANDIDATE  same kind + size + pack and most variant words agree (a person confirms)
  AMBIGUOUS  the variant words agree but one side has no size, so it cannot be told
  MISMATCH   looks like the same line but size, pack or GTIN differ (a different product on purpose)
  UNMATCHED  nothing on the other shop looks like it

Size is compared as kilo/litre (the way app.intelligence.brand_market.parse_size reads it). Grams against
millilitres with the same number are CANDIDATE, never MATCHED: the density of the liquid is not known.

Nothing here touches the network or the database. The thresholds are judgement, not fitted; they are named
constants so a test can show what changes if they move.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.intelligence.brand_market import kind_of, norm, parse_size

MATCHED, CANDIDATE, AMBIGUOUS, MISMATCH, UNMATCHED = "MATCHED", "CANDIDATE", "AMBIGUOUS", "MISMATCH", "UNMATCHED"
STATUSES = (MATCHED, CANDIDATE, AMBIGUOUS, MISMATCH, UNMATCHED)

CANDIDATE_MIN = 0.6      # share of variant words two titles must have in common to be called candidates
LINE_MIN = 0.6           # same, to call two titles "the same line" when size or pack differ

# words that carry no product identity
_STOP = {"مدل", "حجم", "وزن", "مجموعه", "بسته", "عددی", "عدد", "تایی", "کد", "and", "با", "و", "برند", "محصول",
         "اکتیو", "active", "ml", "g", "kg", "cc", "مقدار", "سری", "کرمی", "ای"}
# the same word in Latin and Persian letters (shops mix them); kept small and visible on purpose
_SAME = {"red": "قرمز", "green": "سبز", "blue": "آبی", "purple": "بنفش", "pink": "صورتی", "white": "سفید",
         "black": "مشکی", "navy": "سورمه", "caramel": "کارامل", "lemon": "لیمو", "mineral": "مینرال",
         "freshness": "فرشنس", "aloevera": "آلوئه", "aloe": "آلوئه", "vera": "ورا", "peach": "هلو", "almond": "بادام",
         "vanilla": "وانیل", "honey": "عسل", "milk": "شیر", "berries": "توت", "sport": "اسپرت", "poly": "پلی", "wash": "واش"}
_SIZE_TXT = re.compile(r"[0-9]+(?:\.[0-9]+)?\s*(?:کیلوگرمی|کیلوگرم|کیلویی|کیلو|گرمی|گرم|لیتری|لیتر|میلی ?لیتری|میلی ?لیتر|ml|cc|kg|g)(?![a-zا-ی])")
_PACK_TXT = re.compile(r"(?:بسته\s*)?[0-9]+\s*(?:ع+د+ی|تایی)")
_MASS = re.compile(r"(?:کیلو|گرم|kg|(?<![a-z])g(?![a-z]))")
_VOLUME = re.compile(r"(?:لیتر|میلی|ml|cc)")
_COLOURS = {"قرمز", "سبز", "آبی", "بنفش", "صورتی", "سفید", "مشکی", "سورمه", "زرد", "نارنجی", "طوسی"}
_GTIN = re.compile(r"^[0-9]{8}$|^[0-9]{12,14}$")


@dataclass(frozen=True)
class Signature:
    title: str
    kind: str
    size: float | None            # kilo or litre of one unit
    pack: int
    family: str | None            # "mass" | "volume" | None
    words: frozenset = field(default_factory=frozenset)


def _check_digit_ok(s: str) -> bool:
    total = sum(int(d) * (3 if i % 2 == 0 else 1) for i, d in enumerate(reversed(s[:-1])))
    return (10 - total % 10) % 10 == int(s[-1])


def clean_gtin(value) -> str | None:
    """Digits of a barcode, or None when it is not a GTIN-8/12/13/14 with a correct check digit (a typo is not a barcode)."""
    if value is None:
        return None
    s = re.sub(r"\D", "", norm(value))
    return s if _GTIN.match(s) and _check_digit_ok(s) else None


def signature(title) -> Signature:
    t = norm(title).lower().replace("&", " and ")
    ps = parse_size(t)
    m = _SIZE_TXT.search(t)
    family = None
    if m:
        family = "volume" if _VOLUME.search(m.group(0)) else ("mass" if _MASS.search(m.group(0)) else None)
    rest = _PACK_TXT.sub(" ", _SIZE_TXT.sub(" ", t))
    words = frozenset(_SAME.get(w, w) for w in re.findall(r"[a-z0-9]+|[آ-ی]+", rest) if w not in _STOP and len(w) > 1)
    words = words - {"ورا"} if "آلوئه" in words else words
    return Signature(norm(title), kind_of(title), ps[0] if ps else None, ps[1] if ps else 1, family, words)


def _jaccard(a: frozenset, b: frozenset) -> float:
    return len(a & b) / len(a | b) if (a or b) else 1.0


def _same_size(a: Signature, b: Signature) -> bool:
    return a.size is not None and b.size is not None and abs(a.size - b.size) <= 1e-9 * max(a.size, b.size)


def compare(a, b, gtin_a=None, gtin_b=None) -> dict:
    """Decide how two titles relate: {"status", "score", "reasons"} (reasons are plain Persian sentences)."""
    sa, sb = (a if isinstance(a, Signature) else signature(a)), (b if isinstance(b, Signature) else signature(b))
    ga, gb = clean_gtin(gtin_a), clean_gtin(gtin_b)
    score = round(_jaccard(sa.words, sb.words), 3)
    out = lambda st, *why: {"status": st, "score": score, "reasons": list(why),
                            "basis": "gtin" if (ga and gb and ga == gb) else "title"}

    if ga and gb:
        if ga != gb:
            return out(MISMATCH, f"بارکد متفاوت است ({ga} و {gb})")
        if sa.kind != sb.kind and "other" not in (sa.kind, sb.kind):
            return out(CANDIDATE, "بارکد یکی است ولی نوع کالا فرق دارد؛ کارشناس بررسی کند")
        if sa.size is not None and sb.size is not None and (not _same_size(sa, sb) or sa.pack != sb.pack):
            return out(CANDIDATE, "بارکد یکی است ولی حجم/تعداد در عنوان فرق دارد؛ کارشناس بررسی کند")
        return out(MATCHED, "بارکد یکی است")

    if sa.kind != sb.kind and "other" not in (sa.kind, sb.kind):
        return out(UNMATCHED, f"نوع کالا فرق دارد ({sa.kind} و {sb.kind})")
    if score < LINE_MIN:
        return out(UNMATCHED, "واژه‌های مشخص‌کننده‌ی محصول کم‌اند")

    ca, cb = sa.words & _COLOURS, sb.words & _COLOURS
    if ca and cb and ca != cb:
        return out(MISMATCH, f"رنگ یا رایحه فرق دارد ({'،'.join(sorted(ca))} در برابر {'،'.join(sorted(cb))})")
    if sa.size is None or sb.size is None:
        return out(AMBIGUOUS, "حجم یا وزن در یکی از عنوان‌ها نیست؛ نمی‌شود قطعی گفت")
    if not _same_size(sa, sb) or sa.pack != sb.pack:
        return out(MISMATCH, f"همان سری ولی اندازه یا تعداد در بسته فرق دارد ({sa.size:g}×{sa.pack} در برابر {sb.size:g}×{sb.pack})")
    if sa.family and sb.family and sa.family != sb.family:
        return out(CANDIDATE, "عدد یکی است ولی یکی بر حسب گرم و دیگری میلی‌لیتر است؛ کارشناس تأیید کند")
    if sa.words == sb.words:
        return out(MATCHED, "نوع، اندازه، تعداد و واژه‌های محصول یکی است")
    return out(CANDIDATE, f"نوع، اندازه و تعداد یکی است؛ شباهت واژه‌ها {score:g}")


def match_platforms(titles: dict[str, list], *, gtins: dict[str, dict] | None = None, anchor: str | None = None) -> list[dict]:
    """Group the titles of several shops into products.

    titles: {platform: [title, ...]}; gtins: {platform: {title: barcode}} (optional); anchor only fixes the
    order of the platforms in the answer. Every cross-shop pair is compared first; pairs that are MATCHED or
    CANDIDATE are then joined best-first, and two groups merge only when no shop appears twice and every pair
    across them is itself MATCHED or CANDIDATE (so one conflicting colour or size keeps them apart).
    Returns [{"platforms": {p: title}, "status", "kind", "size", "pack", "notes"}], largest groups first.
    """
    gtins = gtins or {}
    order = ([anchor] if anchor in titles else []) + [p for p in titles if p != anchor]
    items = [(p, t, signature(t), gtins.get(p, {}).get(t)) for p in order for t in dict.fromkeys(titles[p])]
    rank = {MATCHED: 2, CANDIDATE: 1}
    res: dict[tuple[int, int], dict] = {}
    for i, a in enumerate(items):
        for j in range(i + 1, len(items)):
            b = items[j]
            if a[0] != b[0]:
                res[(i, j)] = compare(a[2], b[2], a[3], b[3])
    pair = lambda x, y: res[(min(x, y), max(x, y))]
    groups = {i: [i] for i in range(len(items))}      # group id -> member item indexes
    where = {i: i for i in range(len(items))}
    good = sorted(((k, r) for k, r in res.items() if r["status"] in rank),
                  key=lambda kr: (-rank[kr[1]["status"]], -kr[1]["score"], items[kr[0][0]][1], items[kr[0][1]][1]))
    for (x, y), _ in good:
        gx, gy = where[x], where[y]
        if gx == gy:
            continue
        mx, my = groups[gx], groups[gy]
        if {items[m][0] for m in mx} & {items[m][0] for m in my}:
            continue
        if any(pair(a, b)["status"] not in rank for a in mx for b in my):
            continue
        groups[gx] = mx + my
        for m in my:
            where[m] = gx
        del groups[gy]
    out = []
    for members in groups.values():
        members = sorted(members)
        first = items[members[0]]
        pairs = [pair(a, b) for k, a in enumerate(members) for b in members[k + 1:]]
        notes = [f"{items[a][0]}↔{items[b][0]}: {'، '.join(r['reasons'])}" for k, a in enumerate(members) for b in members[k + 1:]
                 for r in [pair(a, b)] if r["status"] != MATCHED]
        if len(members) == 1:
            near = sorted(((r, items[b][0], items[b][1]) for (u, v), r in res.items() for b in (u, v)
                           if members[0] in (u, v) and b != members[0] and r["status"] in (MISMATCH, AMBIGUOUS)),
                          key=lambda t: -t[0]["score"])[:2]
            notes = [f"{pl}: {r['status']} نسبت به «{t}» — {r['reasons'][0]}" for r, pl, t in near]
        status = UNMATCHED if len(members) == 1 else (MATCHED if all(r["status"] == MATCHED for r in pairs) else CANDIDATE)
        out.append({"platforms": {items[m][0]: items[m][1] for m in members}, "status": status, "kind": first[2].kind,
                    "size": first[2].size, "pack": first[2].pack, "notes": notes})
    out.sort(key=lambda r: (-len(r["platforms"]), r["kind"], min(r["platforms"].values())))
    return out


def summary(groups: list[dict]) -> dict:
    """Counts a report can show: products on every shop, on some, on one; and how many wait for a person.

    "matched" here still means title-based unless every group's basis is a barcode; groups carry no basis, so a
    person reading these numbers should treat MATCHED-by-title as "very likely", not "confirmed".
    """
    shops = {p for g in groups for p in g["platforms"]}
    n = len(shops)
    return {"groups": len(groups), "shops": n,
            "on_all": sum(1 for g in groups if n > 1 and len(g["platforms"]) == n),
            "on_some": sum(1 for g in groups if 1 < len(g["platforms"]) < n),
            "on_one": sum(1 for g in groups if len(g["platforms"]) == 1),
            "matched": sum(1 for g in groups if g["status"] == MATCHED),
            "need_review": sum(1 for g in groups if g["status"] == CANDIDATE)}
