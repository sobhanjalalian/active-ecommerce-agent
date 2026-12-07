"""A small Persian knowledge base for "how does this system work" questions (data/bot_knowledge.json).

Every entry has a source file in docs/ and carries no figures, so it cannot invent a number. It is consulted only when no
data intent matched (see service.ask): a question about live data always goes to a tool, never to this file.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from .normalize import match_form

PATH = Path(__file__).resolve().parents[2] / "data" / "bot_knowledge.json"
MIN_SCORE = 4                      # two keyword hits, or the whole question


@lru_cache(maxsize=1)
def load(path: str | None = None) -> tuple[dict, ...]:
    try:
        data = json.loads(Path(path or PATH).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ()
    return tuple(e for e in data if isinstance(e, dict) and all(e.get(k) for k in ("id", "question", "answer_fa", "source")))


def match(question: str, entries=None) -> dict | None:
    t = match_form(question)
    best, best_score = None, 0
    for e in (load() if entries is None else entries):
        score = sum(2 for k in e.get("keywords", []) if match_form(k) in t)
        if match_form(e["question"]).rstrip("؟?") in t:
            score += 4
        if score > best_score:
            best, best_score = e, score
    return best if best_score >= MIN_SCORE else None
