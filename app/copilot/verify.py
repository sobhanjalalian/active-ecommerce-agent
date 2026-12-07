"""Numeric faithfulness: every figure in an answer must come from a tool result.

An answer built by compose.py only inserts values taken from tool data, so this check is the safety net
for the deterministic path and the gate for any model-written text added later.
"""

from __future__ import annotations

import json

from .normalize import numbers_in


def _variants(n: float) -> set[float]:
    out = {round(n, 2), round(n, 1), float(round(n))}
    if abs(n) <= 1.5:                                  # ratios are shown as percentages
        out |= {round(n * 100, 2), round(n * 100, 1), float(round(n * 100))}
    return out


def allowed_numbers(*sources, extra: tuple = ()) -> set[float]:
    out: set[float] = set()
    for src in sources:
        text = src if isinstance(src, str) else json.dumps(src, ensure_ascii=False, default=str)
        for n in numbers_in(text, skip_identifiers=False):
            out |= _variants(n)
    for n in extra:
        out |= _variants(float(n))
    return out


def stray_numbers(answer: str, allowed: set[float]) -> list[float]:
    """Numbers in `answer` that no tool produced (identifiers, dates and clock times are not figures)."""
    bad = []
    for n in numbers_in(answer):
        if not ({round(n, 2), round(n, 1), float(round(n))} & allowed):
            bad.append(n)
    return sorted(set(bad))
