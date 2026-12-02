"""Keyword rank tracking: where the brand's products appear for a search word, and what changed since last time.

Pure functions (no database, no network): `app/intelligence/keyword_store.py` reads the rows, this module reasons
about them. A *snapshot* is one collection run of one search word on one shop (rows share run_id); a rank is the
position the shop served, 1 = first. Ranks are only compared inside a window both snapshots cover, and the place
and time of the search matter (a shop may rank by the shopper's location), so a change is a lead for a person, not
proof that something was done to the ranking.
"""

from __future__ import annotations

from collections import defaultdict

from app.intelligence.brand_market import OWN, brand_of

DROP_THRESHOLD = 3          # ranks lost or gained before it is reported as a change (judgement, not fitted)

ENTERED, LEFT, DROPPED, IMPROVED, NEW_LEADER = "ENTERED", "LEFT", "DROPPED", "IMPROVED", "NEW_LEADER"


def is_own(row: dict) -> bool:
    return brand_of(row.get("brand"), row.get("title")) == OWN


def snapshots(rows: list[dict]) -> dict[tuple[str, str], list[dict]]:
    """{(platform, keyword): [snapshot, ...]} oldest first; snapshot = {"run_id", "at", "origin", "rows"} rows by rank.

    A product that appears twice in one snapshot keeps its best rank (a shop may list one product on two pages).
    """
    by_run: dict[tuple, list[dict]] = defaultdict(list)
    for r in rows:
        by_run[(r["platform"], r["keyword"], r["run_id"])].append(r)
    out: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for (platform, keyword, run_id), rs in by_run.items():
        best: dict[str, dict] = {}
        for r in sorted(rs, key=lambda x: x["rank"]):
            best.setdefault(r["platform_product_id"], r)
        ordered = sorted(best.values(), key=lambda x: x["rank"])
        out[(platform, keyword)].append({"run_id": run_id, "at": max(r["observed_at"] for r in rs),
                                         "origin": ordered[0].get("origin"), "rows": ordered})
    for snaps in out.values():
        snaps.sort(key=lambda s: s["at"])
    return dict(out)


def own_summary(snap: dict) -> dict:
    """What the brand looks like in one snapshot."""
    rows = snap["rows"]
    own = [r for r in rows if is_own(r)]
    organic = [r for r in own if not r.get("is_sponsored")]
    lead = rows[0] if rows else None
    return {"results": len(rows), "own_count": len(own),
            "own_best": own[0]["rank"] if own else None,
            "own_best_organic": organic[0]["rank"] if organic else None,
            "own_sponsored": any(r.get("is_sponsored") for r in own),
            "leader_brand": brand_of(lead.get("brand"), lead.get("title")) if lead else None,
            "leader_title": lead["title"] if lead else None,
            "own_top3": sum(1 for r in own if r["rank"] <= 3)}


def changes(prev: dict, cur: dict, *, threshold: int = DROP_THRESHOLD) -> list[dict]:
    """What changed for the brand between two snapshots of the same search word on the same shop.

    Only ranks inside the window both snapshots cover are compared: a product that slid beyond the shorter
    snapshot is not reported as LEFT, because it may simply be past the point where the earlier look stopped.
    """
    depth = min(max((r["rank"] for r in prev["rows"]), default=0), max((r["rank"] for r in cur["rows"]), default=0))
    old = {r["platform_product_id"]: r for r in prev["rows"] if is_own(r)}
    new = {r["platform_product_id"]: r for r in cur["rows"] if is_own(r)}
    ev = []
    for pid, r in new.items():
        o = old.get(pid)
        if o is None:
            if r["rank"] <= depth:
                ev.append({"type": ENTERED, "product": pid, "title": r["title"], "old": None, "new": r["rank"]})
            continue
        move = r["rank"] - o["rank"]
        if move >= threshold:
            ev.append({"type": DROPPED, "product": pid, "title": r["title"], "old": o["rank"], "new": r["rank"]})
        elif -move >= threshold:
            ev.append({"type": IMPROVED, "product": pid, "title": r["title"], "old": o["rank"], "new": r["rank"]})
    for pid, o in old.items():
        if pid not in new and o["rank"] <= depth:
            ev.append({"type": LEFT, "product": pid, "title": o["title"], "old": o["rank"], "new": None})
    a, b = own_summary(prev), own_summary(cur)
    if b["leader_brand"] and b["leader_brand"] != a["leader_brand"] and b["leader_brand"] != OWN:
        ev.append({"type": NEW_LEADER, "product": None, "title": b["leader_title"], "old": a["leader_brand"], "new": b["leader_brand"]})
    ev.sort(key=lambda e: (e["type"], e["old"] or 0, e["new"] or 0, e["title"] or ""))
    return ev


def history(snaps: list[dict]) -> list[dict]:
    """One line per snapshot, oldest first: when, how many results, the brand's best rank."""
    return [{"run_id": s["run_id"], "at": s["at"], "origin": s["origin"], **own_summary(s)} for s in snaps]


def overview(rows: list[dict]) -> list[dict]:
    """Latest snapshot of every (shop, keyword) with the changes since the one before it (None when it is the first)."""
    out = []
    for (platform, keyword), snaps in sorted(snapshots(rows).items()):
        cur = snaps[-1]
        out.append({"platform": platform, "keyword": keyword, "observed_at": cur["at"], "origin": cur["origin"],
                    "snapshots": len(snaps), **own_summary(cur),
                    "changes": changes(snaps[-2], cur) if len(snaps) > 1 else None})
    return out
