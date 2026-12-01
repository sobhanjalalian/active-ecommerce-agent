"""Prioritization agent.

The agent is triggered by an event (new observation / monitoring round). For every open case it
chooses which read-only tool to call next based on what the previous tool returned, and ends in
exactly one of three outputs:

  پیشنهاد اقدام            evidence is valid and sufficient -> documented proposal (draft only)
  بررسی تکمیلی            evidence is stale / failed / incomplete -> ask for the right next evidence
  ارجاع برای بررسی انسانی   the decision needs a person (uncertain mapping, creative judgement, no data)

Boundaries: tools only READ data visible at `as_of` (never the future, never the reference sheet).
The only write is `write_draft_action`, which stores an internal draft awaiting human approval.
Percentages, caps, freshness and case de-duplication come from the rules engine, not from the agent.
"""

from __future__ import annotations

import time
import uuid

import numpy as np
import pandas as pd

from . import matching, rules
from .cases import CLOSED, REVIEW, CaseStore
from .monitor import (ISSUE_CREATIVE, ISSUE_DESTINATION, ISSUE_DISCOUNT, ISSUE_MEDIA_EVIDENCE, ISSUE_OOS,
                      ISSUE_TITLE, at)

ACTION = "پیشنهاد اقدام"
CHECK = "بررسی تکمیلی"
HUMAN = "ارجاع برای بررسی انسانی"
DECISIONS = [ACTION, CHECK, HUMAN]

ACCOUNT_FA = {"ACC-DIGI": "دیجی‌کالا", "ACC-OKALA": "اکالا", "ACC-SNAPP": "اسنپ‌مارکت"}

# ---- wording helpers: every message is read by a person, so numbers, times and money are written plainly
_FA = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")


def fa(x, nd: int = 0) -> str:
    """Number in Persian digits with a thousands separator."""
    return f"{x:,.{nd}f}".replace(",", "٬").replace(".", "٫").translate(_FA)


def pct(x) -> str:
    if x is None or (isinstance(x, float) and np.isnan(x)):
        return "نامشخص"
    v = round(x * 100, 1)
    return f"{fa(v, 0 if v == int(v) else 1)}٪"


def toman(x) -> str:
    return "نامشخص" if x is None else f"{fa(x)} تومان"


def when(hour: float) -> str:
    """Scenario hour -> 'روز ۱۳۵، ساعت ۱۷:۰۰' (same convention as the panel)."""
    day = int(hour // 24) + 1
    m = int(round((hour - (day - 1) * 24) * 60))
    if m >= 1440:
        day, m = day + 1, m - 1440
    return f"روز {fa(day)}، ساعت {f'{m // 60:02d}:{m % 60:02d}'.translate(_FA)}"


def ago(age_h: float) -> str:
    if age_h < 1:
        return "کمتر از یک ساعت پیش"
    return f"{fa(age_h, 0 if age_h == int(age_h) else 1)} ساعت پیش"


def acc(account_id: str) -> str:
    return ACCOUNT_FA.get(account_id, account_id)


class Tools:
    """Read-only tools over the world as visible at `as_of`. Every call is logged in `trace`."""

    def __init__(self, wb, as_of: float, store: CaseStore, broken: set[str] | None = None):
        self.wb = at(wb, as_of)
        self.as_of = float(min(as_of, wb.config.cutoff_hours))
        self.store = store
        self.trace: list[dict] = []
        self.broken = broken or set()       # simulate an unavailable tool
        self._obs = rules.observation_status(self.wb["observations"], self.wb.config)

    def product_name(self, product_id) -> str:
        """Plain product name for messages (reference catalogue, not a decision input)."""
        try:
            p = self.wb["products"]
            n = p.loc[p["شناسه داخلی محصول"] == product_id, "نام دقیق مرجع رسمی"]
            return str(n.iloc[0]) if len(n) else str(product_id)
        except Exception:
            return str(product_id)

    def product_price(self, product_id) -> float | None:
        try:
            p = self.wb["products"]
            v = p.loc[p["شناسه داخلی محصول"] == product_id, "قیمت مرجع تمرینی (تومان)"]
            return float(v.iloc[0]) if len(v) and pd.notna(v.iloc[0]) else None
        except Exception:
            return None

    def _log(self, name, args, result, t0):
        self.trace.append({"tool": name, "args": args, "result": result,
                           "ms": round((time.perf_counter() - t0) * 1000, 2), "as_of": self.as_of})
        return result

    def _check(self, name):
        if name in self.broken:
            raise ToolUnavailable(name)

    # 1 ---------------------------------------------------------------
    def read_latest_observation(self, offer_id: str) -> dict | None:
        t0 = time.perf_counter()
        self._check("read_latest_observation")
        o = self._obs[self._obs["offer_id"] == offer_id].sort_values(["observed_hour", "observation_id"])
        if o.empty:
            return self._log("read_latest_observation", {"offer_id": offer_id}, None, t0)
        r = o.iloc[-1]
        res = {"observation_id": r["observation_id"], "observed_hour": float(r["observed_hour"]),
               "age_h": float(r["age_h"]), "time_status": r["time_status"], "availability": r["availability"],
               "reference_price": None if pd.isna(r["reference_price"]) else float(r["reference_price"]),
               "sale_price": None if pd.isna(r["sale_price"]) else float(r["sale_price"]),
               "observed_discount": None if pd.isna(r["observed_discount"]) else float(r["observed_discount"]),
               "account_id": r["account_id"], "product_id": r["product_id"], "day": int(r["day"]),
               "location": f"{r['city']} / {r['location']}", "source": r.get("آدرس شاهد شبیه‌سازی"),
               "max_age_h": float(self.wb.config.max_observation_age_h)}
        return self._log("read_latest_observation", {"offer_id": offer_id}, res, t0)

    # 2 ---------------------------------------------------------------
    def read_valid_policy(self, account_id, product_id, offer_id, location, day) -> dict | None:
        t0 = time.perf_counter()
        self._check("read_valid_policy")
        pol = self.wb["policies"]
        pid, cap = rules.resolve_policy(pol, account_id, product_id, offer_id, location, int(day))
        args = {"account_id": account_id, "offer_id": offer_id, "location": location, "day": int(day)}
        if pid is None:
            return self._log("read_valid_policy", args, None, t0)
        p = pol[(pol["policy_id"] == pid) & (pol["account_id"] == account_id)].iloc[0]
        # an exception that covered this offer the day before but not today (expired)
        prev, prev_cap = rules.resolve_policy(pol, account_id, product_id, offer_id, location, int(day) - 1)
        res = {"policy_id": pid, "max_discount": cap, "title": p["title"], "valid_from_day": int(p["start_day"]),
               "valid_to_day": int(p["end_day"]), "priority": int(p["priority"]),
               "expired_exception": prev if prev != pid and prev_cap > cap else None}
        return self._log("read_valid_policy", args, res, t0)

    # 3 ---------------------------------------------------------------
    def read_category_performance(self, account_id: str) -> dict:
        t0 = time.perf_counter()
        self._check("read_category_performance")
        r = rules.realization(self.wb)
        cur = r[(r["account_id"] == account_id) & (r["days_elapsed"] > 0)].sort_values("month_order").iloc[-1]
        d = rules.discount_budget_usage(self.wb)
        du = d[(d["account_id"] == account_id) & (d["month"] == cur["month"])]["usage"].iloc[0]
        res = {"account_id": account_id, "category": "مایع دستشویی", "month": cur["month"],
               "target_to_date": float(cur["target_to_date"]), "sales_to_date": float(cur["sales_to_date"]),
               "realization": None if pd.isna(cur["realization_to_date"]) else float(cur["realization_to_date"]),
               "status": cur["realization_status"],
               "discount_budget_usage": None if pd.isna(du) else float(du), "last_sales_day": self.wb.config.last_sales_day}
        return self._log("read_category_performance", {"account_id": account_id}, res, t0)

    # extra read-only tools -------------------------------------------
    def read_account_stock(self, account_id: str, product_id: str) -> dict | None:
        t0 = time.perf_counter()
        self._check("read_account_stock")
        st = self.wb["stock"]
        s = st[(st["account_id"] == account_id) & (st["product_id"] == product_id)].sort_values("report_hour")
        res = None if s.empty else {"report_id": s.iloc[-1]["report_id"], "report_hour": float(s.iloc[-1]["report_hour"]),
                                    "available_units": float(s.iloc[-1]["available_units"]),
                                    "level": "جمع کل اکانت (نه یک فروشگاه)"}
        return self._log("read_account_stock", {"account_id": account_id, "product_id": product_id}, res, t0)

    def read_sales_rate(self, account_id: str, product_id: str) -> dict:
        """Daily units of one product in one account, the number of stores (offers) selling it there and the
        brand's share of consumer discounts. Used only to size a problem in toman, never to decide it."""
        t0 = time.perf_counter()
        self._check("read_sales_rate")
        daily, basis = None, None
        st = self.wb["stock"]
        s = st[(st["account_id"] == account_id) & (st["product_id"] == product_id)].sort_values("report_hour")
        if not s.empty and "net_units_7d" in s.columns and pd.notna(s.iloc[-1]["net_units_7d"]):
            daily, basis = float(s.iloc[-1]["net_units_7d"]) / 7, f"فروش ۷ روز اخیر در گزارش {s.iloc[-1]['report_id']}"
        sales = self.wb["sales"]
        sp = sales[(sales["account_id"] == account_id) & (sales["product_id"] == product_id)]
        if daily is None and not sp.empty:
            last = sp[sp["day"] > sp["day"].max() - 7]
            daily, basis = float(last["net_units"].sum()) / max(1, last["day"].nunique()), "میانگین فروش ۷ روز آخر"
        share = None
        if not sp.empty and "brand_share" in sp.columns and pd.notna(sp.sort_values("day").iloc[-1]["brand_share"]):
            share = float(sp.sort_values("day").iloc[-1]["brand_share"])
        of = self.wb["offers"]
        n = int(((of["شناسه اکانت"] == account_id) & (of["شناسه داخلی محصول"] == product_id)).sum()) \
            if {"شناسه اکانت", "شناسه داخلی محصول"} <= set(of.columns) else 0
        res = {"daily_units": daily, "basis": basis, "stores": max(1, n), "brand_share": share}
        return self._log("read_sales_rate", {"account_id": account_id, "product_id": product_id}, res, t0)

    def read_evidence(self, uri: str) -> dict | None:
        """Latest version of an evidence document accessible at as_of. Never a future version."""
        t0 = time.perf_counter()
        self._check("read_evidence")
        ev = self.wb["evidence"]
        e = ev[ev["uri"] == uri].sort_values("access_hour")
        res = None if e.empty else {"uri": uri, "access_hour": float(e.iloc[-1]["access_hour"]),
                                    "content_type": e.iloc[-1]["content_type"], "content": e.iloc[-1]["content"],
                                    "versions_visible": int(len(e))}
        return self._log("read_evidence", {"uri": uri}, res, t0)

    def read_media_report(self, commitment_id: str) -> dict | None:
        t0 = time.perf_counter()
        self._check("read_media_report")
        m = rules.media_checks(self.wb)
        m = m[m["commitment_id"] == commitment_id].sort_values("report_hour")
        if m.empty:
            return self._log("read_media_report", {"commitment_id": commitment_id}, None, t0)
        r = m.iloc[-1]
        res = {k: (None if isinstance(r[k], float) and np.isnan(r[k]) else r[k]) for k in
               ["report_id", "report_hour", "independent_check", "creative_check", "destination_check",
                "placement_check", "evidence_status", "شاهد گزارش اکانت", "شاهد مستقل یا نمونه پیام", "محدودیت شاهد"]}
        res["delivery_ratio"] = None if pd.isna(r["delivery_ratio"]) else float(r["delivery_ratio"])
        return self._log("read_media_report", {"commitment_id": commitment_id}, res, t0)

    # the only write ----------------------------------------------------
    def write_draft_action(self, case_id, decision, action, reason, priority, evidence, missing, run_id,
                           impact=None, llm=None) -> str:
        t0 = time.perf_counter()
        assert decision in DECISIONS
        did = self.store.save_draft(case_id, self.as_of, decision, action, reason, priority, evidence, missing,
                                    list(self.trace), run_id, impact, llm)
        return self._log("write_draft_action", {"case_id": case_id, "decision": decision}, {"draft_id": did}, t0)


class ToolUnavailable(Exception):
    pass


TOOL_FA = {"read_sales_rate": "خواندن سرعت فروش", "read_latest_observation": "خواندن آخرین مشاهده‌ی عرضه", "read_valid_policy": "خواندن سقف تخفیف مصوب",
           "read_category_performance": "خواندن فروش و هدف", "read_account_stock": "خواندن موجودی اکانت",
           "read_evidence": "خواندن شاهد", "read_media_report": "خواندن گزارش اجرای رسانه"}


# ---------------------------------------------------------------------- decision policy

def _ev(o: dict) -> dict:
    return {"ref": o["observation_id"], "hour": o["observed_hour"], "age_h": o["age_h"], "source": o.get("source")}


def _seen(o: dict) -> str:
    """'روز ۱۳۵، ساعت ۱۷:۰۰ (۱ ساعت پیش؛ مشاهده‌ی OBS-069)'"""
    return f"{when(o['observed_hour'])} ({ago(o['age_h'])}؛ مشاهده‌ی {o['observation_id']})"


def money(x: float) -> str:
    """Toman, rounded for reading: '۱٫۱ میلیون تومان', '۶۹ هزار تومان'."""
    if x >= 1e9:
        return f"{fa(x / 1e9, 1)} میلیارد تومان"
    if x >= 1e6:
        return f"{fa(x / 1e6, 1)} میلیون تومان"
    if x >= 1e3:
        return f"{fa(round(x / 1e3))} هزار تومان"
    return f"{fa(x)} تومان"


def _impact(kind: str, rate: dict, price: float | None, factor: float = 1.0, factor_txt: str = "") -> dict | None:
    """Estimated toman per day for one store: (account daily units / stores) x price x factor.
    Stores are assumed to sell equally; the assumption is written into the message."""
    if not rate or rate["daily_units"] is None or not price:
        return None
    units = rate["daily_units"] / rate["stores"]
    value = units * price * factor
    basis = (f"فروش روزانه‌ی اکانت حدود {fa(rate['daily_units'], 1 if rate['daily_units'] < 10 else 0)} عدد "
             f"({rate['basis']})، تقسیم بر {fa(rate['stores'])} فروشگاه = حدود {fa(units, 1)} عدد در روز برای این فروشگاه "
             f"(فرض: فروشگاه‌ها سهم برابر دارند) × {toman(price)}{factor_txt}")
    return {"toman_per_day": round(value), "kind": kind, "basis": basis}


def rank_key(d: dict) -> float:
    """Ordering of the queue. Problems that lose money now come first, by estimated toman per day;
    then the rest (missing data, human judgement, closing) by their fixed order."""
    imp = (d.get("impact") or {}).get("toman_per_day")
    return 100 + imp / 1e6 if imp is not None else d["priority"]


def decide(case: dict, tools: Tools) -> dict:
    """Return {decision, action, reason, priority, evidence, missing} for one open case.

    Wording: `action` = what is wrong, in one line, then who should do what.
    `reason` = «مشکل» (what it means), «شاهد» (which data, from when), «اولویت» (why it ranks where it does)."""
    t = case["issue_type"]
    owner = case["owner"]
    if t in (ISSUE_DISCOUNT, ISSUE_OOS):
        return _decide_offer(case, tools, owner)
    if t == ISSUE_TITLE:
        return _decide_title(case, tools)
    if t in (ISSUE_CREATIVE, ISSUE_DESTINATION, ISSUE_MEDIA_EVIDENCE):
        return _decide_media(case, tools)
    return {"decision": HUMAN, "action": f"عامل برای پرونده‌ای از نوع «{t}» قاعده‌ای ندارد؛ یک نفر آن را دستی بررسی کند.",
            "reason": "این نوع پرونده برای عامل تعریف نشده است، پس عامل درباره‌اش پیشنهادی نمی‌دهد.",
            "priority": 0.5, "evidence": [], "missing": ["قاعده‌ی عامل برای این نوع پرونده"]}


def _decide_offer(case, tools: Tools, owner) -> dict:
    scope = case["scope_id"]
    o = tools.read_latest_observation(scope)
    if o is None:
        return {"decision": HUMAN,
                "action": f"از عرضه‌ی {scope} هنوز هیچ مشاهده‌ای ثبت نشده است. {owner} وضعیت آن را دستی ببیند؛ پرونده باز بماند.",
                "reason": "مشکل: بدون دست‌کم یک مشاهده از صفحه‌ی همین عرضه نمی‌شود گفت کالا ناموجود است یا تخفیفش چقدر است.",
                "priority": 1.0, "evidence": [], "missing": ["یک مشاهده از صفحه‌ی همین عرضه"]}
    ev = [_ev(o)]
    name = tools.product_name(o["product_id"])
    a = acc(o["account_id"])
    where = f"«{name}» در {a} ({o['location']}، عرضه‌ی {scope})"
    if o["time_status"] == rules.FETCH_ERROR:
        return {"decision": CHECK,
                "action": f"صفحه‌ی {where} در آخرین تلاش باز نشد (خطای دریافت). بررسی منبع: صفحه دوباره دریافت شود؛ "
                          "تا آن موقع پرونده باز بماند و بسته نشود.",
                "reason": f"مشکل: وضعیت فعلی این عرضه معلوم نیست. خطای دریافت نه یعنی کالا ناموجود است و نه یعنی مشکل رفع شده؛ "
                          f"پس نه اقدامی پیشنهاد می‌شود و نه پرونده بسته می‌شود. شاهد: تلاش ناموفق در {_seen(o)}.",
                "priority": 2.0, "evidence": ev, "missing": ["یک مشاهده‌ی موفق از وضعیت فعلی همین عرضه"]}
    if o["time_status"] == rules.STALE:
        return {"decision": CHECK,
                "action": f"آخرین اطلاعات {where} قدیمی است. قبل از هر تصمیم، دریافت تازه‌ی همین صفحه انجام شود.",
                "reason": f"مشکل: آخرین مشاهده ({o['observation_id']}) مال {ago(o['age_h'])} است و حد مجاز {fa(o['max_age_h'])} ساعت است؛ "
                          "ممکن است وضعیت عرضه در این مدت عوض شده باشد، پس بر اساس آن تصمیم گرفته نمی‌شود.",
                "priority": 1.5, "evidence": ev, "missing": [f"مشاهده‌ای تازه‌تر از {fa(o['max_age_h'])} ساعت"]}

    if case["status"] == REVIEW:
        now = o["availability"] if case["issue_type"] == ISSUE_OOS else f"تخفیف {pct(o['observed_discount'])}"
        return {"decision": ACTION,
                "action": f"مشکل {where} ظاهراً رفع شده است. {owner} شاهد رفع را ببیند و اگر درست است پرونده را ببندد.",
                "reason": f"شاهد: مشاهده‌ی تازه‌ی همین عرضه ({_seen(o)}) وضعیت را «{now}» نشان می‌دهد. "
                          "بستن پرونده فقط کار انسان است؛ اثر این رفع روی فروش هنوز اندازه‌گیری نشده.",
                "priority": 0.8, "evidence": ev, "missing": []}

    perf = tools.read_category_performance(o["account_id"])
    gap = 0.0 if perf["realization"] is None else max(0.0, 1.0 - perf["realization"])
    if perf["realization"] is None:
        perf_txt = f"فروش {perf['category']} در {a} نسبت به هدف ({perf['month']}) معلوم نیست"
    else:
        perf_txt = (f"فروش {perf['category']} در {a} تا روز {fa(perf['last_sales_day'])} ({perf['month']}) "
                    f"{pct(perf['realization'])} هدف است"
                    + (f"، یعنی {pct(gap)} عقب‌تر از برنامه" if gap > 0.0005 else "، یعنی طبق برنامه"))
    ev.append({"ref": f"category:{o['account_id']}:{perf['month']}", "hour": None, "source": "فروش و هدف تا مقطع"})

    if case["issue_type"] == ISSUE_DISCOUNT:
        if o["observed_discount"] is None:
            return {"decision": CHECK,
                    "action": f"درصد تخفیف {where} معلوم نیست، چون قیمت مرجع (قیمت قبل از تخفیف) ثبت نشده یا صفر است. "
                              f"{owner} قیمت مرجع درست را ثبت کند تا تخفیف قابل سنجش شود.",
                    "reason": f"شاهد: در {_seen(o)} قیمت فروش {toman(o['sale_price'])} بوده اما قیمت مرجعی کنارش نیست؛ "
                              "بدون آن نمی‌شود گفت تخفیف از سقف بیشتر است یا نه.",
                    "priority": 1.2, "evidence": ev, "missing": ["قیمت مرجع معتبر (قیمت قبل از تخفیف)"]}
        p = tools.read_valid_policy(o["account_id"], o["product_id"], scope, o["location"], o["day"])
        if p is None:
            return {"decision": HUMAN,
                    "action": f"برای {where} در روز {fa(o['day'])} هیچ سقف تخفیف مصوبی پیدا نشد. مدیر سقف تخفیف این کالا را تعیین کند.",
                    "reason": f"مشکل: تخفیف دیده‌شده {pct(o['observed_discount'])} است ({_seen(o)})، اما بدون سقف مصوب "
                              "نمی‌شود گفت مجاز است یا نه.",
                    "priority": 1.5, "evidence": ev, "missing": ["سیاست تخفیف معتبر (سقف مصوب) برای این کالا و روز"]}
        ev.append({"ref": p["policy_id"], "hour": None, "source": f"سیاست معتبر روز {o['day']}"})
        if o["observed_discount"] <= p["max_discount"] + 1e-9:
            return {"decision": CHECK,
                    "action": f"تخفیف {where} ({pct(o['observed_discount'])}) در حد مجاز است. اقدامی لازم نیست؛ "
                              "این مشاهده به‌عنوان شاهد ثبت شود و پایش ادامه پیدا کند.",
                    "reason": f"شاهد: در {_seen(o)} تخفیف {pct(o['observed_discount'])} بود؛ سقف مصوب طبق {p['policy_id']} "
                              f"{pct(p['max_discount'])} است.",
                    "priority": 0.6, "evidence": ev, "missing": []}
        excess = o["observed_discount"] - p["max_discount"]
        floor = None if o["reference_price"] is None else o["reference_price"] * (1 - p["max_discount"])
        rate = tools.read_sales_rate(o["account_id"], o["product_id"])
        share = rate["brand_share"] if rate["brand_share"] is not None else 1.0
        imp = _impact("هزینه‌ی تخفیف اضافه", rate, o["reference_price"], excess * share,
                      f" × {fa(round(excess * 100, 1), 0 if round(excess * 100, 1) == int(round(excess * 100, 1)) else 1)} واحد درصد تخفیف اضافه"
                      + (f" × سهم برند از تخفیف {pct(share)}" if rate["brand_share"] is not None else ""))
        if imp:
            imp["title"] = f"تخفیف {pct(o['observed_discount'])} «{name}» در {a} ({o['location']})؛ سقف {pct(p['max_discount'])}"
        imp_txt = (f"برآورد هزینه‌ی تخفیف اضافه برای برند حدود {money(imp['toman_per_day'])} در روز ({imp['basis']}). "
                   if imp else "")
        exc = (f"استثنای {p['expired_exception']} که تخفیف بیشتری اجازه می‌داد تا دیروز معتبر بود و امروز دیگر معتبر نیست. "
               if p["expired_exception"] else "")
        return {"decision": ACTION,
                "action": f"تخفیف {where} از سقف مصوب بیشتر است: {pct(o['observed_discount'])} به جای حداکثر {pct(p['max_discount'])}. "
                          f"{owner} قیمت این عرضه را بررسی کند"
                          + (f" (کمترین قیمت مجاز: {toman(floor)})" if floor else "")
                          + ". سامانه خودش هیچ قیمتی را تغییر نمی‌دهد.",
                "reason": f"مشکل: قیمت فروش {toman(o['sale_price'])} و قیمت مرجع {toman(o['reference_price'])} است، یعنی تخفیف "
                          f"{pct(o['observed_discount'])}؛ طبق {p['policy_id']} سقف {pct(p['max_discount'])} است "
                          f"({fa(round(excess * 100, 1), 0 if round(excess * 100, 1) == int(round(excess * 100, 1)) else 1)} واحد درصد بیشتر از مجاز). {exc}شاهد: {_seen(o)}. "
                          f"اولویت: {imp_txt}{perf_txt}.",
                "priority": round(2.0 + 10 * excess + 2 * gap, 3), "impact": imp, "evidence": ev, "missing": [],
                "where": f"{a} ({o['location']})", "detail": pct(o["observed_discount"])}

    # out of stock, fresh and valid
    stock = tools.read_account_stock(o["account_id"], o["product_id"])
    rate = tools.read_sales_rate(o["account_id"], o["product_id"])
    imp = _impact("فروش در خطر", rate, o["reference_price"] or tools.product_price(o["product_id"]))
    if imp:
        imp["title"] = f"ناموجودی «{name}» در {a} ({o['location']})"
    imp_txt = (f"برآورد فروشی که در این فروشگاه از دست می‌رود حدود {money(imp['toman_per_day'])} در روز ({imp['basis']}). "
               if imp else "")
    if stock is not None:
        ev.append({"ref": stock["report_id"], "hour": stock["report_hour"], "source": stock["level"]})
    if stock is not None and stock["available_units"] > 0:
        units = fa(stock["available_units"])
        action = (f"«{name}» در {a}، {o['location']} ناموجود نشان داده می‌شود، در حالی که اکانت {a} در کل "
                  f"{units} واحد از آن موجودی دارد. {owner} بررسی کند چرا همان فروشگاه ناموجود است: آیا از این موجودی "
                  f"سهمی به این فروشگاه داده شده و عرضه‌ی {scope} به کد کالای درست وصل است؟")
        reason = (f"مشکل: مشتری در این فروشگاه نمی‌تواند سفارش بدهد، ولی کالا کم نیست؛ پس احتمالاً موجودی به این فروشگاه "
                  f"نرسیده یا به این عرضه وصل نشده است. شاهد: صفحه‌ی همین عرضه در {_seen(o)} «ناموجود» بود و گزارش "
                  f"موجودی کل اکانت ({stock['report_id']}) {units} واحد نشان می‌دهد. اولویت: {imp_txt}{perf_txt}.")
    else:
        none_txt = ("گزارش موجودی کل اکانت هم موجودی نشان نمی‌دهد" if stock is not None
                    else "گزارش موجودی اکانت برای این کالا در دسترس نیست")
        action = (f"{where} ناموجود است و {none_txt}. {owner} موجودی این کالا را بررسی و تأمین آن را پیگیری کند.")
        reason = (f"مشکل: به نظر می‌رسد کالا واقعاً کم است، نه فقط در یک فروشگاه. شاهد: صفحه‌ی همین عرضه در {_seen(o)} "
                  f"«ناموجود» بود و {none_txt}. اولویت: {imp_txt}{perf_txt}.")
    return {"decision": ACTION, "action": action, "reason": reason,
            "priority": round(3.0 + 4 * gap, 3), "impact": imp, "evidence": ev,
            "where": f"{a} ({o['location']})", "detail": None,
            "missing": [] if stock is not None else ["گزارش موجودی اکانت برای این کالا"]}


def _decide_title(case, tools: Tools) -> dict:
    offers = tools.wb["offers"].set_index("شناسه عرضه تمرینی")
    uri = offers.at[case["scope_id"], "آدرس شبیه‌سازی عرضه"]
    e = tools.read_evidence(uri)
    ev = [] if e is None else [{"ref": uri, "hour": e["access_hour"], "source": e["content_type"]}]
    prod = tools.wb["products"].set_index("شناسه داخلی محصول").loc[case["product_id"]]
    m = matching.match_offer(offers.at[case["scope_id"], "نام خام پلتفرم"], prod["فرم"], prod["وزن (گرم)"],
                             prod["تعداد بسته تمرینی"], offers.at[case["scope_id"], "بارکد صفحه"])
    if m["issues"]:
        found = "مغایرت‌های پیداشده: " + "؛ ".join(m["issues"])
    else:
        found = ("نام و وزن صفحه با کالا می‌خواند، اما " + ("؛ ".join(m["missing"]) or "تطبیق خودکار به‌تنهایی کافی نیست")
                 + "؛ پس تطبیق قطعی نیست")
    return {"decision": HUMAN,
            "action": f"معلوم نیست صفحه‌ی {case['scope_id']} واقعاً همان «{tools.product_name(case['product_id'])}» "
                      f"({case['product_id']}) باشد. مسئول محصول این تطبیق را تأیید یا رد کند؛ تا آن موقع قیمت این صفحه "
                      "در پایش حساب نشود.",
            "reason": f"مشکل: اگر صفحه کالای دیگری باشد، تخفیف و موجودی‌اش به اشتباه به این کالا نسبت داده می‌شود. "
                      f"شاهد: {found} (نتیجه‌ی تطبیق خودکار: {m['status']}).",
            "priority": 1.0 if m["issues"] else 0.7, "evidence": ev, "missing": m["missing"]}


def _decide_media(case, tools: Tools) -> dict:
    scope = case["scope_id"]
    r = tools.read_media_report(scope)
    if r is None:
        return {"decision": HUMAN,
                "action": f"گزارش اجرای تبلیغ {scope} در دسترس نیست. مسئول رسانه گزارش را از اکانت بگیرد.",
                "reason": "مشکل: بدون گزارش اجرا نمی‌شود سنجید تبلیغ طبق برنامه اجرا شده یا نه.",
                "priority": 1.0, "evidence": [], "missing": ["گزارش اجرای این تبلیغ"]}
    ev = [{"ref": r["report_id"], "hour": r["report_hour"], "source": "گزارش اجرای رسانه"}]
    if r["independent_check"] == rules.FETCH_ERROR or r["evidence_status"].startswith("شاهد ناکافی"):
        nxt = r.get("شاهد مستقل یا نمونه پیام") or r.get("شاهد گزارش اکانت")
        e = tools.read_evidence(nxt) if isinstance(nxt, str) and nxt.startswith("fixture://") else None
        if e is not None:
            ev.append({"ref": nxt, "hour": e["access_hour"], "source": e["content_type"]})
        return {"decision": CHECK,
                "action": f"شاهد مستقلی از اجرای تبلیغ {scope} در دست نیست. شاهد دوباره دریافت شود؛ "
                          "تا رسیدن شاهد معتبر، عدم اجرا اعلام نشود.",
                "reason": f"مشکل: گزارش اکانت ({r['report_id']}، {when(r['report_hour'])}) اجرای تبلیغ را اعلام کرده، اما بررسی "
                          f"مستقل ما نتیجه‌ی معتبری نداد (وضعیت: «{r['evidence_status']}»). فقط به گزارش خود اکانت نمی‌شود "
                          "تکیه کرد، و نبودن شاهد هم به این معنا نیست که تبلیغ اجرا نشده.",
                "priority": 1.3, "evidence": ev, "missing": ["شاهد مستقل معتبر از اجرای تبلیغ (مثلاً تصویر صفحه)"]}
    what = "طرح (خلاقه)" if case["issue_type"] == ISSUE_CREATIVE else "لینک مقصد"
    key = "creative_check" if case["issue_type"] == ISSUE_CREATIVE else "destination_check"
    extra = "؛ جایگاه تبلیغ با برنامه یکی است" if r["placement_check"] == rules.TEXT_EQUAL else ""
    return {"decision": HUMAN,
            "action": f"{what} اجراشده برای تبلیغ {scope} باید با مدیاپلن مقایسه شود. مسئول رسانه آن را ببیند و تأیید یا رد کند.",
            "reason": f"شاهد: مقایسه‌ی متنی خودکار {what} می‌گوید «{r[key]}»{extra} (گزارش {r['report_id']}، {when(r['report_hour'])}). "
                      f"مشکل: مقایسه‌ی متن فقط نشانه است، نه حکم نهایی؛ نسبت تحویل ({pct(r['delivery_ratio'])}) هم به‌تنهایی "
                      "نشان نمی‌دهد تبلیغ درست اجرا شده.",
            "priority": 1.4, "evidence": ev, "missing": []}


# ---------------------------------------------------------------------- run + fixed queue

def _group(items: list[tuple[dict, dict, "Tools"]]) -> None:
    """Join related problems: the same product with the same problem in several stores or platforms.
    Adds a «ارتباط» part to each draft of the group (the decision itself does not change)."""
    groups: dict[tuple, list] = {}
    for c, d, _ in items:
        if d["decision"] == ACTION and d.get("where") and c["issue_type"] in (ISSUE_DISCOUNT, ISSUE_OOS):
            groups.setdefault((c["issue_type"], c.get("product_id")), []).append((c, d))
    for (issue, _pid), g in groups.items():
        if len(g) < 2:
            continue
        accounts = {c["account_id"] for c, _ in g}
        total = sum((d.get("impact") or {}).get("toman_per_day") or 0 for _, d in g)
        for c, d in g:
            others = [f"{x['where']}{'، ' + x['detail'] if x.get('detail') else ''} — {oc['case_id']}" for oc, x in g if oc is not c]
            if issue == ISSUE_DISCOUNT:
                hint = ("احتمالاً یک تصمیم قیمت یا کمپین مشترک پشت آن است؛ بهتر است همه یک‌جا با مسئول قیمت برند هماهنگ شوند"
                        if len(accounts) > 1 else "احتمالاً قیمت این کالا در کل اکانت یک‌جا تغییر کرده است؛ یک‌جا بررسی شود")
                same = "بیش از سقف تخفیف دارد"
            else:
                hint = ("در چند پلتفرم هم‌زمان ناموجود است؛ ممکن است مشکل از تأمین مرکزی باشد، نه یک فروشگاه"
                        if len(accounts) > 1 else "در چند فروشگاه همین اکانت ناموجود است؛ ممکن است مشکل در سطح اکانت باشد")
                same = "ناموجود است"
            places = [x["where"] for oc, x in g if oc is not c]
            where_txt = "، ".join(places) if len(places) <= 3 else f"{fa(len(places))} جای دیگر"
            d["action"] += f" همین کالا در {where_txt} هم {same}؛ {hint}."
            d["reason"] += (f" ارتباط: همین کالا با همین مشکل در {'؛ '.join(others)}"
                            + (f"؛ مجموع برآورد این گروه حدود {money(total)} در روز" if total else "") + ".")
            d["group"] = sorted(oc["case_id"] for oc, _ in g)


def run_agent(store: CaseStore, wb, as_of: float, case_ids: list[str] | None = None,
              broken_tools: set[str] | None = None, use_llm: bool | None = None, client=None) -> dict:
    """Review open cases, write one draft per case (skipped if an identical pending draft exists).

    Passes: the rules decide every case; if a language model is configured (core/llm.py), the model reviews the
    most costly LLM_MAX_CASES cases with the same tools and its draft replaces the rule draft only when it
    passes the guard (core/llm_agent.py); related cases are joined; drafts are written."""
    run_id = "RUN-" + uuid.uuid4().hex[:8]
    t_start = time.perf_counter()
    items = []
    for c in store.cases(only_open=True):
        if case_ids and c["case_id"] not in case_ids:
            continue
        tools = Tools(wb, as_of, store, broken_tools)
        try:
            d = decide(c, tools)
        except ToolUnavailable as e:
            d = {"decision": CHECK,
                 "action": f"ابزار «{TOOL_FA.get(str(e), str(e))}» جواب نداد، پس این پرونده بررسی نشد. "
                           "پرونده باز بماند و بعد از برگشتن ابزار دوباره بررسی شود.",
                 "reason": f"مشکل: ابزار {e} در دسترس نبود و بدون داده‌ی آن هر پیشنهادی حدس است، پس عامل پیشنهادی نمی‌دهد.",
                 "priority": 1.0, "evidence": [], "missing": [f"خروجی ابزار {e}"]}
        d.setdefault("impact", None)
        d["priority"] = round(rank_key(d), 4)
        d["author"], d["llm"] = "rules", None
        items.append((c, d, tools))
    llm_meta = _model_pass(items, store, wb, as_of, broken_tools, use_llm, client)
    _group(items)
    results = []
    for c, d, tools in items:
        d.pop("where", None), d.pop("detail", None)
        last = c["last_draft"]
        same = (last and last["approval_status"] == "در انتظار تأیید" and last["decision"] == d["decision"]
                and last["action"] == d["action"] and [x["ref"] for x in last["evidence"]] == [x["ref"] for x in d["evidence"]])
        draft_id = last["draft_id"] if same else tools.write_draft_action(
            c["case_id"], d["decision"], d["action"], d["reason"], d["priority"], d["evidence"], d["missing"], run_id,
            d["impact"], d["llm"])["draft_id"]
        if same:
            store.set_draft_llm(draft_id, d["llm"])
        results.append({"case_id": c["case_id"], "issue_type": c["issue_type"], "account_id": c["account_id"],
                        "scope_id": c["scope_id"], **d, "draft_id": draft_id, "reused_draft": bool(same),
                        "tools": [x["tool"] for x in tools.trace], "tool_calls": len(tools.trace),
                        "trace": tools.trace})
    results.sort(key=lambda r: -r["priority"])
    for i, r in enumerate(results, 1):
        r["rank"] = i
    return {"run_id": run_id, "as_of": as_of, "results": results,
            "elapsed_ms": round((time.perf_counter() - t_start) * 1000, 1),
            "tool_calls": sum(r["tool_calls"] for r in results), "llm_tokens": llm_meta["tokens"], "llm": llm_meta}


def _model_pass(items, store, wb, as_of, broken_tools, use_llm, client) -> dict:
    """Let the model review the costliest cases (by the rule ranking). Never raises: any failure keeps the rules."""
    from . import llm, llm_agent
    meta = {"enabled": False, "model": None, "reviewed": 0, "used": 0, "overruled": 0, "errors": 0,
            "tokens": 0, "requests": 0, "ms": 0.0}
    try:
        client = client or llm.Client()
    except Exception:                               # pragma: no cover
        return meta
    if use_llm is False or (use_llm is None and not client.s.enabled):
        return meta
    meta.update(enabled=True, model=client.s.model, provider=client.s.provider, mode=client.s.mode)
    order = sorted(range(len(items)), key=lambda i: -items[i][1]["priority"])[:max(0, client.s.max_cases)]
    for i in order:
        c, d, tools = items[i]
        nd, ntools, info = llm_agent.review(c, wb, as_of, store, d, client, broken_tools)
        meta["reviewed"] += 1
        meta["ms"] += info["ms"]
        if info["used"]:
            nd = dict(nd, author="model", llm=info)
            items[i] = (c, nd, ntools)
            meta["used"] += 1
        else:
            d["llm"] = info
            meta["errors" if info.get("error") else "overruled"] += 1
            if info.get("error") and "سقف" in info["error"]:
                break
    meta["tokens"], meta["requests"] = client.tokens, client.calls
    meta["ms"] = round(meta["ms"], 1)
    return meta


FIXED_ORDER = [ISSUE_DISCOUNT, ISSUE_OOS, ISSUE_CREATIVE, ISSUE_DESTINATION, ISSUE_MEDIA_EVIDENCE, ISSUE_TITLE]
FIXED_ACTION = {ISSUE_DISCOUNT: "ارجاع اصلاح قیمت به مسئول اکانت", ISSUE_OOS: "پیگیری تأمین موجودی",
                ISSUE_CREATIVE: "بازبینی خلاقه", ISSUE_DESTINATION: "بازبینی مقصد",
                ISSUE_MEDIA_EVIDENCE: "اعلام عدم اجرای تبلیغ", ISSUE_TITLE: "بازبینی عنوان"}


def fixed_queue(store: CaseStore) -> list[dict]:
    """Baseline: sort by a fixed issue order then age; one static action per issue type. Reads nothing."""
    cs = [c for c in store.cases(only_open=True)]
    cs.sort(key=lambda c: (FIXED_ORDER.index(c["issue_type"]) if c["issue_type"] in FIXED_ORDER else 99,
                           c["opened_hour"]))
    return [{"rank": i, "case_id": c["case_id"], "issue_type": c["issue_type"],
             "action": FIXED_ACTION.get(c["issue_type"], "بررسی"), "tool_calls": 0} for i, c in enumerate(cs, 1)]
