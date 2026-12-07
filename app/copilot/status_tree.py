"""The project-status tree shown in the assistant panel: area -> item, every line read from the system.

No sentence here is typed by hand with a number in it. Each item's text is the first evidence line of one of the
copilot's own read-only tools (the same ones that answer questions), so a number in the tree is a number a tool read,
and the item carries that tool's honest status (DATA_OK / PARTIAL / INSUFFICIENT_DATA / SIMULATED). A tool that fails
or has no data becomes an item that says so; it never breaks the tree. Areas follow the app's menu, so a click on an
item opens the page where the same data lives.
"""

from __future__ import annotations

from . import tools

# area id, Persian title, [(tool, item label)]
AREAS = [
    ("media_budget", "رسانه و بودجه", [("budget_runs", "تخصیص بودجه"), ("media_kpi", "عملکرد تبلیغات"), ("placements", "جایگاه بنرها")]),
    ("market", "بازار و رقبا", [("keyword_rank", "رتبه‌ی کلیدواژه‌ها")]),
    ("promo_stock", "تخفیف و موجودی", [("promotions", "تخفیف‌ها"), ("availability", "موجودی کالا"), ("matching_summary", "تطبیق کالا")]),
    ("operations", "عملیات", [("pending_recommendations", "پیشنهادهای منتظر تأیید"), ("cases_summary", "پرونده‌ها"), ("data_health", "دریافت داده")]),
]
MISSING_FA = "خواندن این بخش ممکن نشد."
ROUTE = {"pending_recommendations": "approvals"}   # the tool links to the dashboard; the queue page is the better target


def _item(tool: str, label: str, be) -> dict:
    try:
        r = tools.run_tool(tool, be)
    except Exception:                                  # a broken read must not break the whole tree
        return {"tool": tool, "label": label, "status": tools.INSUFFICIENT, "text": MISSING_FA, "note": None, "route": None}
    text = r.evidence[0]["summary"] if r.evidence and r.status != tools.INSUFFICIENT else (r.missing[0] if r.missing else MISSING_FA)
    note = r.missing[0] if r.evidence and r.missing and r.status != tools.INSUFFICIENT else None
    return {"tool": tool, "label": label, "status": r.status, "text": text, "note": note,
            "route": ROUTE.get(tool) or (r.links[0]["route"] if r.links else None)}


def build(be) -> dict:
    groups = []
    for gid, title, items in AREAS:
        nodes = [_item(t, label, be) for t, label in items]
        groups.append({"id": gid, "title": title, "status": tools.worst(n["status"] for n in nodes), "items": nodes})
    try:
        as_of = be.as_of()
    except Exception:
        as_of = None
    return {"as_of": as_of, "groups": groups}
