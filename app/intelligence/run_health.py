"""What went wrong in one run of the daily web scraping, in plain Persian, and what to do about it (pure; no I/O).

Every part of a run (shelves and search ranks per shop, banners per shop, active.ir, the comparison) leaves an
*outcome*: {part, platform, status, error, rows, keywords}. `issues()` turns outcomes into *issues* by fixed rules:

  code            when                                                   who fixes it
  SITE_DOWN       the site did not answer / answered 5xx / timed out     the run itself: one retry a few minutes later
  RATE_LIMITED    the site said «too many requests» (429)                the run itself: one retry, slower
  ERROR           any other failure (4xx, unexpected answer)             the run itself: one retry; then a person
  SITE_CHANGED    the answer no longer has the shape the parser expects  a programmer (parser), the manager is told
  LOGIN_NEEDED    401/403: the page needs a signed-in session            nobody forces it; known cases are only noted
  ROBOTS_BLOCKED  robots.txt forbids the page                            nobody forces it; the manager decides
  EMPTY           the part ran but brought nothing                       one retry; then a person checks the site
  LOW_VOLUME      less than half of what the previous run brought        a person compares with the site
  UNKNOWN_BRANDS  many banners whose brand could not be read             a programmer adds the brand's spelling
  NO_FRESH_RUN    no successful run for more than STALE_HOURS            the manager (computer off? task removed?)

An issue the run fixed by itself is kept with `resolved: true` (it is history, not a task). The market agent sends
only unresolved issues with severity medium or high to the manager's approval queue.
"""

from __future__ import annotations

import json

SITE_FA = {"okala": "اکالا", "digikala": "دیجی‌کالا", "snappmarket": "اسنپ‌مارکت", "active": "سایت اکتیو", "all": "همه‌ی سایت‌ها"}
PART_FA = {"brands": "قفسه، قیمت و جست‌وجو", "banners": "بنرها", "active_site": "فهرست محصولات اکتیو", "compare": "مقایسه با روز قبل"}
RETRYABLE = {"SITE_DOWN", "RATE_LIMITED", "ERROR", "EMPTY"}
KNOWN_LOGIN = {("banners", "snappmarket")}       # Snapp Market's home banners need a session token: expected, not news
LOW_VOLUME = 0.5                                  # today below half of the previous run
MIN_ROWS_FOR_VOLUME = 10                          # too few rows before: no volume check
UNKNOWN_SHARE = 0.3                               # share of brand banners whose brand is unknown
STALE_HOURS = 30                                  # one missed day is a problem; a late run is not
SEVERITY_RANK = {"high": 0, "medium": 1, "low": 2}

_STATUS_CODE = {"TEMPORARILY_UNAVAILABLE": "SITE_DOWN", "RATE_LIMITED": "RATE_LIMITED", "AUTH_REQUIRED": "LOGIN_NEEDED",
                "UNSUPPORTED": "ROBOTS_BLOCKED", "PARSE_ERROR": "SITE_CHANGED", "ERROR": "ERROR", "NOT_CONFIGURED": "ERROR"}


def classify(e: BaseException) -> tuple[str, str]:
    """(status, reason) of a failure: a connector status name, PARSE_ERROR, or ERROR."""
    from app.connectors.base import ParseError
    from app.connectors.http import CollectionError
    if isinstance(e, CollectionError):
        return e.status, e.reason
    if isinstance(e, (ParseError, json.JSONDecodeError, KeyError, IndexError, TypeError)):
        return "PARSE_ERROR", f"{type(e).__name__}: {e}"
    return "ERROR", f"{type(e).__name__}: {e}"


def outcome(part: str, platform: str, status: str = "ok", error: str | None = None, rows: int = 0,
            keywords: int = 0, **extra) -> dict:
    return {"part": part, "platform": platform, "status": status, "error": (error or "")[:400] or None,
            "rows": int(rows or 0), "keywords": int(keywords or 0), **extra}


def counts(outcomes: list[dict]) -> dict[str, int]:
    return {f"{o['part']}:{o['platform']}": o["rows"] for o in outcomes if o["status"] == "ok"}


def _issue(code: str, sev: str, o: dict, title: str, detail: str, fix: str) -> dict:
    return {"code": code, "severity": sev, "part": o["part"], "platform": o["platform"], "title": title, "detail": detail,
            "fix": fix, "auto_fix": "retry" if code in RETRYABLE else None, "resolved": False, "attempts": 0,
            "evidence": {k: o.get(k) for k in ("status", "error", "rows", "keywords")}}


def issues(outcomes: list[dict], previous_counts: dict[str, int] | None = None) -> list[dict]:
    out = []
    prev = previous_counts or {}
    for o in outcomes:
        site, part = SITE_FA.get(o["platform"], o["platform"]), PART_FA.get(o["part"], o["part"])
        where = f"{site} ({part})"
        st = o["status"]
        if st == "ok":
            before = prev.get(f"{o['part']}:{o['platform']}")
            if o["rows"] == 0 and o["part"] in ("brands", "banners"):
                out.append(_issue("EMPTY", "high", o, f"{where}: چیزی جمع نشد",
                                   "سایت جواب داد ولی هیچ کالا یا بنری در جواب نبود.",
                                   "یک بار دیگر امتحان می‌شود. اگر باز خالی بود، یک نفر صفحه را در مرورگر ببیند."))
            elif before and before >= MIN_ROWS_FOR_VOLUME and o["rows"] < LOW_VOLUME * before:
                out.append(_issue("LOW_VOLUME", "medium", o, f"{where}: داده خیلی کمتر از دفعه‌ی قبل است",
                                  f"این بار {o['rows']} مورد آمد، دفعه‌ی قبل {before} مورد.",
                                  "یک نفر صفحه را در سایت ببیند: شاید دسته یا فروشگاه‌ها عوض شده‌اند، شاید سایت فقط بخشی را نشان داد."))
            unknown, brand_banners = o.get("unknown_brand_banners", 0), o.get("brand_banners", 0)
            if brand_banners >= 4 and unknown / brand_banners > UNKNOWN_SHARE:
                out.append(_issue("UNKNOWN_BRANDS", "low", o, f"{where}: برند {unknown} بنر از {brand_banners} بنر خوانده نشد",
                                  "نام این بنرها در فهرست برندها نیست؛ سهم بنر برندها کمتر از واقعیت دیده می‌شود.",
                                  "برنامه‌نویس نام لاتین این برندها را به فهرست برندهای بنر (banner_sources.py) اضافه کند."))
            continue
        code = _STATUS_CODE.get(st, "ERROR")
        err = o.get("error") or st
        if code == "LOGIN_NEEDED":
            known = (o["part"], o["platform"]) in KNOWN_LOGIN
            out.append(_issue(code, "low" if known else "high", o, f"{where}: بدون ورود به حساب دیده نمی‌شود",
                              f"پاسخ سایت: {err}",
                              "بدون ورود به حساب جمع نمی‌شود و این کار انجام نمی‌شود. اگر لازم است، از روی عکس صفحه وارد شود."
                              if known else
                              "سایت این بخش را بست. ورود به حساب یا دور زدن انجام نمی‌شود؛ مدیر تصمیم بگیرد این بخش کنار گذاشته شود "
                              "یا از راه دیگر (پنل فروشنده، وارد کردن فایل) پر شود."))
        elif code == "ROBOTS_BLOCKED":
            out.append(_issue(code, "high", o, f"{where}: قواعد سایت اجازه‌ی خواندن نمی‌دهد",
                              f"robots.txt سایت این صفحه را بسته است: {err}",
                              "این بخش خوانده نمی‌شود. مدیر تصمیم بگیرد این بخش کنار گذاشته شود یا از راه دیگر پر شود."))
        elif code == "SITE_CHANGED":
            out.append(_issue(code, "high", o, f"{where}: شکل پاسخ سایت عوض شده است",
                              f"برنامه نتوانست جواب سایت را بخواند: {err}",
                              "برنامه‌نویس پارسر این بخش را به‌روز کند (اگر run_daily با گزینه‌ی raw اجرا شود، پاسخ خام سایت برای بررسی نگه داشته می‌شود). تا آن موقع عددهای دفعه‌ی قبل ملاک‌اند."))
        elif code == "SITE_DOWN":
            out.append(_issue(code, "medium", o, f"{where}: سایت جواب نداد", f"پاسخ: {err}",
                              "چند دقیقه بعد یک بار دیگر امتحان می‌شود."))
        elif code == "RATE_LIMITED":
            out.append(_issue(code, "medium", o, f"{where}: سایت گفت درخواست‌ها زیاد است", f"پاسخ: {err}",
                              "چند دقیقه بعد، آهسته‌تر، یک بار دیگر امتحان می‌شود. اگر تکرار شد، فاصله‌ی درخواست‌ها (HTTP_MIN_INTERVAL_S) بیشتر شود."))
        else:
            out.append(_issue("ERROR", "medium", o, f"{where}: خطا", f"پاسخ: {err}",
                              "یک بار دیگر امتحان می‌شود. اگر فردا هم تکرار شد، احتمالاً شکل سایت عوض شده و برنامه‌نویس باید ببیند."))
    return sort(out)


def sort(items: list[dict]) -> list[dict]:
    return sorted(items, key=lambda i: (i.get("resolved", False), SEVERITY_RANK.get(i["severity"], 9), i["platform"], i["part"]))


AFTER_RETRY = {
    "SITE_DOWN": "اجرای بعدی دوباره امتحان می‌کند. اگر تا فردا هم جواب نداد، یک نفر سایت را در مرورگر باز کند ببیند باز می‌شود یا نه.",
    "RATE_LIMITED": "فاصله‌ی بین درخواست‌ها (HTTP_MIN_INTERVAL_S در فایل .env) بیشتر شود، مثلاً 10 ثانیه.",
    "EMPTY": "یک نفر صفحه را در مرورگر ببیند: شاید دسته یا فروشگاه‌ها عوض شده‌اند.",
    "ERROR": "اگر در اجرای بعدی هم تکرار شد، احتمالاً شکل سایت عوض شده و برنامه‌نویس باید ببیند.",
}


def after_retry(issue: dict, new: dict) -> dict:
    """The issue once its part was run again: resolved when the retry brought data."""
    issue = {**issue, "attempts": issue.get("attempts", 0) + 1, "retry": {k: new.get(k) for k in ("status", "error", "rows")}}
    if new["status"] == "ok" and (new["rows"] > 0 or issue["part"] not in ("brands", "banners")):
        issue.update(resolved=True, resolution=f"با یک بار تلاش دوباره حل شد ({new['rows']} مورد جمع شد).")
    else:
        issue["resolution"] = None
        issue["fix"] = "تلاش دوباره هم جواب نداد. " + AFTER_RETRY.get(issue["code"], AFTER_RETRY["ERROR"])
    return issue


def stale(last_ok_at, now, hours: float = STALE_HOURS) -> dict | None:
    """NO_FRESH_RUN when the newest successful run is older than `hours` (or there is none)."""
    if last_ok_at is not None and (now - last_ok_at).total_seconds() <= hours * 3600:
        return None
    age = None if last_ok_at is None else round((now - last_ok_at).total_seconds() / 3600)
    o = outcome("schedule", "all", "STALE")
    return _issue("NO_FRESH_RUN", "high", o,
                  "جمع‌آوری روزانه اجرا نشده است" if age is None else f"{age} ساعت است جمع‌آوری موفقی انجام نشده",
                  "عددهای صفحه‌ی بنرها و جست‌وجو قدیمی‌اند.",
                  "کامپیوتر در ساعت اجرا روشن و وصل به اینترنت باشد؛ وضعیت برنامه: scripts\\schedule_daily.bat status. "
                  "برای اجرای دستی: run_daily.bat")


def status(outcomes: list[dict], found: list[dict]) -> str:
    """ok: everything collected (known, expected gaps allowed) · failed: nothing collected · partial: the rest."""
    data = [o for o in outcomes if o["part"] in ("brands", "banners")]
    got = [o for o in data if o["status"] == "ok" and o["rows"] > 0]
    if data and not got:
        return "failed"
    open_ = [i for i in found if not i["resolved"] and i["severity"] in ("high", "medium")]
    return "partial" if open_ else "ok"
