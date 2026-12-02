"""Observed media placements: who holds each banner, carousel or store slot, and what changed since the last look.

Pure functions (no database, no network); `placement_store.py` reads the rows. A *look* is one recording of one
shop's slots (rows share run_id). Placement types are the ones the media plan uses (app/media/model.py): slider_a/b/c,
carousel, store_banner, keyword, plus "other". These are what was *seen* (typed in from a screenshot, imported, or
collected by a connector that supports it), never what was bought: the plan's price and reach live in app/media.

A slot is (placement type, page, position). Whether a banner is the brand's own is decided from the advertiser
field, falling back to the banner's title, with the same brand list as the market pages.
"""

from __future__ import annotations

from collections import defaultdict

from app.intelligence.brand_market import OWN, brand_of

APPEARED, REMOVED, LOST_TO_RIVAL, WON_FROM_RIVAL = "APPEARED", "REMOVED", "LOST_TO_RIVAL", "WON_FROM_RIVAL"
OBSERVED, NOT_OBSERVED, NO_LOOK = "OBSERVED", "NOT_OBSERVED", "NO_LOOK"


def advertiser(row: dict) -> str | None:
    """The advertiser's brand as the market pages would name it, or None when neither field says."""
    b = brand_of(row.get("advertiser"), row.get("title"))
    return None if b == "سایر/نامشخص" else b


def is_own(row: dict) -> bool:
    return advertiser(row) == OWN


def slot(row: dict) -> tuple:
    return (row["placement_type"], row.get("page") or "", row.get("position"))


def looks(rows: list[dict]) -> dict[str, list[dict]]:
    """{platform: [look, ...]} oldest first; look = {"run_id", "at", "origin", "rows"} (rows ordered by type, page, position)."""
    by_run: dict[tuple, list[dict]] = defaultdict(list)
    for r in rows:
        by_run[(r["platform"], r["run_id"])].append(r)
    out: dict[str, list[dict]] = defaultdict(list)
    for (platform, run_id), rs in by_run.items():
        rs = sorted(rs, key=lambda r: (r["placement_type"], r.get("page") or "", r.get("position") or 0))
        out[platform].append({"run_id": run_id, "at": max(r["observed_at"] for r in rs), "origin": rs[0].get("origin"), "rows": rs})
    for ls in out.values():
        ls.sort(key=lambda x: x["at"])
    return dict(out)


def share(look: dict) -> dict:
    """The brand's slots against all slots seen in one look, in total and per placement type."""
    per: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for r in look["rows"]:
        per[r["placement_type"]][1] += 1
        per[r["placement_type"]][0] += is_own(r)
    own = sum(v[0] for v in per.values())
    total = sum(v[1] for v in per.values())
    return {"slots": total, "own": own, "own_share": round(own / total, 4) if total else None,
            "by_type": {t: {"own": o, "slots": n} for t, (o, n) in sorted(per.items())},
            "unknown_advertiser": sum(1 for r in look["rows"] if advertiser(r) is None)}


def changes(prev: dict, cur: dict) -> list[dict]:
    """Slot-by-slot changes for the brand between two looks of the same shop.

    A slot present in only one look is APPEARED (own banner now) or REMOVED (own banner gone); a slot whose holder
    changed is LOST_TO_RIVAL (was ours) or WON_FROM_RIVAL (is ours now). Slots whose advertiser is unknown on either
    side are not counted as lost or won (an unreadable banner is not evidence).
    """
    old, new = {slot(r): r for r in prev["rows"]}, {slot(r): r for r in cur["rows"]}
    ev = []
    for k, n in new.items():
        o = old.get(k)
        if o is None:
            if is_own(n):
                ev.append({"type": APPEARED, "slot": list(k), "title": n.get("title"), "rival": None})
            continue
        a, b = advertiser(o), advertiser(n)
        if a == b or a is None or b is None:
            continue
        if a == OWN:
            ev.append({"type": LOST_TO_RIVAL, "slot": list(k), "title": n.get("title"), "rival": b})
        elif b == OWN:
            ev.append({"type": WON_FROM_RIVAL, "slot": list(k), "title": n.get("title"), "rival": a})
    for k, o in old.items():
        if k not in new and is_own(o):
            ev.append({"type": REMOVED, "slot": list(k), "title": o.get("title"), "rival": None})
    ev.sort(key=lambda e: (e["type"], [str(x) for x in e["slot"]]))
    return ev


def plan_check(planned: list[dict], look: dict | None) -> list[dict]:
    """Was each planned placement seen with the brand's banner in the latest look?

    planned: [{"platform", "placement", "page"?, "title"?}] (the media plan's items). Without a look nothing can be said
    (NO_LOOK); a slot of that type and page held by the brand is OBSERVED; otherwise NOT_OBSERVED, which is a lead to
    check (the look may not have reached that page), not proof that the placement was not delivered.
    """
    out = []
    for p in planned:
        if look is None:
            out.append({**p, "status": NO_LOOK})
            continue
        hit = [r for r in look["rows"] if r["placement_type"] == p["placement"] and (not p.get("page") or (r.get("page") or "") == p["page"]) and is_own(r)]
        out.append({**p, "status": OBSERVED if hit else NOT_OBSERVED, "seen": [list(slot(r)) for r in hit]})
    return out


def overview(rows: list[dict]) -> list[dict]:
    """Latest look per shop with the brand's share and the changes since the look before (None for the first look)."""
    out = []
    for platform, ls in sorted(looks(rows).items()):
        cur = ls[-1]
        out.append({"platform": platform, "observed_at": cur["at"], "origin": cur["origin"], "looks": len(ls), **share(cur),
                    "changes": changes(ls[-2], cur) if len(ls) > 1 else None})
    return out


def history(ls: list[dict]) -> list[dict]:
    return [{"run_id": x["run_id"], "at": x["at"], "origin": x["origin"], **share(x)} for x in ls]
