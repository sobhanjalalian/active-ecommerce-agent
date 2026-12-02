"""Data-quality gate: how far can a manager trust the numbers of one day, shop by shop?

The brand report turns stored daily snapshots into numbers and sentences. A snapshot can be bad without any error:
a shop answered half the pages, a category came back empty, the brand of half the offers could not be read.
This module looks at a day BEFORE its numbers are used and gives each shop a level:

    high    no problem found
    medium  something is weaker than usual; read the numbers with the reason beside them
    low     the day is probably incomplete or unreadable; do not decide on it

Every check has a short Persian reason with the number behind it. Nothing is hidden or corrected: the gate only says
how much to rely on the numbers. All thresholds are in THRESH, so one place decides what "bad" means.
The check of the title rules uses the golden set (app/intelligence/golden.py).
"""

from __future__ import annotations

import json
from datetime import date

from app.intelligence.brand_market import FIELDS, OTHER, OWN

THRESH = {
    "min_offers": 300,            # fewer offers than this in a whole shop: the day is incomplete
    "drop_warn": 0.25,            # offers fell by this share against the previous day
    "drop_bad": 0.50,
    "own_drop_warn": 0.30,        # same, for Active's own offers
    "own_drop_bad": 0.60,
    "unknown_warn": 0.30,         # share of offers whose brand could not be read (shop total)
    "unknown_bad": 0.50,
    "unknown_kind": 0.40,         # a single kind (with at least KIND_MIN offers) is flagged from this share
    "unit_warn": 0.60,            # share of offers with a readable price per kilo or litre
    "unit_bad": 0.40,
    "stale_days": 2,              # the newest day is older than this many days
    "rules_warn": 98.0,           # accuracy (%) of the kind rules on the golden set
    "rules_bad": 90.0,
}
KIND_MIN = 20
NO_UNIT = ("tissue", "pods", "other", "stain")       # kinds sold by the piece: no price per kilo or litre
LEVEL_FA = {"high": "بالا", "medium": "متوسط", "low": "پایین"}
_I = {f: i for i, f in enumerate(FIELDS)}
_RANK = {"ok": 0, "info": 0, "warn": 1, "bad": 2}
_ORDER = ["high", "medium", "low"]


def _worse(a: str, b: str) -> str:
    return max(a, b, key=_ORDER.index)


def _pct(x: float) -> str:
    return f"{100 * x:.0f}"


def _check(key: str, level: str, text: str, value=None) -> dict:
    return {"key": key, "level": level, "text": text, "value": value}


def _cat(doc: dict) -> dict:
    return doc["scopes"]["category"]


def _row(block: dict, brand: str) -> list | None:
    return (block.get("brands") or {}).get(brand)


def _expected_sources(platform: str, config: dict | None, prev: dict | None) -> list[str]:
    """Source names this shop should have: from the collection config, else from the previous day."""
    names: list[str] = []
    cfg = (config or {}).get(platform) or {}
    if platform == "okala":
        names = list(cfg.get("categories") or [])
    elif platform == "snappmarket":
        names = [s[0] if isinstance(s, list) else s for s in cfg.get("sub_categories") or []] + [f"search:{q}" for q in cfg.get("search") or []]
    elif platform == "digikala":
        names = [c[0] if isinstance(c, list) else c for c in cfg.get("categories") or []]
    if not names and prev:
        names = [s[0] for s in _cat(prev).get("sources") or []]
    return names


def _unknown(block: dict) -> float | None:
    row = _row(block, OTHER)
    n = block.get("n") or 0
    return None if not n else (row[_I["n"]] / n if row else 0.0)


def unit_share(doc: dict) -> float | None:
    """Share of offers (in kinds sold by weight or volume) that have a readable price per kilo or litre."""
    tot = un = 0
    for kind, b in (_cat(doc).get("kinds") or {}).items():
        if kind in NO_UNIT:
            continue
        for a in (b.get("brands") or {}).values():
            tot += a[_I["n"]] or 0
            un += a[_I["unit_n"]] or 0
    return None if not tot else un / tot


def kind_flags(doc: dict) -> dict[str, dict]:
    """Kinds where too many offers have no readable brand: their brand shares are understated."""
    out = {}
    for kind, b in (_cat(doc).get("kinds") or {}).items():
        share = _unknown(b)
        if (b.get("n") or 0) >= KIND_MIN and share is not None and share >= THRESH["unknown_kind"]:
            out[kind] = {"unknown": round(100 * share), "offers": b["n"]}
    return out


def check_platform(platform: str, doc: dict, prev: dict | None = None, config: dict | None = None) -> dict:
    cat = _cat(doc)
    n = cat.get("n") or 0
    checks = []

    # 1. is the day complete: enough offers, every source answered
    sources = {s[0]: s[1] for s in cat.get("sources") or []}
    missing = [s for s in _expected_sources(platform, config, prev) if sources.get(s, 0) == 0]
    total_expected = len(_expected_sources(platform, config, prev))
    if n < THRESH["min_offers"]:
        checks.append(_check("complete", "bad", f"فقط {n:,} پیشنهاد خوانده شد (کمتر از {THRESH['min_offers']:,}).", n))
    elif missing:
        lvl = "bad" if total_expected and len(missing) * 3 >= total_expected else "warn"
        checks.append(_check("complete", lvl, f"{len(missing)} از {total_expected} منبع خالی بود: {'، '.join(missing)}.", len(missing)))
    else:
        checks.append(_check("complete", "ok", f"همه‌ی {len(sources)} منبع پیشنهاد دادند ({n:,} پیشنهاد).", n))

    # 2. volume against the previous day
    if prev:
        before = _cat(prev).get("n") or 0
        drop = (before - n) / before if before else 0
        if drop >= THRESH["drop_bad"]:
            checks.append(_check("volume", "bad", f"تعداد پیشنهادها از {before:,} به {n:,} افتاد ({_pct(drop)}% کمتر).", round(drop, 3)))
        elif drop >= THRESH["drop_warn"]:
            checks.append(_check("volume", "warn", f"تعداد پیشنهادها از {before:,} به {n:,} افتاد ({_pct(drop)}% کمتر).", round(drop, 3)))
        else:
            checks.append(_check("volume", "ok", f"تعداد پیشنهادها با روز قبل تفاوت مهمی ندارد ({before:,} ← {n:,}).", round(drop, 3)))
        own_now, own_before = _row(cat, OWN), _row(_cat(prev), OWN)
        a, b = (own_now[_I["n"]] if own_now else 0), (own_before[_I["n"]] if own_before else 0)
        if b:
            od = (b - a) / b
            if a == 0 or od >= THRESH["own_drop_bad"]:
                checks.append(_check("own", "bad", f"پیشنهادهای اکتیو از {b:,} به {a:,} رسید.", round(od, 3)))
            elif od >= THRESH["own_drop_warn"]:
                checks.append(_check("own", "warn", f"پیشنهادهای اکتیو از {b:,} به {a:,} رسید ({_pct(od)}% کمتر).", round(od, 3)))
    else:
        checks.append(_check("volume", "info", "روز قبلی برای مقایسه‌ی تعداد نیست."))
    if _row(cat, OWN) is None:
        checks.append(_check("own", "bad", "هیچ پیشنهاد اکتیو در داده نیست.", 0))

    # 3. brands that could not be read
    share = _unknown(cat)
    if share is not None:
        text = f"برند {_pct(share)}% از پیشنهادها خوانده نشد."
        if share >= THRESH["unknown_bad"]:
            checks.append(_check("brand", "bad", text, round(share, 3)))
        elif share >= THRESH["unknown_warn"]:
            checks.append(_check("brand", "warn", text + " سهم برندها کمتر از واقعیت است.", round(share, 3)))
        else:
            checks.append(_check("brand", "ok", text, round(share, 3)))
    flags = kind_flags(doc)
    if flags:
        from app.intelligence.brand_market import KIND_FA
        checks.append(_check("brand_kinds", "info", "برند نامشخص زیاد است در: " + "، ".join(f"{KIND_FA.get(k, k)} ({v['unknown']}%)" for k, v in flags.items()) + ".", flags))

    # 4. price per kilo or litre
    us = unit_share(doc)
    if us is not None:
        text = f"برای {_pct(us)}% از پیشنهادها قیمت هر کیلو یا لیتر خوانده شد."
        lvl = "bad" if us < THRESH["unit_bad"] else "warn" if us < THRESH["unit_warn"] else "ok"
        checks.append(_check("unit", lvl, text, round(us, 3)))

    level = max((c["level"] for c in checks), key=lambda x: _RANK[x])
    return {"platform": platform, "level": {"ok": "high", "info": "high", "warn": "medium", "bad": "low"}[level],
            "checks": checks, "kind_flags": flags}


def check_rules() -> dict | None:
    """Accuracy of the kind, size and brand rules on the golden set (None when the file is not there)."""
    try:
        from app.intelligence import golden
        r = golden.score()
    except (FileNotFoundError, ImportError):
        return None
    k = r["kind"]["pct"] or 0
    lvl = "bad" if k < THRESH["rules_bad"] else "warn" if k < THRESH["rules_warn"] else "ok"
    return {"level": {"ok": "high", "warn": "medium", "bad": "low"}[lvl], "kind_pct": r["kind"]["pct"], "size_pct": r["size"]["pct"],
            "brand_pct": r["brand"]["pct"], "gaps": {"n": r["brand_gaps"]["n"], "found": r["brand_gaps"]["found"]},
            "text": f"قاعده‌های تشخیص روی مجموعه‌ی طلایی: دسته {r['kind']['pct']}%، اندازه {r['size']['pct']}%، برند {r['brand']['pct']}% درست."}


def freshness(day: str, newest: bool, today: date | None = None) -> dict | None:
    if not newest:
        return None
    age = ((today or date.today()) - date.fromisoformat(day)).days
    if age >= THRESH["stale_days"]:
        return _check("fresh", "warn", f"تازه‌ترین داده {age} روز پیش است.", age)
    return None


def quality(day: str, docs: dict[str, dict], prev_docs: dict[str, dict] | None, newest: bool = True,
            config: dict | None = None, today: date | None = None, rules: dict | None = None) -> dict:
    """Levels for every shop of the day plus the rules check. `config` is market_checks/daily.json."""
    plats = [check_platform(p, d, (prev_docs or {}).get(p), config) for p, d in docs.items()]
    fresh = freshness(day, newest, today)
    if fresh:
        for p in plats:
            p["checks"].append(fresh)
            p["level"] = _worse(p["level"], "medium")
    rules = rules if rules is not None else check_rules()
    if rules and rules["level"] != "high":
        for p in plats:
            p["checks"].append(_check("rules", "warn" if rules["level"] == "medium" else "bad", rules["text"], rules["kind_pct"]))
            p["level"] = _worse(p["level"], rules["level"])
    for p in plats:
        p["label"] = LEVEL_FA[p["level"]]
    worst = max((p["level"] for p in plats), key=_ORDER.index, default="low")
    return {"level": worst, "label": LEVEL_FA[worst], "platforms": plats, "rules": rules,
            "kind_flags": {p["platform"]: p["kind_flags"] for p in plats}}


def load_config(base) -> dict | None:
    f = base / "daily.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else None
