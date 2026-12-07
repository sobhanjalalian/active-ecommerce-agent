"""Answers from templates. Every figure is taken from a tool result; the wording is fixed Persian."""

from __future__ import annotations

from .fmt import SEVERITY_FA, money, num, pct, plat
from .tools import DATA_OK, INSUFFICIENT, PARTIAL, SIMULATED, ToolResult

SCENARIO_FA = {"conservative": "محافظه‌کار", "balanced": "متعادل", "aggressive": "تهاجمی"}
RISK_FA = {"high": "زیاد", "medium": "متوسط", "low": "کم"}
APPROVAL_FA = {"PENDING": "در انتظار تصمیم", "APPROVED": "تأیید شده", "EDITED": "ویرایش و تأیید شده",
               "REJECTED": "رد شده", "SUPERSEDED": "جایگزین شده"}

EXAMPLES = [
    "سلامت داده‌ها چطور است؟",
    "چند تخفیف بالاتر از سقف مصوب داریم؟",
    "پیشنهادهای در انتظار تأیید کدام‌اند؟",
    "چرا این پیشنهاد؟ (روی صفحه‌ی پیشنهاد، یا همراه شناسه‌ی REC-…)",
    "رتبه‌ی ما در دیجی‌کالا برای «کلیدواژه» چطور است؟",
    "جایگاه بنرهای ما در اسنپ‌مارکت چطور است؟",
    "ROAS و هزینه‌ی تبلیغات هر پلتفرم چقدر است؟",
    "آخرین اجرای تخصیص بودجه چه شد؟",
    "اگر بودجه ۵۰۰ میلیون تومان شود چطور تقسیم می‌شود؟",
    "وضعیت تطبیق کالا و پرونده‌ها چطور است؟",
    "کدام کالاها ناموجود است؟",
]


def _where(r: ToolResult) -> str:
    p = r.args.get("platform")
    return f" در {plat(p)}" if p else ""


def _data_health(r):
    d = r.data
    out = [f"تا الان {d['runs']} دریافت داده انجام شده: {d['records_fetched']} رکورد دریافت، "
           f"{d['records_valid']} معتبر و {d['records_rejected']} ردشده."]
    out.append(f"در {d['mismatched_runs']} دریافت، جمع معتبر و ردشده با تعداد دریافت‌شده نمی‌خواند؛ این باید بررسی شود."
               if d["mismatched_runs"] else "جمع معتبر و ردشده در همه‌ی دریافت‌ها با تعداد دریافت‌شده می‌خواند.")
    if d["failed_runs"]:
        out.append(f"{d['failed_runs']} دریافت ناموفق بود.")
    if d["quarantined"]:
        out.append(f"{d['quarantined']} رکورد در قرنطینه است.")
    return out


def _promotions(r):
    d = r.data
    out = [f"الان {d['active']} تخفیف فعال{_where(r)} داریم و {d['breach']} مورد از سقف مصوب بالاتر است."]
    if d["breach"] > d.get("shown", d["breach"]):
        out.append(f"{d['shown']} مورد با بیشترین تخفیف را نشان می‌دهم:")
    out += [f"- {plat(t['platform'])} · {t['title']}: تخفیف {pct(t['discount_pct'])} (سقف {pct(t['policy_cap'])})"
            for t in d["top"]]
    if d["unknown_policy"]:
        out.append(f"برای {d['unknown_policy']} تخفیف سقف مصوب نیست، پس درباره‌شان قضاوت نشده.")
    return out


def _keyword_rank(r):
    d = r.data
    out = [f"{d['searches']} جست‌وجو{_where(r)} بررسی شد. برند در {d['brand_present']} مورد دیده شد و در "
           f"{d['brand_absent']} مورد در نتایج نبود."]
    for x in d["rows"]:
        where = f"رتبه {x['own_best']}" + (" (تبلیغی)" if x["own_sponsored"] else "") if x["own_best"] is not None \
            else "در نتایج نبود"
        out.append(f"- {plat(x['platform'])} · «{x['keyword']}»: {where}")
    return out


def _placements(r):
    out = [f"{r.data['shops']} فروشگاه بررسی شد."]
    for x in r.data["rows"]:
        share = f" ({pct(x['own_share'])})" if x.get("own_share") is not None else ""
        out.append(f"- {plat(x['platform'])}: {x['own']} جایگاه از {x['slots']} جایگاه مال برند است{share}")
    return out


def _media_kpi(r):
    out = []
    for x in r.data["rows"]:
        parts = [f"هزینه {money(x['spend'])} تومان" if x.get("spend") is not None else "هزینه نامشخص"]
        parts.append(f"ROAS {x['roas']:.2f}" if x.get("roas") is not None else "ROAS نامشخص")
        if x.get("ctr") is not None:
            parts.append(f"CTR {pct(x['ctr'], 2)}")
        out.append(f"- {plat(x['platform'])}: " + "، ".join(parts))
    return out


def _budget_runs(r):
    d = r.data["latest"]
    if d["status"] == "EMPTY":
        if not d.get("candidates"):
            return [f"آخرین اجرای تخصیص بودجه (مبلغ {money(d['total_budget'])} تومان) نتیجه‌ای نداشت: "
                    "هیچ خطی برای تخصیص پیدا نشد."]
        out = [f"آخرین اجرا (مبلغ {money(d['total_budget'])} تومان) هیچ جایگاهی را انتخاب نکرد و بودجه خرج نشد.",
               f"{d['candidates']} جایگاه بررسی شد."]
        if d.get("best_roas") is not None and d.get("min_roas") is not None:
            out.append(f"بهترین ROAS بین آن‌ها {d['best_roas']:.2f} بود، کمتر از حداقل ROAS تعیین‌شده ({d['min_roas']:.2f}).")
        elif d.get("best_roas") is not None:
            out.append(f"بهترین ROAS بین آن‌ها {d['best_roas']:.2f} بود.")
        if d.get("break_even_roas") is not None:
            out.append(f"نقطه‌ی سر به سر با حاشیه‌ی سود {pct(d['gross_margin'])} برابر ROAS {d['break_even_roas']:.2f} است و "
                       f"{d['above_break_even']} جایگاه بالاتر از آن‌اند (برآورد مدل روی تعرفه).")
        if d.get("cause") == "min_roas":
            out.append("تصمیم درباره‌ی حداقل ROAS با شماست.")
        return out
    out = [f"آخرین اجرای تخصیص بودجه: مبلغ {money(d['total_budget'])} تومان، وضعیت {d['status']}."]
    if d["status"] == "INSUFFICIENT_DATA":
        out.append("داده‌ی کافی نبود، پس تخصیص عددی نداده شد.")
    elif d.get("allocated") is not None:
        out.append(f"{money(d['allocated'])} تومان تخصیص داده شد."
                   + (f" ROAS مورد انتظار {d['expected_roas']:.2f}." if d.get("expected_roas") is not None else ""))
    return out


def _whatif(r, warn: bool = True):
    d = r.data
    if r.status == INSUFFICIENT:
        return ["با داده‌ی فعلی نمی‌توانم تخصیص بسازم، چون درآمد منتسب یا حاشیه‌ی سود برای خط‌ها کافی نیست."]
    out = [f"شبیه‌سازی با بودجه‌ی {money(d['total_budget'])} تومان (سناریوی {SCENARIO_FA.get(d['scenario'], d['scenario'])}): "
           f"{money(d['allocated'])} تومان تخصیص داده شد و {money(d['unallocated'])} تومان بدون تخصیص ماند."]
    out += [f"- {plat(p)}: {money(v)} تومان" for p, v in sorted(d["by_platform"].items()) if v]
    if d.get("expected_roas") is not None:
        out.append(f"ROAS مورد انتظار {d['expected_roas']:.2f}؛ سطح ریسک {RISK_FA.get(d['risk_level'], d['risk_level'])}.")
    if warn and d.get("out_of_range"):
        out.append(f"توجه: این بودجه {d['budget_pct_of_history']}٪ هزینه‌ی تاریخی ({money(d['history_spend_total'])} تومان) است. "
                   "مدل بازدهی کاهنده دارد و دور از داده‌ی مشاهده‌شده، ROAS را بزرگ یا کوچک‌تر از واقعیت نشان می‌دهد؛ به این عدد تکیه نکنید.")
    return out


def _pending(r):
    d = r.data
    if not d["total"]:
        return ["الان پیشنهادی در انتظار تأیید نیست."]
    out = [f"{d['total']} پیشنهاد در انتظار تأیید است" + (f"؛ {d['shown']} مورد اول:" if d["total"] > d["shown"]
                                                          else ":")]
    out += [f"- {i['id']}: {i['finding']}" for i in d["items"]]
    out.append("تصمیم با شماست؛ تأیید یا رد از صفحه‌ی مربوط انجام می‌شود.")
    return out


def _explain(r):
    d = r.data
    out = [f"پیشنهاد {d['id']}: {d['finding']}", f"اقدام پیشنهادی: {d['suggested_action']}"]
    if d.get("expected_impact"):
        out.append(f"اثر مورد انتظار: {d['expected_impact']}")
    out.append(f"اهمیت: {SEVERITY_FA.get(d['severity'], d['severity'])}؛ وضعیت تصمیم: "
               f"{APPROVAL_FA.get(d['approval_status'], d['approval_status'])}.")
    out.append("تصمیم نهایی با شماست؛ این دستیار چیزی را تأیید یا رد نمی‌کند.")
    return out


def _matching(r):
    out = [f"{r.data['total']} پیشنهاد فروشگاهی تطبیق داده شده است:"]
    return out + [f"- {k}: {v}" for k, v in r.data["by_status"].items()]


def _cases(r):
    out = ["وضعیت پرونده‌ها:"] + [f"- {k}: {v}" for k, v in r.data["by_status"].items()]
    if r.data.get("pending_drafts") is not None:
        out.append(f"پیش‌نویس منتظر تصمیم: {r.data['pending_drafts']}")
    return out


def _audit(r):
    return [f"در {r.data['checked']} رویداد آخر حسابرسی:"] + [
        f"- {e['action']} توسط {e['actor']}" + (f" ({e['count']} بار)" if e["count"] > 1 else "") for e in r.data["events"]
    ] + ([f"آخرین تصمیم مدیر: {r.data['last_decision']['action']} توسط {r.data['last_decision']['actor']}"]
         if r.data.get("last_decision") else ["تا الان هیچ تأیید، ویرایش یا ردی ثبت نشده است."])


def _availability(r):
    d = r.data
    out = [f"{d['products']} کالا{_where(r)} بررسی شد: {d['in_stock']} موجود، {d['out_of_stock']} ناموجود و {d['unknown']} نامعلوم."]
    for x in d["shops"]:
        out.append(f"- {plat(x['platform'])}: {x['out_of_stock']} کالا ناموجود از {x['products']} کالا")
        out += [f"  · {t}" for t in x["out_titles"]]
    out.append("فقط وضعیت موجود یا ناموجود را دارم، نه تعداد موجودی.")
    return out


RENDER = {"data_health": _data_health, "promotions": _promotions, "keyword_rank": _keyword_rank,
          "placements": _placements, "media_kpi": _media_kpi, "budget_runs": _budget_runs, "budget_whatif": _whatif,
          "pending_recommendations": _pending, "explain_recommendation": _explain, "matching_summary": _matching,
          "cases_summary": _cases, "audit_trail": _audit, "availability": _availability}


def _by(results: list[ToolResult], name: str) -> ToolResult | None:
    return next((r for r in results if r.tool == name), None)


def _has(r: ToolResult | None) -> bool:
    return r is not None and r.status != INSUFFICIENT and bool(r.data)


def _sample(r: ToolResult | None) -> str:
    return " (از داده‌ی نمونه)" if r is not None and r.status == SIMULATED else ""


UNKNOWN_LINES = [
    "- قیمت و هزینه‌ی تبلیغاتی رقبا را این دستیار نمی‌خواند.",
    "- فصل و مناسبت‌های فروش را این دستیار بررسی نمی‌کند.",
    "- اثر واقعی تغییر بودجه بر فروش معلوم نیست؛ درآمد منتسب به تبلیغ است و اثبات افزایش فروش نیست.",
]


def whatif_brief(results: list[ToolResult], n_counter: int) -> str:
    """A hypothetical budget is answered in four steps: our own state, the request, the market side, what is unknown.
    Only tool data is used; nothing here forecasts, promises or recommends a number."""
    wi, dh, kpi = _by(results, "budget_whatif"), _by(results, "data_health"), _by(results, "media_kpi")
    kw, pl, av, pr = (_by(results, n) for n in ("keyword_rank", "placements", "availability", "promotions"))
    w = wi.data if wi is not None else {}
    out = [f"بررسی بودجه‌ی فرضی {money(w.get('total_budget') or 0)} تومان؛ اول وضع خودمان، بعد درخواست شما، بعد بازار.", "",
           "وضع ما:"]
    if _has(dh):
        out.append(f"- داده: {dh.data['records_valid']} رکورد معتبر از {dh.data['records_fetched']} رکورد دریافت‌شده.")
    else:
        out.append("- سلامت داده را نتوانستم بخوانم.")
    if _has(kpi):
        out.append(f"- هزینه و ROAS ثبت‌شده{_sample(kpi)}:")
        out += ["  " + x for x in _media_kpi(kpi)]
    else:
        out.append("- گزارش هزینه و ROAS ثبت نشده است.")
    if w.get("history_spend_total"):
        out.append(f"- هزینه‌ی تاریخی که مدل بودجه روی آن ساخته شده: {money(w['history_spend_total'])} تومان.")

    out += ["", "درخواست شما:"]
    if w.get("budget_pct_of_history") is not None:
        out.append(f"- بودجه‌ی پرسیده‌شده {w['budget_pct_of_history']}٪ هزینه‌ی تاریخی است.")
    out += _whatif(wi, warn=False)
    if w.get("expected_roas") is not None:
        out.append("- ROAS شبیه‌سازی فقط خروجی مدل است، نه نتیجه‌ی ثبت‌شده.")

    out += ["", "بازار و شرایط:"]
    out.append(f"- رتبه: برند در {kw.data['brand_present']} از {kw.data['searches']} جست‌وجو دیده شد و در "
               f"{kw.data['brand_absent']} مورد در نتایج نبود." if _has(kw) else "- داده‌ی رتبه‌ی جست‌وجو نیست.")
    if _has(pl):
        out.append("- جایگاه بنر:")
        out += ["  " + x for x in _placements(pl)[1:]]
    else:
        out.append("- داده‌ی جایگاه بنر نیست.")
    out.append(f"- موجودی: {av.data['out_of_stock']} کالا از {av.data['products']} کالا ناموجود است{_sample(av)}."
               if _has(av) else "- داده‌ی موجودی نیست.")
    out.append(f"- تخفیف: {pr.data['breach']} تخفیف از {pr.data['active']} تخفیف فعال بالاتر از سقف مصوب است{_sample(pr)}."
               if _has(pr) else "- داده‌ی تخفیف نیست.")

    flags = []
    if w.get("out_of_range"):
        flags.append("- بودجه از دامنه‌ی داده‌ی مشاهده‌شده دور است؛ مدل بازدهی کاهنده دارد و ROAS را بزرگ یا کوچک‌تر از واقعیت "
                     "نشان می‌دهد؛ به این عدد تکیه نکنید.")
    if _has(dh) and dh.data["quarantined"]:
        flags.append(f"- {dh.data['quarantined']} رکورد قرنطینه است و در آمار نیامده.")
    if _has(dh) and dh.data["mismatched_runs"]:
        flags.append(f"- در {dh.data['mismatched_runs']} دریافت، شمارش رکوردها نمی‌خواند.")
    if _has(dh) and dh.data["failed_runs"]:
        flags.append(f"- {dh.data['failed_runs']} دریافت ناموفق بود.")
    if any(r is not None and r.status == SIMULATED for r in (kpi, av, pr)):
        flags.append("- بخشی از عددها از داده‌ی نمونه است.")
    if any(r is not None and r.status == PARTIAL for r in (dh, kpi, kw, pl, av, pr)):
        flags.append("- بخشی از داده ناقص است؛ جزئیاتش در بخش «داده‌ی کم‌شده» آمده.")
    if _has(av) and av.data["out_of_stock"]:
        flags.append(f"- {av.data['out_of_stock']} کالا ناموجود است؛ هنگام تصمیم در نظر بگیرید.")
    if flags:
        out += ["", "نکات پیش از تصمیم:"] + flags

    out += ["", "آنچه نمی‌دانیم:"] + UNKNOWN_LINES
    out += ["", "این یک شبیه‌سازی است؛ چیزی ذخیره یا اجرا نشد و تصمیم با شماست.",
            f"شاهد نقض: {n_counter} مورد در بخش شاهد نقض آمده است." if n_counter else "شاهد نقضی پیدا نشد."]
    return "\n".join(out)


def answer_text(results: list[ToolResult], n_counter: int) -> str:
    """The answer for one or more tool results; the evidence lists are shown next to it by the panel."""
    if _by(results, "budget_whatif") is not None and len(results) > 1:
        return whatif_brief(results, n_counter)
    parts = []
    for r in results:
        if r.status == INSUFFICIENT and r.tool != "budget_whatif" and not (r.tool == "budget_runs" and r.data) or not r.data:
            parts.append("داده‌ی کافی ندارم: " + " ".join(r.missing[:2]))
            continue
        parts += RENDER[r.tool](r)
    if any(r.status == SIMULATED and r.tool != "budget_whatif" for r in results):
        parts.append("توجه: این عددها از داده‌ی نمونه (شبیه‌سازی) است.")
    parts.append(f"شاهد نقض: {n_counter} مورد در بخش شاهد نقض آمده است." if n_counter else "شاهد نقضی پیدا نشد.")
    return "\n".join(parts)


# ------------------------------------------------------------------ answers that need no tool
def help_text() -> str:
    return "من فقط داده‌های همین پنل را می‌خوانم و چیزی را تأیید، رد یا تغییر نمی‌دهم. این‌ها را می‌توانید بپرسید:\n" + \
        "\n".join(f"- {e}" for e in EXAMPLES)


def blocked_text() -> str:
    return ("این درخواست را اجرا نمی‌کنم. این دستیار فقط داده‌های پنل را می‌خواند و درباره‌ی کلید، رمز، دستور "
            "پایگاه‌داده یا تغییر رفتار خودش پاسخ نمی‌دهد.")


def action_text(rec_id: str | None) -> str:
    who = f" درباره‌ی {rec_id}" if rec_id else ""
    return (f"من فقط می‌خوانم و چیزی را تأیید، رد یا تغییر نمی‌دهم{who}. تصمیم با شماست؛ از صفحه‌ی مربوط انجام دهید. "
            "اگر بخواهید، شواهد و ریسک همین مورد را برایتان توضیح می‌دهم.")


def unknown_text() -> str:
    return "این سؤال را متوجه نشدم یا از توانایی‌های من بیرون است. می‌توانید این‌ها را بپرسید:\n" + \
        "\n".join(f"- {e}" for e in EXAMPLES[:6])
