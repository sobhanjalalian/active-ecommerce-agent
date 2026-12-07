"""Why a media plan chose nothing, read from the plan's own stored numbers (no model, no guess).

Used by the media agent (the pending recommendation) and by the manager copilot (the answer), so both say the same.
"""

from __future__ import annotations


def explain_empty(chosen: dict, min_roas: float | None = None) -> dict:
    """`chosen` is the stored scenario of a plan whose status is EMPTY; `min_roas` the minimum the manager set.

    break-even ROAS = 1 / gross margin: below it a banner costs more than the margin it brings (revenue x margin < price).
    """
    cands = [x for x in (chosen.get("not_selected") or [])
             if isinstance(x, dict) and x.get("available", True) and isinstance(x.get("roas"), (int, float))]
    gm = chosen.get("gross_margin")
    be = (1 / gm) if isinstance(gm, (int, float)) and gm > 0 else None
    best = max((x["roas"] for x in cands), default=None)
    top = sorted(cands, key=lambda x: -x["roas"])[:3]
    above = [x for x in cands if be is not None and x["roas"] > be]
    floor_is_cause = bool(min_roas) and best is not None and best < min_roas
    return {
        "candidates": len(cands),
        "best_roas": best,
        "min_roas": min_roas if min_roas else None,
        "gross_margin": gm if isinstance(gm, (int, float)) else None,
        "break_even_roas": round(be, 2) if be is not None else None,
        "above_break_even": len(above) if be is not None else None,
        "cause": "min_roas" if floor_is_cause else "other",
        "top": [{"item_id": x.get("item_id"), "title": x.get("title"), "platform": x.get("platform"),
                 "roas": round(x["roas"], 2)} for x in top],
    }
