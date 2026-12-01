"""Runs the workbook's 18 acceptance tests (sheet «آزمون‌ها») and records the actual result of each.

Usage: python -m core.acceptance  -> results/acceptance.json and results/acceptance_filled.xlsx
(the second is a copy of the workbook with the «نتیجه و شاهد اجرای تیم» column filled in).
"""

from __future__ import annotations

import copy
import inspect
import json
import os
import shutil
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from . import agent, cases, ingest, matching, monitor, rules, scenarios
from .monitor import at

ROOT = Path(__file__).resolve().parents[1]

# The acceptance run must be deterministic and offline: the 18 criteria are about the rules/tools, not a model.
# Same as tests/conftest.py: never call a real model here, even if .env configures one (a rate limit, 429, made
# the run wait on retries). Model quality is checked separately by scripts/llm_check.py.
os.environ["LLM_PROVIDER"] = "off"


def _store_at_cutoff(wb):
    st = cases.CaseStore()
    st.replay_history(wb)
    st.apply_findings(monitor.findings(wb), wb.config.cutoff_hours)
    return st


def t01_current_period(wb, path):
    r = rules.realization(wb).set_index(["account_id", "month"])
    t = rules.daily_targets(wb)
    out, ok = [], True
    for acc in ["ACC-DIGI", "ACC-OKALA", "ACC-SNAPP"]:
        b = r.loc[(acc, "بهمن")]
        curve = t[(t["account_id"] == acc) & (t["month"] == "بهمن") & (t["day"] <= 135)]
        camp = curve[curve["day_weight"] > 1]
        ok &= abs(curve["day_target"].sum() - b["target_to_date"]) < 1e-6 and b["days_elapsed"] == 15
        ok &= b["gap_to_plan"] != b["remaining_to_target"]
        out.append(f"{acc}: هدف تا مقطع {b['target_to_date']:.1f} (منحنی وزنی، {len(camp)} روز کمپین با وزن ۱٫۴)، "
                   f"فروش {b['sales_to_date']:.0f}، کسری برنامه {b['gap_to_plan']:.1f}، کسری ماه {b['remaining_to_target']:.0f}")
    return ok, "؛ ".join(out)


def t02_future_month(wb, path):
    w155 = ingest.load(path, config_override={"cutoff_day": 155})
    r = rules.realization(w155).set_index(["account_id", "month"])
    s155 = {m: r.loc[("ACC-OKALA", m), "realization_status"] for m in ["بهمن", "اسفند"]}
    back = rules.realization(ingest.load(path)).set_index(["account_id", "month"])
    s135 = back.loc[("ACC-OKALA", "اسفند"), "realization_status"]
    ok = all(v == rules.INSUFFICIENT_DATA for v in s155.values()) and s135 == "شروع نشده"
    return ok, f"روز ۱۵۵: بهمن «{s155['بهمن']}»، اسفند «{s155['اسفند']}» (صفر ساخته نشد)؛ پس از بازگرداندن به ۱۳۵: اسفند «{s135}»"


def t03_target_change(wb, path):
    w2 = copy.deepcopy(wb)
    mp = w2.tables["monthly_plan"]
    mask = (mp["month"] == "بهمن") & (mp["account_id"] == "ACC-OKALA")
    mp.loc[mask, "target_units"] *= 1.2
    a = rules.realization(wb).set_index(["account_id", "month"]).loc[("ACC-OKALA", "بهمن")]
    b = rules.realization(w2).set_index(["account_id", "month"]).loc[("ACC-OKALA", "بهمن")]
    ta, tb = rules.daily_targets(wb), rules.daily_targets(w2)
    d = lambda t: t[(t["account_id"] == "ACC-OKALA") & (t["day"] == 130)]["day_target"].iloc[0]
    ok = b["sales_to_date"] == a["sales_to_date"] and all(b[c] > a[c] for c in
                                                          ["target_to_date", "remaining_to_target", "required_daily_rate"]) and d(tb) > d(ta)
    return ok, (f"هدف اکالا در بهمن ×۱٫۲: هدف روز ۱۳۰ از {d(ta):.1f} به {d(tb):.1f}، تا مقطع از {a['target_to_date']:.0f} به "
                f"{b['target_to_date']:.0f}، مانده از {a['remaining_to_target']:.0f} به {b['remaining_to_target']:.0f}، "
                f"نرخ لازم از {a['required_daily_rate']:.1f} به {b['required_daily_rate']:.1f}؛ فروش گذشته {a['sales_to_date']:.0f} ثابت")


def _media_finding(wb, issue, commit):
    return [f for f in monitor.findings(wb) if f.issue_type == issue and f.scope_id == commit]


def t04_banner(wb, path):
    m = rules.media_checks(wb).set_index("report_id")
    f = _media_finding(wb, monitor.ISSUE_CREATIVE, "MEDIA-040")
    r = m.loc["EXEC-040"]
    ok = bool(f) and r["creative_check"] == rules.TEXT_DIFFERENT
    return ok, (f"MEDIA-040 (اکالا، بهمن): نسبت تحویل {r['delivery_ratio']:.2f} ولی خلاقه «{r['obs_creative']}» ≠ "
                f"«{r['creative']}» ← پرونده «خلاقه رسانه» ساخته شد؛ گزارش کمی به‌تنهایی پذیرفته نشد")


def t05_destination(wb, path):
    st = _store_at_cutoff(wb)
    c = st.open_case_for((monitor.ISSUE_DESTINATION, "ACC-DIGI", "MEDIA-028"))
    run = agent.run_agent(st, wb, wb.config.cutoff_hours, case_ids=[c["case_id"]])["results"][0]
    r = rules.media_checks(wb).set_index("report_id").loc["EXEC-028"]
    ok = r["placement_check"] == rules.TEXT_EQUAL and r["destination_check"] == rules.TEXT_DIFFERENT and run["decision"] == agent.HUMAN
    return ok, f"MEDIA-028 (دیجی‌کالا، دی): جایگاه «{r['placement_check']}»، مقصد «{r['destination_check']}» ← {c['case_id']}: {run['decision']}"


def t06_media_error(wb, path):
    st = _store_at_cutoff(wb)
    c = st.open_case_for((monitor.ISSUE_MEDIA_EVIDENCE, "ACC-DIGI", "MEDIA-037"))
    run = agent.run_agent(st, wb, wb.config.cutoff_hours, case_ids=[c["case_id"]])["results"][0]
    ok = run["decision"] == agent.CHECK and "read_evidence" in run["tools"] and "عدم اجرا اعلام نشود" in run["action"]
    return ok, f"MEDIA-037: {run['decision']} — {run['action']}؛ ابزارها: {' → '.join(run['tools'])}"


def t07_sampling(wb, path):
    s = wb["sampling"]
    g = s.groupby(["دور", "شناسه اکانت", "لوکیشن"]).agg(score=("امتیاز قرعه خوشه", "first"),
                                                         sel=("نتیجه انتخاب", lambda x: (x == "منتخب").any())).reset_index()
    bad, n = [], 0
    for (rnd, acc), x in g.groupby(["دور", "شناسه اکانت"]):
        n += 1
        chosen = set(x[x["sel"]]["لوکیشن"])
        lowest = set(x.nsmallest(2, "score")["لوکیشن"])
        if len(x) != 6 or len(chosen) != 2 or chosen != lowest:
            bad.append((rnd, acc))
    seeds = s.groupby("دور")["seed بازتولید"].nunique().max()
    targeted = wb["observations"]["sample_type"].astype(str).str.startswith("هدفمند").sum()
    in_draw = wb["observations"][wb["observations"]["sample_type"].astype(str).str.startswith("هدفمند")]["شناسه قرعه"].notna().sum()
    ok = not bad and seeds == 1 and in_draw == 0
    return ok, (f"{n} ترکیب دور×اکانت: در همه ۲ لوکیشن از ۶ و همان دو امتیاز کمتر انتخاب شده؛ هر دور یک seed؛ "
                f"{targeted} مشاهده هدفمند جدا از قرعه پایه (شناسه قرعه ندارند: {in_draw == 0})")


def t08_names(wb, path):
    mt = matching.match_all(wb)
    norm_same = mt[mt["status"] == matching.MATCH]
    reordered = sum(matching.normalize(t) != matching.normalize(r) for t, r in zip(norm_same["title"], norm_same["reference_name"]))
    mism = mt[mt["status"] != matching.MATCH]
    kinds = {"وزن": 0, "واحد": 0, "تعداد": 0, "مدل": 0}
    for issues, missing in zip(mism["issues"], mism["missing"]):
        for k in kinds:
            kinds[k] += any(k in i for i in issues + missing)
    ok = len(mism) == 12 and reordered > 0
    return ok, (f"{len(norm_same)} عرضه با ترتیب کلمات یا ارقام متفاوت ({reordered} مورد با متن متفاوت از نام رسمی) هشدار غلط نساختند؛ "
                f"{len(mism)} مورد ارجاع شد (وزن {kinds['وزن']}، واحد {kinds['واحد']}، تعداد در بسته {kinds['تعداد']}، مدل نامشخص/مغایر {kinds['مدل']})")


def t09_exception(wb, path):
    c = rules.discount_checks(wb).set_index("observation_id")
    a, b = c.loc["OBS-EXC-134"], c.loc["OBS-EXC-135"]
    st = _store_at_cutoff(wb)
    run = agent.run_agent(st, wb, wb.config.cutoff_hours, case_ids=["CASE-007"])["results"][0]
    ok = a["policy_id"] == "POL-22" and not a["breach"] and b["policy_id"] == "POL-8" and b["breach"] and "POL-22" in run["reason"]
    return ok, (f"روز ۱۳۴: {a['policy_id']} سقف {a['discount_cap']:.0%}، عبور: {bool(a['breach'])}؛ روز ۱۳۵: {b['policy_id']} سقف "
                f"{b['discount_cap']:.0%}، عبور: {bool(b['breach'])}؛ دلیل عامل برای CASE-007 به منقضی‌شدن POL-22 اشاره دارد")


def t10_oos_error_fix(wb, path):
    st = cases.CaseStore()
    h133, h134, h135 = 3179.0, 3209.0, 3233.0
    st.apply_findings([f for f in monitor.findings(at(wb, h133)) if f.scope_id == "OFFER-022"], h133)
    cid = st.open_case_for((monitor.ISSUE_OOS, "ACC-OKALA", "OFFER-022"))["case_id"]
    d = agent.run_agent(st, wb, h133 + 0.5, case_ids=[cid])["results"][0]
    st.approve(d["draft_id"], "کارشناس اکالا", h133 + 1)
    st.follow_up(at(wb, h134), h134)
    s134 = st.case(cid)["status"]
    try:
        st.close(cid, "کارشناس اکالا", h134 + 0.5)
        closed_on_error = True
    except cases.CaseError:
        closed_on_error = False
    st.follow_up(at(wb, h135), h135)
    s135 = st.case(cid)["status"]
    st.close(cid, "کارشناس اکالا", h135 + 0.5)
    ok = s134 == cases.FOLLOWING and not closed_on_error and s135 == cases.REVIEW and st.case(cid)["status"] == cases.CLOSED
    evs = " → ".join(f"{e['event_type']}({e['evidence_ref']})" for e in st.case(cid)["events"]
                     if e["event_type"] in (cases.EV_OPEN, cases.EV_FETCH_ERROR, cases.EV_RESOLVED, cases.EV_CLOSE))
    return ok, f"OFFER-022: {evs}؛ پس از خطا وضعیت «{s134}» و بستن رد شد؛ رفع فقط با مشاهده تازه همان عرضه و بستن انسانی"


def t11_reimport(wb, path):
    store = ingest.SalesStore(wb["sales"])
    imp = wb["test_imports"]
    rows = [(ingest.parse_sales_payload(r["محتوای خام JSON"]), int(r["ترتیب اصلاح"]), r["شناسه انتقال"])
            for _, r in imp[imp["نوع داده"] == "فروش"].iterrows()]
    for x in rows:
        store.upsert(*x)
    a = store.frame()[["net_units", "consumer_sales_toman", "brand_discount_support_toman"]].sum()
    for x in rows:
        store.upsert(*x)
    b = store.frame()[["net_units", "consumer_sales_toman", "brand_discount_support_toman"]].sum()
    st = _store_at_cutoff(wb)
    c1 = st.counts()
    st.apply_findings(monitor.findings(wb), wb.config.cutoff_hours)
    st.follow_up(wb, wb.config.cutoff_hours)
    c2 = st.counts()
    ok = (a == b).all() and c1 == c2
    return ok, (f"فروش خالص {a['net_units']:,.0f} و هزینه حمایت تخفیف {a['brand_discount_support_toman']:,.0f} پس از ورود دوباره ثابت؛ "
                f"پرونده‌ها {c1['cases']} و رویدادها {c1['events']} پس از پایش دوباره ثابت")


def t12_two_levels(wb, path):
    st = _store_at_cutoff(wb)
    c = st.open_case_for((monitor.ISSUE_OOS, "ACC-DIGI", "OFFER-013"))
    run = agent.run_agent(st, wb, wb.config.cutoff_hours, case_ids=[c["case_id"]])["results"][0]
    ok = c["details"]["data_level_conflict"] and "همان فروشگاه" in run["action"]
    return ok, (f"OBS-058: ناموجود در {c['location']} ولی موجودی کل اکانت {c['details']['account_available_units']:,.0f}؛ "
                f"عامل: {run['action']}")


def t13_denominator(wb, path):
    obs = wb["observations"].copy()
    obs.loc[obs["observation_id"] == "OBS-001", "reference_price"] = 0
    o = rules.observation_status(obs, wb.config).set_index("observation_id").loc["OBS-001"]
    raw = ingest.read_tables(path)[ingest.SHEETS["evidence"]]
    future = int((raw["زمان دسترسی (ساعت سناریو)"] > wb.config.cutoff_hours).sum())
    visible_future = int((wb["evidence"]["access_hour"] > wb.config.cutoff_hours).sum())
    sc = scenarios.error_scenario(wb)
    stale = sc["steps"][-1]            # the last step of the error scenario is the stale-evidence one
    ok = pd.isna(o["observed_discount"]) and o["discount_status"] == rules.UNKNOWN and visible_future == 0 and stale["pass"]
    return ok, (f"قیمت مرجع صفر ← تخفیف «{o['discount_status']}»؛ {future} شاهد آینده در فایل و {visible_future} قابل‌دیدن؛ "
                f"شاهد کهنه ← {stale['actual']}")


def t14_agent_vs_fixed(wb, path):
    c = scenarios.compare(wb, wb)
    ok = c["agent_correct"] >= c["fixed_correct"] and len(c["examples"]) > 0
    return ok, (f"اقدام درست: عامل {c['agent_correct']}/{c['n']}، صف ثابت {c['fixed_correct']}/{c['n']}؛ رتبه درست: عامل "
                f"{c['agent_rank_correct']}/{c['n_ranked']}، صف ثابت {c['fixed_rank_correct']}/{c['n_ranked']}؛ "
                f"هزینه عامل: {c['cost']['agent_tool_calls']} فراخوانی ابزار، {c['cost']['agent_ms']:.0f} میلی‌ثانیه، "
                f"{c['cost']['llm_tokens']} توکن LLM؛ {len(c['examples'])} مثال اقدام دقیق‌تر از صف ثابت")


def t15_evidence(wb, path):
    ev = wb["evidence"]
    empty = int(ev["content"].isna().sum() + (ev["content"].astype(str).str.strip() == "").sum())
    obs_uris = set(wb["observations"]["آدرس شاهد شبیه‌سازی"])
    missing = len(obs_uris - set(ev["uri"]))
    tools_early = agent.Tools(wb, 3000.0, cases.CaseStore())
    early = tools_early.read_evidence("fixture://observation/OBS-OOS-135")
    tools_now = agent.Tools(wb, wb.config.cutoff_hours, cases.CaseStore())
    now = tools_now.read_evidence("fixture://observation/OBS-OOS-135")
    ok = empty == 0 and missing == 0 and early is None and now is not None and now["access_hour"] <= wb.config.cutoff_hours
    return ok, (f"{len(ev)} شاهد قابل‌دیدن، {empty} بدون محتوا؛ {missing} نشانی مشاهده بدون سند؛ "
                f"خواندن OBS-OOS-135 در ساعت ۳۰۰۰ ← {'هیچ (آینده خوانده نشد)' if early is None else 'خوانده شد!'}، در مقطع ← نسخه ساعت {now['access_hour']:g}")


def t16_revisions(wb, path):
    store = ingest.SalesStore(wb["sales"])
    imp = wb["test_imports"]
    res = []
    for _, r in imp[imp["نوع داده"] == "فروش"].sort_values(["زمان دریافت (ساعت سناریو)", "شناسه انتقال"]).iterrows():
        row = ingest.parse_sales_payload(r["محتوای خام JSON"])
        res.append(f"{r['شناسه انتقال']}: {store.upsert(row, int(r['ترتیب اصلاح']), r['شناسه انتقال']).status}")
    ok = store.rows["SALE-00001"]["ordered"] == 49 and len(store.held) == 1
    return ok, "؛ ".join(res) + f" ← SALE-00001 سفارش {store.rows['SALE-00001']['ordered']}، {len(store.held)} مورد متعارض برای بررسی"


def t17_replay(wb, path):
    st = cases.CaseStore()
    rep = st.replay_history(wb)
    same = sum(r["rebuilt_status"] == r["sheet_status"] for r in rep)
    viol = sum(len(r["violations"]) for r in rep)
    c2 = st.case("CASE-002")
    rej = [e for e in c2["events"] if e["event_type"].startswith("رد")]
    fe = [e for e in st.case("CASE-006")["events"] if e["event_type"] == cases.EV_FETCH_ERROR]
    ok = same == len(rep) and viol == 0 and len(rej) == 1 and fe and fe[0]["status_after"] == cases.FOLLOWING
    return ok, (f"{same}/{len(rep)} پرونده با وضعیت ثبت‌شده هم‌خوان، {viol} نقض قاعده؛ رد در CASE-002 ارجاعی نساخت "
                f"(ارجاع فقط پس از تأیید)؛ خطای دریافت CASE-006 وضعیت را «{fe[0]['status_after']}» نگه داشت")


def t18_reference_separation(wb, path):
    srcs = {m.__name__: inspect.getsource(m) for m in (agent, rules, monitor, cases, scenarios)}
    hits = [n for n, s in srcs.items() if 'wb["reference"]' in s or "مرجع محاسبات" in s or "\"reference\"]" in s]
    tool_names = [n for n in dir(agent.Tools) if n.startswith(("read_", "write_"))]
    ok = not hits
    return ok, f"ماژول‌های قواعد، پایش، پرونده و عامل به شیت مرجع ارجاع ندارند ({'هیچ' if not hits else hits})؛ ابزارهای عامل: {', '.join(tool_names)}"


TESTS = [t01_current_period, t02_future_month, t03_target_change, t04_banner, t05_destination, t06_media_error,
         t07_sampling, t08_names, t09_exception, t10_oos_error_fix, t11_reimport, t12_two_levels, t13_denominator,
         t14_agent_vs_fixed, t15_evidence, t16_revisions, t17_replay, t18_reference_separation]


def run(path=ROOT / "data" / "active_sample.xlsx") -> dict:
    wb = ingest.load(path)
    sheet = wb["acceptance_tests"].reset_index(drop=True)
    out = []
    for i, fn in enumerate(TESTS):
        row = sheet.iloc[i]
        try:
            ok, actual = fn(wb, path)
        except Exception as e:          # report, don't hide
            ok, actual = False, f"خطا در اجرا: {type(e).__name__}: {e}"
        out.append({"n": i + 1, "name": row["نام آزمون"], "input": row["ورودی یا تغییر"],
                    "criterion": row["معیار پذیرش"], "actual": actual, "pass": bool(ok), "function": fn.__name__})
    return {"passed": sum(x["pass"] for x in out), "total": len(out), "tests": out}


def export_xlsx(res: dict, src: Path, dst: Path) -> None:
    """Copy the workbook and write each actual result into «نتیجه و شاهد اجرای تیم»."""
    from openpyxl import load_workbook
    shutil.copyfile(src, dst)
    wbx = load_workbook(dst)
    ws = wbx[ingest.SHEETS["acceptance_tests"]]
    tab = next(iter(ws.tables.values()))
    first_row = int("".join(ch for ch in tab.ref.split(":")[0] if ch.isdigit()))
    header = [c.value for c in ws[first_row]]
    col = header.index("نتیجه و شاهد اجرای تیم") + 1
    for i, t in enumerate(res["tests"]):
        ws.cell(row=first_row + 1 + i, column=col, value=("✔ قبول — " if t["pass"] else "✘ رد — ") + t["actual"])
    wbx.save(dst)


if __name__ == "__main__":
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "data" / "active_sample.xlsx"
    res = run(path)
    (ROOT / "results").mkdir(exist_ok=True)
    (ROOT / "results" / "acceptance.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    export_xlsx(res, path, ROOT / "results" / "acceptance_filled.xlsx")
    for t in res["tests"]:
        print(f"{t['n']:2d} {'PASS' if t['pass'] else 'FAIL'}  {t['name']}: {t['actual'][:150]}")
    print(f"\n{res['passed']}/{res['total']} passed")
