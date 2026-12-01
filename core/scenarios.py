"""The brief's demo scenario (synthetic data), run through the SAME rules, case store and agent.

Okala: category sales 800 vs target 1000 (80%); one SKU out of stock in a Tehran store.
Snapp: the same SKU at reference 100,000 and sale 75,000 toman (25%); approved cap 20%, no exception.
Team assumption: a confirmed stock-out in a category behind target has higher priority.

Steps (main):  1 view  2 cases + agent  3 approve -> fresh obs back to orderable -> owner closes
Error variant: repeat from the open case; the next Okala observation is a fetch error.
Every step records expected output, actual output and pass/fail.
"""

from __future__ import annotations

import copy

import pandas as pd

from . import agent, rules
from .cases import CLOSED, FOLLOWING, REVIEW, CaseError, CaseStore
from .ingest import Workbook
from .monitor import ISSUE_DISCOUNT, ISSUE_OOS, findings

DAY = 30
H = lambda hh: (DAY - 1) * 24 + hh            # scenario hour on day 30
SKU = "PRD-CLEAR-450G"
OK_OFFER, SN_OFFER = "OFFER-S-OK-01", "OFFER-S-SN-01"
CITY, STORE = "تهران", "فروشگاه ونک"


def _obs(oid, acc, offer, avail, ref, sale, hour):
    return {"observation_id": oid, "round": "سناریوی بریف", "day": DAY, "account_id": acc, "offer_id": offer,
            "product_id": SKU, "city": CITY, "location": STORE, "availability": avail,
            "reference_price": ref, "sale_price": sale, "observed_hour": float(hour), "access_hour": float(hour),
            "revision": 1, "sample_type": "هدفمند", "آدرس شاهد شبیه‌سازی": f"fixture://scenario/{oid}",
            "متن شاهد": "داده ساختگی سناریوی بریف"}


def _fmt_counts(c: dict) -> str:
    fa = {'cases': 'پرونده', 'open': 'باز', 'events': 'رویداد', 'drafts': 'پیش‌نویس', 'referrals': 'ارجاع'}
    return '، '.join(f'{v} {fa.get(k, k)}' for k, v in c.items())


def build_world(base: Workbook, observations: list[dict], as_of: float) -> Workbook:
    """A small synthetic world with the same table shapes as the workbook."""
    w = copy.copy(base)
    w.config = copy.copy(base.config)
    w.config.cutoff_day, w.config.cutoff_hour_of_day = DAY, as_of - (DAY - 1) * 24
    w.config.last_complete_sales_day = DAY
    t = {k: v.iloc[0:0].copy() for k, v in base.tables.items()}

    plan = [{"day": d, "month": "سناریو", "account_id": a, "day_weight": 1.0}
            for a in ("ACC-OKALA", "ACC-SNAPP") for d in range(1, DAY + 1)]
    t["daily_plan"] = pd.DataFrame(plan)
    t["monthly_plan"] = pd.DataFrame([
        {"month": "سناریو", "month_order": 1, "account_id": "ACC-OKALA", "target_units": 1000,
         "media_budget_toman": 0, "discount_budget_toman": 10_000_000},
        {"month": "سناریو", "month_order": 1, "account_id": "ACC-SNAPP", "target_units": 1000,
         "media_budget_toman": 0, "discount_budget_toman": 10_000_000}])
    sales = []
    for acc, total in (("ACC-OKALA", 800), ("ACC-SNAPP", 950)):
        per = [total // DAY + (1 if d <= total % DAY else 0) for d in range(1, DAY + 1)]
        for d, u in zip(range(1, DAY + 1), per):
            sales.append({"record_id": f"S-{acc}-{d}", "day": d, "month": "سناریو", "account_id": acc,
                          "product_id": SKU, "net_units": u, "brand_discount_support_toman": u * 100000 * 0.1 * 0.6,
                          "consumer_sales_toman": u * 90000.0, "revision": 1})
    t["sales"] = pd.DataFrame(sales)
    t["policies"] = pd.DataFrame([{"policy_id": "POL-S1", "account_id": a, "product_scope": "*",
                                   "offer_scope": "همه عرضه‌های کیس", "location_scope": "همه موقعیت‌های کیس",
                                   "start_day": 1, "end_day": 60, "max_discount": 0.20, "priority": 10,
                                   "title": "سقف مصوب سناریو", "approval_status": "مصوب فرضی"}
                                  for a in ("ACC-OKALA", "ACC-SNAPP")])
    t["stock"] = pd.DataFrame([{"report_id": "STOCK-S-OK", "account_id": "ACC-OKALA", "product_id": SKU,
                                "available_units": 300.0, "net_units_7d": 190.0, "report_hour": H(8), "revision": 1}])
    t["offers"] = base["offers"][base["offers"]["شناسه عرضه تمرینی"] == "OFFER-001"].copy().iloc[0:0]
    t["products"] = base["products"].copy()          # catalogue only: product names in the agent's messages
    t["observations"] = pd.DataFrame([o for o in observations if o["access_hour"] <= as_of])
    t["evidence"] = pd.DataFrame([{"uri": o["آدرس شاهد شبیه‌سازی"], "content_type": "مشاهده سناریو",
                                   "created_hour": o["observed_hour"], "access_hour": o["access_hour"],
                                   "related_record": o["observation_id"], "content": o["availability"]}
                                  for o in observations if o["access_hour"] <= as_of])
    w.tables = t
    return w


BASE_OBS = [_obs("OBS-S-OK-1", "ACC-OKALA", OK_OFFER, "ناموجود", 100000, 90000, H(9)),
            _obs("OBS-S-SN-1", "ACC-SNAPP", SN_OFFER, "قابل سفارش", 100000, 75000, H(9))]
FIX_OBS = _obs("OBS-S-OK-2", "ACC-OKALA", OK_OFFER, "قابل سفارش", 100000, 90000, H(13))
ERR_OBS = _obs("OBS-S-OK-2E", "ACC-OKALA", OK_OFFER, "خطای دریافت", None, None, H(13))

# What the team expects (written before running): used for agent vs fixed-queue comparison.
# An action is accepted if it contains ANY of the keywords (so a differently worded but equivalent
# fixed-queue action still counts). Rank is scored separately.
EXPECTED = {
    "main": {("ناموجودی", "ACC-OKALA"): {"decision": agent.ACTION, "keywords": ["همان فروشگاه"],
                                          "label": "بررسی وضعیت عرضه همان فروشگاه", "rank": 1},
             ("تخفیف", "ACC-SNAPP"): {"decision": agent.ACTION, "keywords": ["قیمت"],
                                      "label": "ارجاع داخلی برای بررسی قیمت", "rank": 2}},
    "fetch_error": {("ناموجودی", "ACC-OKALA"): {"decision": agent.CHECK, "keywords": ["بررسی منبع"],
                                                 "label": "بررسی منبع؛ پرونده باز بماند"}},
    "stale": {("ناموجودی", "ACC-OKALA"): {"decision": agent.CHECK, "keywords": ["دریافت تازه"],
                                           "label": "دریافت تازه پیش از تصمیم"}},
}


class Run:
    def __init__(self, base: Workbook):
        self.base, self.store, self.steps = base, CaseStore(), []

    def world(self, obs, as_of):
        return build_world(self.base, obs, as_of)

    def step(self, title, as_of, expected, actual, ok, data=None):
        self.steps.append({"n": len(self.steps) + 1, "title": title, "as_of": as_of, "expected": expected,
                           "actual": actual, "pass": bool(ok), "data": data or {}})

    def case_of(self, issue, acc):
        return next(c for c in self.store.cases() if c["issue_type"] == issue and c["account_id"] == acc)


def _until_open_cases(base: Workbook) -> tuple[Run, dict]:
    r = Run(base)
    w = r.world(BASE_OBS, H(9.5))
    real = rules.realization(w)
    ok_real = float(real[real["account_id"] == "ACC-OKALA"]["realization_to_date"].iloc[0])
    chk = rules.discount_checks(w).set_index("observation_id")
    sn_disc = float(chk.at["OBS-S-SN-1", "observed_discount"])
    r.step("وضعیت صبح هر دو اکانت", H(9.5), "تحقق اکالا ۸۰٪ و تخفیف مشاهده‌شده اسنپ ۲۵٪",
           f"تحقق اکالا {ok_real * 100:.1f}٪؛ تخفیف اسنپ {sn_disc * 100:.1f}٪ (سقف {chk.at['OBS-S-SN-1', 'discount_cap'] * 100:.0f}٪)",
           abs(ok_real - 0.8) < 1e-9 and abs(sn_disc - 0.25) < 1e-9,
           {"okala_realization": ok_real, "snapp_discount": sn_disc})

    res = r.store.apply_findings(findings(w), H(9.5))
    types = sorted((c["issue_type"], c["account_id"]) for c in r.store.cases())
    r.step("ساخت پرونده برای هر مشکل", H(9.5), "پرونده ناموجودی برای اکالا و پرونده عبور از سقف تخفیف برای اسنپ",
           "، ".join(f"{a}: {t}" for t, a in types), types == [("تخفیف", "ACC-SNAPP"), ("ناموجودی", "ACC-OKALA")],
           {"created": res["created"]})

    run = agent.run_agent(r.store, w, H(9.6))
    by = {(x["issue_type"], x["account_id"]): x for x in run["results"]}
    ok = by[(ISSUE_OOS, "ACC-OKALA")]
    sn = by[(ISSUE_DISCOUNT, "ACC-SNAPP")]
    cond = (ok["decision"] == agent.ACTION and "همان فروشگاه" in ok["action"] and ok["rank"] == 1
            and "read_category_performance" in ok["tools"] and "read_valid_policy" in sn["tools"]
            and any(e["ref"] == "OBS-S-OK-1" and e["hour"] == H(9) for e in ok["evidence"]))
    r.step("عامل مشکل‌ها را بررسی و اولویت‌بندی می‌کند", H(9.6),
           "عامل منبع و زمان مشاهده و سیاست را بخواند، دلیل اولویت را بنویسد و برای اکالا بررسی وضعیت عرضه همان فروشگاه را پیشنهاد دهد",
           f"رتبه ۱: {ok['case_id']} ({ok['decision']}) — {ok['action']} | رتبه ۲: {sn['case_id']} — {sn['action']}",
           cond, {"agent_run": run})
    return r, {"okala": ok, "snapp": sn, "world": w}


def main_scenario(base: Workbook) -> dict:
    r, ctx = _until_open_cases(base)
    ok, sn = ctx["okala"], ctx["snapp"]

    ref = r.store.approve(ok["draft_id"], "کارشناس اکالا", H(10))
    r.store.reject(sn["draft_id"], "کارشناس اسنپ", H(10), "نیاز به هماهنگی با مسئول قیمت")
    sn_case = r.store.case(sn["case_id"])
    r.step("تأیید و رد توسط کارشناس", H(10),
           "تأیید ارجاع داخلی اکالا یک ارجاع بسازد؛ رد پیشنهاد اسنپ هیچ ارجاعی نسازد",
           f"ارجاع {ref} برای اکالا؛ ارجاع‌های اسنپ: {len(sn_case['referrals'])}",
           bool(ref) and len(sn_case["referrals"]) == 0 and r.store.case(ok["case_id"])["status"] == FOLLOWING)

    obs2 = BASE_OBS + [FIX_OBS]
    w2 = r.world(obs2, H(13.5))
    ch = r.store.follow_up(w2, H(13.5))
    st = r.store.case(ok["case_id"])["status"]
    r.step("ساعت ۱۳: کالا دوباره موجود دیده می‌شود", H(13.5), "مشاهده تازه همان عرضه به پرونده وصل شود و رفع مشکل ثبت شود (در انتظار بازبینی)",
           f"{'، '.join(c['event_type'] + ' ' + c['observation_id'] for c in ch)} ← وضعیت: {st}", st == REVIEW)

    try:
        r.store.close(ok["case_id"], "عامل", H(13.6))
        agent_closed = True
    except CaseError:
        agent_closed = False
    r.store.close(ok["case_id"], "کارشناس اکالا", H(14))
    st = r.store.case(ok["case_id"])["status"]
    r.step("بستن توسط مسئول", H(14), "عامل نتواند ببندد؛ مسئول پرونده آن را ببندد",
           f"بستن توسط عامل: {'انجام شد' if agent_closed else 'رد شد'}؛ وضعیت پس از اقدام مسئول: {st}",
           (not agent_closed) and st == CLOSED)
    return {"name": "سناریوی اصلی بریف", "steps": r.steps, "cases": r.store.cases(), "counts": r.store.counts()}


def error_scenario(base: Workbook) -> dict:
    r, ctx = _until_open_cases(base)
    ok = ctx["okala"]
    r.store.approve(ok["draft_id"], "کارشناس اکالا", H(10))
    obs2 = BASE_OBS + [ERR_OBS]
    w2 = r.world(obs2, H(13.5))
    ch = r.store.follow_up(w2, H(13.5))
    st = r.store.case(ok["case_id"])["status"]
    r.step("ساعت ۱۳: دریافت اطلاعات اکالا خطا می‌دهد", H(13.5), "خطای دریافت به پرونده وصل شود ولی رفع محسوب نشود",
           f"{'، '.join(c['event_type'] for c in ch)} ← وضعیت: {st}", st == FOLLOWING and ch and ch[0]["event_type"] == "دریافت خطادار")

    run = agent.run_agent(r.store, w2, H(13.6), case_ids=[ok["case_id"]])
    x = run["results"][0]
    r.step("عامل پس از خطا", H(13.6), "عامل بررسی منبع را پیشنهاد دهد (بررسی تکمیلی)",
           f"{x['decision']} — {x['action']}", x["decision"] == agent.CHECK and "بررسی منبع" in x["action"],
           {"agent_run": run})

    try:
        r.store.close(ok["case_id"], "کارشناس اکالا", H(14))
        closed = True
    except CaseError as e:
        closed, msg = False, str(e)
    r.step("تلاش برای بستن", H(14), "پرونده باز با خطای دریافت بسته نشود",
           "بسته شد" if closed else f"بسته نشد: {msg}", not closed)

    before = r.store.counts()
    r.store.apply_findings(findings(w2), H(14.5))
    r.store.follow_up(w2, H(14.5))
    agent.run_agent(r.store, w2, H(13.6), case_ids=[ok["case_id"]])
    after = r.store.counts()
    r.step("اجرای دوباره با همان داده", H(14.5), "هیچ پرونده، شاهد یا پیش‌نویس تکراری ساخته نشود",
           f"قبل: {_fmt_counts(before)} ← بعد: {_fmt_counts(after)}", before == after)

    w3 = r.world(obs2, H(20))
    run3 = agent.run_agent(r.store, w3, H(20), case_ids=[ctx["snapp"]["case_id"]])
    y = run3["results"][0]
    r.step("اطلاعات قدیمی (ساعت ۲۰)", H(20), "با شاهد ۱۱ساعته، عامل دریافت تازه را پیشنهاد دهد نه اقدام",
           f"{y['decision']} — {y['action']}", y["decision"] == agent.CHECK and "دریافت تازه" in y["action"],
           {"agent_run": run3})
    return {"name": "تکرار با خطای دریافت", "steps": r.steps, "cases": r.store.cases(), "counts": r.store.counts()}


# ---------------------------------------------------------------------- agent vs fixed queue

def compare(base: Workbook, wb_real: Workbook | None = None) -> dict:
    """Same scenarios, same data: agent output vs the fixed-rules queue, scored against EXPECTED."""
    rows = []

    def score(variant, store, run):
        fq = {(x["issue_type"], store.case(x["case_id"])["account_id"]): x for x in agent.fixed_queue(store)}
        ag = {(x["issue_type"], x["account_id"]): x for x in run["results"]}
        for key, exp in EXPECTED[variant].items():
            a, f = ag.get(key), fq.get(key)
            if a is None:
                continue
            hit = lambda text: any(k in text for k in exp["keywords"])
            a_ok = a["decision"] == exp["decision"] and hit(a["action"])
            f_ok = exp["decision"] == agent.ACTION and hit(f["action"])     # the fixed queue always "acts"
            has_rank = "rank" in exp
            rows.append({"variant": variant, "case": f"{key[0]} / {key[1]}",
                         "expected": f"{exp['decision']}: {exp['label']}" + (f" (رتبه {exp['rank']})" if has_rank else ""),
                         "agent": f"{a['decision']}: {a['action']} (رتبه {a['rank']})", "agent_ok": a_ok,
                         "agent_rank_ok": (a["rank"] == exp["rank"]) if has_rank else None,
                         "agent_tools": a["tools"], "agent_evidence": [e["ref"] for e in a["evidence"]],
                         "fixed": f"{f['action']} (رتبه {f['rank']})", "fixed_ok": f_ok,
                         "fixed_rank_ok": (f["rank"] == exp["rank"]) if has_rank else None,
                         "agent_stops_on_bad_data": a["decision"] != agent.ACTION if exp["decision"] != agent.ACTION else None})

    r, ctx = _until_open_cases(base)
    score("main", r.store, ctx and r.steps[-1]["data"]["agent_run"])
    for variant, extra, as_of in (("fetch_error", [ERR_OBS], H(13.6)), ("stale", [], H(20))):
        r2, ctx2 = _until_open_cases(base)
        r2.store.approve(ctx2["okala"]["draft_id"], "کارشناس اکالا", H(10))
        w = r2.world(BASE_OBS + extra, as_of)
        r2.store.follow_up(w, as_of)
        score(variant, r2.store, agent.run_agent(r2.store, w, as_of))

    examples = []
    if wb_real is not None:
        st = CaseStore()
        st.replay_history(wb_real)
        st.apply_findings(findings(wb_real), wb_real.config.cutoff_hours)
        run = agent.run_agent(st, wb_real, wb_real.config.cutoff_hours)
        fq = {x["case_id"]: x for x in agent.fixed_queue(st)}
        for x in run["results"]:
            f = fq[x["case_id"]]
            if x["issue_type"] == "ناموجودی" and "همان فروشگاه" in x["action"]:
                examples.append({"case_id": x["case_id"], "agent": x["action"], "fixed": f["action"],
                                 "why": "عامل با خواندن گزارش موجودی اکانت دید موجودی کل مثبت است؛ مشکل در سطح فروشگاه است نه تأمین"})
            if x["issue_type"] == "شاهد رسانه ناکافی":
                examples.append({"case_id": x["case_id"], "agent": x["action"], "fixed": f["action"],
                                 "why": "صف ثابت با خطای دریافت عدم اجرا را اعلام می‌کند؛ عامل مدرک بعدی را می‌خواهد"})
        cost = {"agent_ms": run["elapsed_ms"], "agent_tool_calls": run["tool_calls"], "llm_tokens": run["llm_tokens"],
                "fixed_ms": 0.0, "fixed_tool_calls": 0, "open_cases": len(run["results"])}
    else:
        cost = {}
    ranked = [r for r in rows if r["agent_rank_ok"] is not None]
    return {"rows": rows, "n": len(rows),
            "agent_correct": sum(r["agent_ok"] for r in rows), "fixed_correct": sum(r["fixed_ok"] for r in rows),
            "n_ranked": len(ranked), "agent_rank_correct": sum(r["agent_rank_ok"] for r in ranked),
            "fixed_rank_correct": sum(r["fixed_rank_ok"] for r in ranked),
            "examples": examples, "cost": cost}
