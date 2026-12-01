"""Today's brief for the e-commerce manager: what is losing money now, how much, and what waits for a decision.

Built only from the agent's pending drafts (no new judgement here), so every sentence can be traced to a draft."""

from __future__ import annotations

from .agent import ACTION, CHECK, HUMAN, fa, money, when


def build(pending: list[dict], as_of: float, top_n: int = 3) -> dict:
    sized = sorted((d for d in pending if (d.get("impact") or {}).get("toman_per_day")),
                   key=lambda d: -d["impact"]["toman_per_day"])
    total = sum(d["impact"]["toman_per_day"] for d in sized)
    if sized:
        headline = (f"امروز {fa(len(sized))} مشکل همین الان پول از دست می‌دهند؛ روی هم حدود {money(total)} در روز "
                    "(برآورد از روی فروش روزانه و قیمت).")
    else:
        headline = "امروز موردی پیدا نشد که همین الان پول از دست بدهد."
    top = [{"case_id": d["case_id"], "draft_id": d["draft_id"], "toman_per_day": d["impact"]["toman_per_day"],
            "text": f"{d['impact'].get('title') or d['case_id']} — حدود {money(d['impact']['toman_per_day'])} "
                    f"{d['impact']['kind']} در روز"} for d in sized[:top_n]]
    by = {k: sum(d["decision"] == k for d in pending) for k in (ACTION, CHECK, HUMAN)}
    waiting = (f"{fa(len(pending))} پیش‌نویس منتظر تصمیم شماست: {fa(by[ACTION])} پیشنهاد اقدام، "
               f"{fa(by[CHECK])} بررسی تکمیلی و {fa(by[HUMAN])} ارجاع برای بررسی انسانی." if pending
               else "هیچ پیش‌نویسی منتظر تصمیم شما نیست.")
    linked = sum("ارتباط:" in (d.get("reason") or "") for d in pending)
    note = (f"{fa(linked)} مورد به هم مربوط‌اند (همان کالا با همان مشکل در چند جا)؛ بهتر است با هم تصمیم بگیرید."
            if linked else None)
    return {"as_of": as_of, "as_of_label": when(as_of), "headline": headline, "top": top, "waiting": waiting,
            "linked_note": note, "total_toman_per_day": total, "sized": len(sized), "pending": len(pending)}
