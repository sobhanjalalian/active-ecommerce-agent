"""Search keywords, day by day: where each brand's products appear for a search word, who sponsors it, and what the
shop suggests while a shopper types.

Pure functions (no network, no database). The daily collector (app/connectors/daily_collect.py) writes
market_checks/<date>/keywords-<platform>.json with `keyword_doc`; `compare` reads two such days and
`db_rows` turns one into keyword_rankings rows. The rank logic is the one of keyword_ranks.py.

Rank = the position the shop served, 1 = first, counted over all pages read (page 2 continues after page 1).
A product listed twice keeps its first (best) place.
"""

from __future__ import annotations

from collections import Counter

from app.intelligence import keyword_ranks as kr
from app.intelligence.brand_market import OTHER, OWN, brand_of, norm

ROW_FIELDS = ["rank", "pid", "brand", "title", "price"]
TOP = 10                 # "first page": what most shoppers look at
BUY_WINDOW = 3           # Active is "well placed" for a word when its first product is in the first 3


def rank_rows(platform: str, records: list[dict]) -> list[list]:
    """Connector search records (in the order served) -> [[rank, product id, brand, title, price], ...]."""
    out, seen = [], set()
    for r in records:
        pid = r.get("platform_product_id")
        if not pid or pid in seen:
            continue
        seen.add(pid)
        title = (r.get("title") or "").strip()
        brand = brand_of("" if platform == "snappmarket" else r.get("brand"), title)
        out.append([len(out) + 1, pid, brand, title, r.get("sale_price")])
    return out


def keyword_entry(platform: str, records: list[dict], *, total=None, sponsored=None, url=None) -> dict:
    return {"total": total, "sponsored": sponsored, "url": url, "rows": rank_rows(platform, records)}


def keyword_doc(platform: str, observed_at: str, entries: dict[str, dict], suggestions: list[dict] | None = None,
                location=None) -> dict:
    return {"platform": platform, "observed_at": observed_at, "location": location, "fields": ROW_FIELDS,
            "keywords": entries, "suggestions": suggestions or []}


# ---------------------------------------------------------------- one day
def _rows(entry: dict) -> list[dict]:
    return [dict(zip(ROW_FIELDS, r)) for r in entry.get("rows") or []]


def look(entry: dict) -> dict:
    """What one search word looks like on one shop: Active's places, the leader, who sponsors it, brands in the top 10."""
    rows = _rows(entry)
    own = [r for r in rows if r["brand"] == OWN]
    top = [r for r in rows if r["rank"] <= TOP]
    lead = next((r for r in rows if r["brand"] != OTHER), rows[0] if rows else None)
    counts = Counter(r["brand"] for r in top if r["brand"] != OTHER)
    return {"results": len(rows), "total": entry.get("total"), "sponsored": entry.get("sponsored"),
            "own_best": own[0]["rank"] if own else None, "own_count": len(own),
            "own_top10": sum(1 for r in own if r["rank"] <= TOP),
            "own_titles": [r["title"] for r in own[:3]],
            "leader": lead["brand"] if lead else None, "leader_title": lead["title"] if lead else None,
            "above": sorted({r["brand"] for r in rows if own and r["rank"] < own[0]["rank"] and r["brand"] not in (OWN, OTHER)}),
            "top_brands": [[b, n] for b, n in counts.most_common(6)]}


def opportunity(lk: dict) -> str:
    """A plain label for the buy-or-not research of one word (a lead for a person, not a price quote):

    free_and_weak   nobody sponsors it and Active is not in the first 3 -> the word is worth asking a price for
    free_and_strong nobody sponsors it and Active is already in the first 3 -> buying adds little
    rival_sponsor   another brand bought the sponsored row -> Active is pushed below it
    own_sponsor     Active holds the sponsored row
    absent          no Active product among the results read at all
    """
    sp = lk.get("sponsored")
    if sp and sp == OWN:
        return "own_sponsor"
    if sp:
        return "rival_sponsor"
    if lk["own_best"] is None:
        return "absent"
    return "free_and_strong" if lk["own_best"] <= BUY_WINDOW else "free_and_weak"


# ---------------------------------------------------------------- two days
def _snapshot(doc: dict, keyword: str, run: str) -> dict:
    rows = [{"platform_product_id": r["pid"], "title": r["title"], "brand": r["brand"], "rank": r["rank"],
             "is_sponsored": False} for r in _rows(doc["keywords"][keyword])]
    return {"run_id": run, "at": doc.get("observed_at"), "origin": "LIVE", "rows": rows}


def compare(cur: dict, prev: dict | None) -> list[dict]:
    """One line per search word of `cur`: today's look, yesterday's, and the product-level changes for Active."""
    out = []
    for kw, entry in (cur.get("keywords") or {}).items():
        now = look(entry)
        before = look(prev["keywords"][kw]) if prev and kw in (prev.get("keywords") or {}) else None
        ch = None
        if before is not None:
            ch = kr.changes(_snapshot(prev, kw, "prev"), _snapshot(cur, kw, "cur"))
        out.append({"keyword": kw, "now": now, "before": before, "changes": ch, "opportunity": opportunity(now),
                    "move": (None if before is None or now["own_best"] is None or before["own_best"] is None
                             else before["own_best"] - now["own_best"])})          # + = Active moved up
    return out


def suggestion_changes(cur: dict, prev: dict | None) -> list[dict]:
    """Per typed text: the words the shop suggests today, which are new and which are gone since the day before."""
    old = {s["q"]: s["words"] for s in (prev or {}).get("suggestions") or []}
    out = []
    for s in cur.get("suggestions") or []:
        before = old.get(s["q"])
        out.append({"q": s["q"], "words": s["words"],
                    "new": [w for w in s["words"] if before is not None and w not in before],
                    "gone": [w for w in (before or []) if w not in s["words"]],
                    "own_words": [w for w in s["words"] if OWN in norm(w)],
                    "brand_words": _brand_words(s["words"])})
    return out


def _brand_words(words: list[str]) -> list[list]:
    """Brands that the suggested words name, in the order the shop suggests them (a brand suggested early is searched a lot)."""
    out = []
    for i, w in enumerate(words, 1):
        b = brand_of("", w)
        if b != OTHER and b not in [x[0] for x in out]:
            out.append([b, i])
    return out


# ---------------------------------------------------------------- database
def db_rows(doc: dict) -> list[dict]:
    """keywords-<platform>.json -> keyword_rankings rows."""
    out = []
    for kw, entry in (doc.get("keywords") or {}).items():
        for r in _rows(entry):
            out.append({"platform": doc["platform"], "keyword": kw, "platform_product_id": str(r["pid"]),
                        "title": r["title"], "brand": r["brand"], "rank": r["rank"], "is_sponsored": "false",
                        "observed_at": doc["observed_at"], "source_url": entry.get("url")})
    return out


def store_db(doc: dict, engine=None) -> dict:
    from app.config import DataOrigin
    from app.db import get_engine
    from app.ingestion.runner import ingest_rows
    rows = db_rows(doc)
    if not rows:
        return {"valid": 0, "rejected": 0, "duplicates": 0}
    return ingest_rows(engine or get_engine(), rows, dataset="keyword_rankings", origin=DataOrigin.LIVE,
                       actor="daily_collect", source=f"public:{doc['platform']}:search", platform=doc["platform"])
