"""ask(): the whole flow. Question -> intent -> read-only tools -> evidence -> template answer -> number check."""

from __future__ import annotations

import logging
import uuid

from . import compose, intents, knowledge, note
from . import evidence as ev
from .normalize import MAX_QUESTION, clean_text
from .ratelimit import RateLimiter
from .tools import (ALLOWLIST, DATA_OK, INSUFFICIENT, OUT_OF_SCOPE, PARTIAL, ToolNotAllowed, ToolResult, run_tool,
                    worst)
from .verify import allowed_numbers, stray_numbers

log = logging.getLogger("active.copilot")
MODE = "deterministic"
LIMITER = RateLimiter(max_calls=20, window_s=60)


class RateLimited(Exception):
    pass


def _plan(i: intents.Intent) -> list[tuple[str, dict]]:
    e = i.entities
    return {
        "data_health": [("data_health", {})],
        "pending_recs": [("pending_recommendations", {})],
        "explain_rec": [("explain_recommendation", {"rid": e.get("rec_id")})],
        "promotions": [("promotions", {"platform": e.get("platform"), "breach_only": bool(e.get("breach_only"))})],
        "keyword_rank": [("keyword_rank", {"platform": e.get("platform"), "keyword": e.get("keyword")})],
        "placements": [("placements", {"platform": e.get("platform")})],
        "media_kpi": [("media_kpi", {"platform": e.get("platform")})],
        "budget_runs": [("budget_runs", {})],
        # a what-if is never answered alone: our own state first, then the request, then what the market side shows
        "budget_whatif": [("data_health", {}), ("media_kpi", {}),
                          ("budget_whatif", {"total_budget": e.get("amount"), "scenario": e.get("scenario", "balanced")}),
                          ("keyword_rank", {}), ("placements", {}), ("availability", {}), ("promotions", {})],
        "matching": [("matching_summary", {})],
        "cases": [("cases_summary", {})],
        "audit": [("audit_trail", {})],
        "availability": [("availability", {"platform": e.get("platform")})],
    }.get(i.name, [])


def _status(intent: intents.Intent, results: list[ToolResult]) -> str:
    """One status for the answer. In a what-if the context sections may lack data without spoiling the simulation."""
    if intent.name != "budget_whatif":
        return worst(r.status for r in results)
    return worst((r.status if r.tool == "budget_whatif" or r.status != INSUFFICIENT else PARTIAL) for r in results)


def _run(name: str, args: dict, backend) -> ToolResult:
    try:
        return run_tool(name, backend, **args)
    except ToolNotAllowed:
        raise
    except Exception:                                   # never show an exception (it can hold SQL or paths)
        log.exception("copilot tool %s failed", name)
        return ToolResult(name, args, status=INSUFFICIENT,
                          missing=["خواندن این بخش از داده الان ممکن نشد."])


def _renumber(items: list[dict], prefix: str) -> list[dict]:
    return [{**x, "id": f"{prefix}{n}"} for n, x in enumerate(items, 1)]


def _dedupe(seq):
    seen, out = set(), []
    for x in seq:
        k = x if isinstance(x, str) else (x["label"], x["route"])
        if k not in seen:
            seen.add(k)
            out.append(x)
    return out


def ask(question: str, context: dict | None, user_key: str, backend, *, limiter: RateLimiter | None = None,
        audit=None) -> dict:
    """`audit`, if given, is called with one event dict (it may write to the app's own audit log)."""
    request_id = uuid.uuid4().hex[:12]
    if not (limiter or LIMITER).allow(user_key or "anonymous"):
        raise RateLimited()
    q = clean_text(question, MAX_QUESTION)
    ctx = {k: clean_text(v, 80) for k, v in (context or {}).items() if k in ("page", "item_id") and v}
    intent = intents.classify(q, ctx)
    out = {"request_id": request_id, "mode": MODE, "as_of": None, "status": OUT_OF_SCOPE, "answer": "",
           "evidence": [], "counter_evidence": [], "missing_data": [], "tools_used": [], "links": [], "warnings": [],
           "decision_note": ""}

    kb = knowledge.match(q) if intent.name == "unknown" else None
    if kb:                                              # "how does the system work": answered from docs/, never from data
        out["status"] = DATA_OK
        out["answer"] = kb["answer_fa"]
        out["evidence"] = _renumber([ev.make(kb["source"], kb["id"], f"{kb['question']} ({kb['source']})", kb)], "e")
        out["counter_evidence"] = _renumber([ev.make(kb["source"], kb["id"],
                                                     "این جواب از مستندات پروژه است، نه از داده‌ی زنده‌ی پنل", kb["id"])], "c")
        out["tools_used"] = [{"name": "knowledge_base", "args": {"id": kb["id"]}, "ms": 0.0}]
    elif intent.name in ("blocked", "action_request", "unknown", "help"):
        out["answer"] = {"blocked": compose.blocked_text, "unknown": compose.unknown_text, "help": compose.help_text,
                         "action_request": lambda: compose.action_text(intent.entities.get("rec_id"))}[intent.name]()
        if intent.name == "help":
            out["status"] = DATA_OK
            out["evidence"] = _renumber([ev.make("copilot.allowlist", "tools", "ابزارهای فقط‌خواندنی دستیار",
                                                 sorted(ALLOWLIST))], "e")
        if intent.name == "action_request":
            out["links"] = [{"label": "باز کردن صفحه‌ی مربوط", "route": "dashboard"}]
    else:
        results = [_run(n, a, backend) for n, a in _plan(intent)]
        out["status"] = _status(intent, results)
        out["evidence"] = _renumber([x for r in results for x in r.evidence], "e")
        out["counter_evidence"] = _renumber([x for r in results for x in r.counter], "c")
        out["missing_data"] = _dedupe([m for r in results for m in r.missing])
        out["links"] = _dedupe([lk for r in results for lk in r.links])
        out["tools_used"] = [{"name": r.tool, "args": r.args, "ms": r.ms} for r in results]
        out["answer"] = compose.answer_text(results, len(out["counter_evidence"]))
        allowed = allowed_numbers([r.data for r in results], out["evidence"], out["counter_evidence"],
                                  out["missing_data"], extra=(len(out["evidence"]), len(out["counter_evidence"]),
                                                              len(out["missing_data"])))
        stray = stray_numbers(out["answer"], allowed)
        if stray:                                       # a bug in a template: say so, do not hide it
            log.error("copilot answer has numbers no tool produced: %s", stray)
            out["warnings"].append("بعضی عددهای این پاسخ را نتوانستم با داده‌ی ابزارها تطبیق بدهم؛ به آن‌ها اعتماد نکنید.")
            out["status"] = worst([out["status"], "PARTIAL"])
        try:
            out["as_of"] = backend.as_of()
        except Exception:
            log.exception("copilot as_of failed")
    out["decision_note"] = note.build(q, out, ctx.get("page"))
    if audit is not None:
        try:
            audit({"request_id": request_id, "question": q[:300], "intent": "knowledge" if kb else intent.name, "mode": MODE,
                   "status": out["status"], "tools": [t["name"] for t in out["tools_used"]],
                   "warnings": len(out["warnings"])})
        except Exception:
            log.exception("copilot audit failed")
    return out
