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

ACCOUNT_FA = {"ACC-DIGI": "دیجی‌کالا", "ACC-OKALA": "اکالا", "ACC-SNAPP": "اسنپ"}


def pct(x) -> str:
    return "نامشخص" if x is None or (isinstance(x, float) and np.isnan(x)) else f"{x * 100:.1f}٪"


class Tools:
    """Read-only tools over the world as visible at `as_of`. Every call is logged in `trace`."""

    def __init__(self, wb, as_of: float, store: CaseStore, broken: set[str] | None = None):
        self.wb = at(wb, as_of)
        self.as_of = float(min(as_of, wb.config.cutoff_hours))
        self.store = store
        self.trace: list[dict] = []
        self.broken = broken or set()       # simulate an unavailable tool
        self._obs = rules.observation_status(self.wb["observations"], self.wb.config)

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
    def write_draft_action(self, case_id, decision, action, reason, priority, evidence, missing, run_id) -> str:
        t0 = time.perf_counter()
        assert decision in DECISIONS
        did = self.store.save_draft(case_id, self.as_of, decision, action, reason, priority, evidence, missing,
                                    list(self.trace), run_id)
        return self._log("write_draft_action", {"case_id": case_id, "decision": decision}, {"draft_id": did}, t0)


class ToolUnavailable(Exception):
    pass


# ---------------------------------------------------------------------- decision policy

def _ev(o: dict) -> dict:
    return {"ref": o["observation_id"], "hour": o["observed_hour"], "age_h": o["age_h"], "source": o.get("source")}


def decide(case: dict, tools: Tools) -> dict:
    """Return {decision, action, reason, priority, evidence, missing} for one open case."""
    t = case["issue_type"]
    owner = case["owner"]
    if t in (ISSUE_DISCOUNT, ISSUE_OOS):
        return _decide_offer(case, tools, owner)
    if t == ISSUE_TITLE:
        return _decide_title(case, tools)
    if t in (ISSUE_CREATIVE, ISSUE_DESTINATION, ISSUE_MEDIA_EVIDENCE):
        return _decide_media(case, tools)
    return {"decision": HUMAN, "action": "نوع پرونده برای عامل تعریف نشده؛ بررسی انسانی", "reason": t,
            "priority": 0.5, "evidence": [], "missing": ["قاعده برای این نوع پرونده"]}


def _decide_offer(case, tools: Tools, owner) -> dict:
    o = tools.read_latest_observation(case["scope_id"])
    if o is None:
        return {"decision": HUMAN, "action": "هیچ مشاهده‌ای از این عرضه تا این زمان در دسترس نیست؛ پرونده باز بماند",
                "reason": "بدون مشاهده نمی‌توان وضعیت عرضه را سنجید", "priority": 1.0, "evidence": [],
                "missing": ["مشاهده همان عرضه"]}
    ev = [_ev(o)]
    if o["time_status"] == rules.FETCH_ERROR:
        return {"decision": CHECK,
                "action": f"بررسی منبع و دریافت دوباره عرضه {case['scope_id']} در {o['location']}؛ پرونده با خطای دریافت بسته نشود",
                "reason": f"آخرین مشاهده ({o['observation_id']}، ساعت {o['observed_hour']:g}) خطای دریافت است؛ "
                          "خطای دریافت نه ناموجودی است و نه رفع مشکل",
                "priority": 2.0, "evidence": ev, "missing": ["شاهد معتبر از وضعیت فعلی همان عرضه"]}
    if o["time_status"] == rules.STALE:
        return {"decision": CHECK,
                "action": f"دریافت تازه همان عرضه ({case['scope_id']}، {o['location']}) پیش از هر تصمیم",
                "reason": f"آخرین شاهد {o['age_h']:g} ساعت سن دارد و از آستانه {o['max_age_h']:g} ساعت کهنه‌تر است",
                "priority": 1.5, "evidence": ev, "missing": ["مشاهده تازه (کمتر از آستانه تازگی)"]}

    if case["status"] == REVIEW:
        return {"decision": ACTION,
                "action": f"بازبینی شاهد رفع و بستن پرونده توسط {owner}",
                "reason": f"مشاهده تازه همان عرضه ({o['observation_id']}، ساعت {o['observed_hour']:g}) رفع مسئله را نشان می‌دهد؛ "
                          "بستن با انسان است و اثر فروش اندازه‌گیری نشده",
                "priority": 0.8, "evidence": ev, "missing": []}

    perf = tools.read_category_performance(o["account_id"])
    gap = 0.0 if perf["realization"] is None else max(0.0, 1.0 - perf["realization"])
    perf_txt = (f"تحقق دسته {perf['category']} در {ACCOUNT_FA.get(o['account_id'], o['account_id'])} "
                f"({perf['month']}، تا روز {perf['last_sales_day']}) {pct(perf['realization'])}")
    ev.append({"ref": f"category:{o['account_id']}:{perf['month']}", "hour": None, "source": "فروش و هدف تا مقطع"})

    if case["issue_type"] == ISSUE_DISCOUNT:
        if o["observed_discount"] is None:
            return {"decision": CHECK, "action": "تکمیل قیمت مرجع یا مشخصات عرضه؛ درصد تخفیف بدون مخرج معتبر ساخته نمی‌شود",
                    "reason": "قیمت مرجع صفر یا مفقود است", "priority": 1.2, "evidence": ev,
                    "missing": ["قیمت مرجع معتبر"]}
        p = tools.read_valid_policy(o["account_id"], o["product_id"], case["scope_id"], o["location"], o["day"])
        if p is None:
            return {"decision": HUMAN, "action": "سیاست معتبری برای این عرضه و روز یافت نشد؛ تعیین سقف با مدیر",
                    "reason": "بدون سیاست، عبور از سقف قابل قضاوت نیست", "priority": 1.5, "evidence": ev,
                    "missing": ["سیاست تخفیف معتبر"]}
        ev.append({"ref": p["policy_id"], "hour": None, "source": f"سیاست معتبر روز {o['day']}"})
        if o["observed_discount"] <= p["max_discount"] + 1e-9:
            return {"decision": CHECK, "action": "تخفیف فعلی در سقف سیاست است؛ ثبت مشاهده به‌عنوان شاهد و ادامه پایش",
                    "reason": f"تخفیف {pct(o['observed_discount'])} ≤ سقف {pct(p['max_discount'])} ({p['policy_id']})",
                    "priority": 0.6, "evidence": ev, "missing": []}
        excess = o["observed_discount"] - p["max_discount"]
        exc = (f"؛ استثنای {p['expired_exception']} روز قبل منقضی شده و به امروز سرایت نمی‌کند"
               if p["expired_exception"] else "")
        return {"decision": ACTION,
                "action": f"ارجاع داخلی به {owner}: بررسی قیمت عرضه {case['scope_id']} در {o['location']} "
                          f"(تخفیف {pct(o['observed_discount'])} بالاتر از سقف {pct(p['max_discount'])})؛ هیچ تغییر قیمتی اعمال نمی‌شود",
                "reason": f"مشاهده تازه {o['observation_id']} (ساعت {o['observed_hour']:g}، سن {o['age_h']:g} ساعت): "
                          f"قیمت مرجع {o['reference_price']:,.0f} و فروش {o['sale_price']:,.0f} تومان؛ "
                          f"سیاست {p['policy_id']} سقف {pct(p['max_discount'])}{exc}. {perf_txt}.",
                "priority": round(2.0 + 10 * excess + 2 * gap, 3), "evidence": ev, "missing": []}

    # out of stock, fresh and valid
    stock = tools.read_account_stock(o["account_id"], o["product_id"])
    if stock is not None:
        ev.append({"ref": stock["report_id"], "hour": stock["report_hour"], "source": stock["level"]})
    if stock is not None and stock["available_units"] > 0:
        action = (f"ارجاع داخلی به {owner}: بررسی وضعیت عرضه همان فروشگاه ({o['location']}، {case['scope_id']}) "
                  f"و نگاشت موجودی آن؛ موجودی کل اکانت {stock['available_units']:,.0f} واحد است")
        level = "ناموجودی محلی در برابر موجودی مثبت کل اکانت: اختلاف سطح داده، نه کمبود کالا"
    else:
        action = f"ارجاع داخلی به {owner}: پیگیری تأمین موجودی برای {o['product_id']} و بررسی عرضه {o['location']}"
        level = "گزارش موجودی اکانت هم موجودی مثبت نشان نمی‌دهد"
    return {"decision": ACTION, "action": action,
            "reason": f"ناموجودی تازه و معتبر ({o['observation_id']}، ساعت {o['observed_hour']:g}، سن {o['age_h']:g} ساعت). "
                      f"{level}. {perf_txt}؛ ناموجودی تأییدشده در دسته عقب‌مانده از هدف اولویت بالاتری دارد.",
            "priority": round(3.0 + 4 * gap, 3), "evidence": ev,
            "missing": [] if stock is not None else ["گزارش موجودی اکانت"]}


def _decide_title(case, tools: Tools) -> dict:
    offers = tools.wb["offers"].set_index("شناسه عرضه تمرینی")
    uri = offers.at[case["scope_id"], "آدرس شبیه‌سازی عرضه"]
    e = tools.read_evidence(uri)
    ev = [] if e is None else [{"ref": uri, "hour": e["access_hour"], "source": e["content_type"]}]
    prod = tools.wb["products"].set_index("شناسه داخلی محصول").loc[case["product_id"]]
    m = matching.match_offer(offers.at[case["scope_id"], "نام خام پلتفرم"], prod["فرم"], prod["وزن (گرم)"],
                             prod["تعداد بسته تمرینی"], offers.at[case["scope_id"], "بارکد صفحه"])
    issues = "؛ ".join(m["issues"]) or "مغایرت قطعی دیده نشد"
    return {"decision": HUMAN,
            "action": f"تأیید نگاشت {case['scope_id']} به {case['product_id']} توسط مسئول محصول؛ تا تأیید، این عرضه در پایش قیمت استفاده نشود",
            "reason": f"نگاشت فقط نامزد است ({m['status']}). {issues}.",
            "priority": 1.0 if m["issues"] else 0.7, "evidence": ev, "missing": m["missing"]}


def _decide_media(case, tools: Tools) -> dict:
    r = tools.read_media_report(case["scope_id"])
    if r is None:
        return {"decision": HUMAN, "action": "گزارش اجرای این تعهد در دسترس نیست", "reason": "", "priority": 1.0,
                "evidence": [], "missing": ["گزارش اجرای رسانه"]}
    ev = [{"ref": r["report_id"], "hour": r["report_hour"], "source": "گزارش اجرای رسانه"}]
    if r["independent_check"] == rules.FETCH_ERROR or r["evidence_status"].startswith("شاهد ناکافی"):
        nxt = r.get("شاهد مستقل یا نمونه پیام") or r.get("شاهد گزارش اکانت")
        e = tools.read_evidence(nxt) if isinstance(nxt, str) and nxt.startswith("fixture://") else None
        if e is not None:
            ev.append({"ref": nxt, "hour": e["access_hour"], "source": e["content_type"]})
        return {"decision": CHECK,
                "action": f"دریافت دوباره شاهد مستقل برای {case['scope_id']}؛ عدم اجرا اعلام نشود تا شاهد معتبر برسد",
                "reason": f"شاهد مستقل گزارش {r['report_id']} با خطای دریافت ثبت شده؛ گزارش کمیِ اکانت به‌تنهایی کافی نیست",
                "priority": 1.3, "evidence": ev, "missing": ["شاهد مستقل معتبر از اجرای تبلیغ"]}
    what = "خلاقه" if case["issue_type"] == ISSUE_CREATIVE else "مقصد"
    key = "creative_check" if case["issue_type"] == ISSUE_CREATIVE else "destination_check"
    extra = "؛ جایگاه با برنامه هم‌خوان است" if r["placement_check"] == rules.TEXT_EQUAL else ""
    return {"decision": HUMAN,
            "action": f"بازبینی انسانی {what} اجراشده برای {case['scope_id']} در برابر مدیاپلن",
            "reason": f"مقایسه متنی {what}: «{r[key]}»{extra}. "
                      "برابری یا تفاوت متن پذیرش یا رد نهایی نیست؛ نسبت تحویل "
                      f"{pct(r['delivery_ratio'])} به‌تنهایی کافی نیست",
            "priority": 1.4, "evidence": ev, "missing": []}


# ---------------------------------------------------------------------- run + fixed queue

def run_agent(store: CaseStore, wb, as_of: float, case_ids: list[str] | None = None,
              broken_tools: set[str] | None = None) -> dict:
    """Review open cases, write one draft per case (skipped if an identical pending draft exists)."""
    run_id = "RUN-" + uuid.uuid4().hex[:8]
    t_start = time.perf_counter()
    results = []
    for c in store.cases(only_open=True):
        if case_ids and c["case_id"] not in case_ids:
            continue
        tools = Tools(wb, as_of, store, broken_tools)
        try:
            d = decide(c, tools)
        except ToolUnavailable as e:
            d = {"decision": CHECK, "action": f"ابزار {e} در دسترس نیست؛ پس از بازگشت ابزار دوباره بررسی شود و پرونده باز بماند",
                 "reason": f"ابزار {e} پاسخ نداد", "priority": 1.0, "evidence": [], "missing": [f"خروجی ابزار {e}"]}
        last = c["last_draft"]
        same = (last and last["approval_status"] == "در انتظار تأیید" and last["decision"] == d["decision"]
                and last["action"] == d["action"] and [x["ref"] for x in last["evidence"]] == [x["ref"] for x in d["evidence"]])
        draft_id = last["draft_id"] if same else tools.write_draft_action(
            c["case_id"], d["decision"], d["action"], d["reason"], d["priority"], d["evidence"], d["missing"], run_id)["draft_id"]
        results.append({"case_id": c["case_id"], "issue_type": c["issue_type"], "account_id": c["account_id"],
                        "scope_id": c["scope_id"], **d, "draft_id": draft_id, "reused_draft": bool(same),
                        "tools": [x["tool"] for x in tools.trace], "tool_calls": len(tools.trace),
                        "trace": tools.trace})
    results.sort(key=lambda r: -r["priority"])
    for i, r in enumerate(results, 1):
        r["rank"] = i
    return {"run_id": run_id, "as_of": as_of, "results": results,
            "elapsed_ms": round((time.perf_counter() - t_start) * 1000, 1),
            "tool_calls": sum(r["tool_calls"] for r in results), "llm_tokens": 0}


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
