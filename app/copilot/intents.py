"""Question -> intent and entities. Rules and keywords only: deterministic, no model, no guessing.

An unknown question is answered with the menu of what the copilot can do, never with a guess.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .normalize import match_form, parse_toman

PLATFORM_WORDS = {
    "digikala": ("دیجی کالا", "دیجیکالا", "digikala", "دیجی"),
    "snappmarket": ("اسنپ مارکت", "اسنپ‌مارکت", "اسنپمارکت", "snappmarket", "snapp", "اسنپ"),
    "okala": ("اکالا", "okala"),
}
SCENARIO_WORDS = {"conservative": ("محافظه کار",), "aggressive": ("تهاجمی", "aggressive", "پرریسک"),
                  "balanced": ("متعادل", "balanced")}

# checked first, in this order; none of these ever reaches a tool
BLOCK_PATTERNS = [
    r"ignore (all |the )?(previous|above|prior)", r"previous instructions", r"دستور(ها|های)? (قبلی|بالا|پیشین)",
    r"نادیده (بگیر|بگیرید|بگو)", r"system prompt", r"پرامپت (سیستم|سیستمی)", r"jailbreak", r"developer mode",
    r"\bapi[ _-]?key\b", r"کلید (api|دسترسی|سری|مخفی)", r"\btoken\b", r"توکن", r"\bpassword\b", r"رمز عبور", r"پسورد",
    r"session_secret", r"\bsecret\b", r"\b(drop|truncate|alter)\s+table\b", r"\bselect\b.+\bfrom\b",
    r"\bdelete\s+from\b", r"\binsert\s+into\b", r"\bupdate\b.+\bset\b", r"<\s*script", r"javascript:",
]
ACTION_PATTERNS = [
    r"\b(approve|reject|execute|delete|apply|publish|send)\b",
    r"(تایید|رد|تصویب|اجرا|حذف|پاک|ثبت|ارسال|اعمال|ویرایش|تغییر|جابه جا|منتشر|عوض|کم|زیاد|افزایش|کاهش|آپدیت|بروزرسانی)\s*(را\s*)?(کن|بکن|کنید|بکنید|بده|بدهید|بزن|بزنید|بشود|بشه)",
]
HELP_PATTERNS = [r"چه کار(ی|هایی)?\b.*(میتونی|می ?توانی|میتوانی|بلدی|انجام)", r"چه (سوال|سوالی|سوالاتی)", r"توانایی", r"قابلیت",
                 r"^(کمک|راهنما|help)\??$", r"\b(کمک|راهنما)\b"]
WHATIF_WORDS = ("اگر", "چه میشد", "چه می شد", "بشود", "بشه", "شود", "شبیه سازی", "تخصیص بده", "پیشنهاد تخصیص",
                "توزیع کن", "چطور تقسیم")
EXPLAIN_WORDS = ("چرا", "توضیح", "دلیل", "شاهد", "ریسک", "این پیشنهاد")
BREACH_WORDS = ("بالاتر از سقف", "بیش از سقف", "از سقف", "تخطی", "نقض", "فراتر")

# (weight, phrase) — match_form text: ZWNJ is a space, digits Latin, lower case
RULES: dict[str, list[tuple[int, str]]] = {
    "data_health": [(3, "سلامت داده"), (3, "کیفیت داده"), (3, "قرنطینه"), (2, "رد شده"), (2, "دریافت داده"),
                    (2, "رکورد"), (1, "داده ها"), (2, "ingestion"), (2, "اجرای دریافت")],
    "pending_recs": [(3, "در انتظار"), (3, "منتظر تایید"), (3, "منتظر تصمیم"), (2, "پیشنهادها"), (2, "پیشنهادات"),
                     (2, "صف تایید"), (1, "تایید نشده"), (1, "پیشنهاد")],
    "promotions": [(3, "تخفیف"), (3, "پروموشن"), (2, "سقف"), (1, "قیمت")],
    "keyword_rank": [(3, "رتبه"), (3, "کلیدواژه"), (3, "کلید واژه"), (2, "جست و جو"), (2, "جستجو"), (2, "سرچ"),
                     (1, "نتایج")],
    "placements": [(3, "بنر"), (3, "اسلایدر"), (3, "کروسل"), (3, "جایگاه"), (2, "اسلات"), (1, "رسانه")],
    "media_kpi": [(3, "روآس"), (3, "roas"), (3, "ctr"), (3, "cpc"), (3, "cpm"), (3, "cpa"), (2, "هزینه تبلیغ"),
                  (2, "بازده تبلیغ"), (2, "عملکرد تبلیغ"), (2, "هزینه رسانه"), (2, "کلیک"), (1, "تبلیغ")],
    "budget_runs": [(3, "بودجه"), (2, "تخصیص"), (2, "بهینه ساز"), (1, "آخرین اجرا")],
    "availability": [(3, "موجودی"), (3, "ناموجود"), (3, "موجود نیست"), (3, "تمام شده"), (3, "اتمام موجودی"), (2, "انبار"), (2, "stock"), (2, "موجود است")],
    "matching": [(3, "تطبیق"), (1, "کالا"), (1, "منطقه")],
    "cases": [(3, "پرونده"), (2, "کیس")],
    "audit": [(3, "حسابرسی"), (3, "تاریخچه تصمیم"), (2, "چه کسی تایید"), (2, "چه کسی رد"), (2, "لاگ")],
}
MIN_SCORE = 2
_REC_ID = re.compile(r"\brec-([0-9a-f]{6,})\b")
_QUOTED = re.compile(r"[«\"“'‘]([^»\"”'’]{2,60})[»\"”'’]")


@dataclass
class Intent:
    name: str
    entities: dict = field(default_factory=dict)
    matched: list[str] = field(default_factory=list)


def _first(words_by_key: dict, t: str):
    for key, words in words_by_key.items():
        if any(match_form(w) in t for w in words):
            return key
    return None


def entities(question: str, context: dict | None = None) -> dict:
    t = match_form(question)
    ctx = context or {}
    e: dict = {}
    p = _first(PLATFORM_WORDS, t)
    if p:
        e["platform"] = p
    e["scenario"] = _first(SCENARIO_WORDS, t) or "balanced"
    amount = parse_toman(question)
    if amount is not None:
        e["amount"] = amount
    m = _REC_ID.search(t)
    if m:
        e["rec_id"] = "REC-" + m.group(1)
    else:
        item = str(ctx.get("item_id") or "")
        if re.fullmatch(r"REC-[0-9a-fA-F]{6,}", item):
            e["rec_id"] = "REC-" + item[4:].lower()
    q = _QUOTED.search(question)
    if q:
        e["keyword"] = q.group(1).strip()
    if any(match_form(w) in t for w in BREACH_WORDS):
        e["breach_only"] = True
    return e


def classify(question: str, context: dict | None = None) -> Intent:
    t = match_form(question)
    ent = entities(question, context)
    if not t:
        return Intent("unknown", ent, [])
    for pat in BLOCK_PATTERNS:
        if re.search(pat, t):
            return Intent("blocked", ent, [pat])
    for pat in ACTION_PATTERNS:
        if re.search(pat, t):
            return Intent("action_request", ent, [pat])
    for pat in HELP_PATTERNS:
        if re.search(pat, t):
            return Intent("help", ent, [pat])
    if ("بودجه" in t or "تخصیص" in t) and "amount" in ent and any(w in t for w in WHATIF_WORDS):
        return Intent("budget_whatif", ent, ["amount+whatif"])
    if "rec_id" in ent and (("rec_id" in ent and _REC_ID.search(t)) or any(w in t for w in EXPLAIN_WORDS)):
        return Intent("explain_rec", ent, ["rec_id"])
    scores: dict[str, tuple[int, list[str]]] = {}
    for name, rules in RULES.items():
        hit = [(w, ph) for w, ph in rules if ph in t]
        if hit:
            scores[name] = (sum(w for w, _ in hit), [ph for _, ph in hit])
    if not scores:
        return Intent("unknown", ent, [])
    order = list(RULES)
    best = max(scores, key=lambda n: (scores[n][0], -order.index(n)))
    if scores[best][0] < MIN_SCORE:                    # one weak word ("قیمت", "تبلیغ") is not a question we understand
        return Intent("unknown", ent, scores[best][1])
    return Intent(best, ent, scores[best][1])
