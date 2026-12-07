"""Evidence objects: what an answer rests on, with a content hash so a stale or changed record is detectable."""

from __future__ import annotations

import hashlib
import json
from datetime import date, datetime

from .normalize import clean_text


def content_hash(payload) -> str:
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)
    return "sha256:" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]


def sanitize_untrusted(text, limit: int = 200) -> str:
    """Text that came from a web page or a typed field: no control/bidi characters, one line, shortened.
    It is data for the manager to read; nothing in it is ever treated as an instruction."""
    s = clean_text(text, limit=10_000)
    return s if len(s) <= limit else s[: limit - 1] + "…"


def iso(x) -> str | None:
    if isinstance(x, (datetime, date)):
        return x.isoformat()
    return None if x is None else str(x)


def make(source: str, record_id, summary: str, payload=None, *, as_of=None, untrusted: bool = False) -> dict:
    """One piece of evidence. `untrusted` marks text that came from outside (scraped titles, typed words)."""
    return {"id": "", "source": source, "record_id": str(record_id), "as_of": iso(as_of),
            "content_hash": content_hash(payload if payload is not None else summary),
            "untrusted_text": bool(untrusted),
            "summary": sanitize_untrusted(summary, 240) if untrusted else clean_text(summary, 400)}
