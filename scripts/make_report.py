"""Writes docs/04_demo_and_acceptance.md from code output (no hand-typed results).

Usage: python scripts/make_report.py
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from core import acceptance, ingest, scenarios  # noqa: E402

DATA = ROOT / "data" / "active_sample.xlsx"


def esc(t) -> str:
    return str(t).replace("|", "¦").replace("\n", " ")


def main():
    wb = ingest.load(DATA)
    acc = acceptance.run(DATA)
    (ROOT / "results").mkdir(exist_ok=True)
    (ROOT / "results" / "acceptance.json").write_text(json.dumps(acc, ensure_ascii=False, indent=1), encoding="utf-8")
    acceptance.export_xlsx(acc, DATA, ROOT / "results" / "acceptance_filled.xlsx")
    main_s, err_s, cmp_ = scenarios.main_scenario(wb), scenarios.error_scenario(wb), scenarios.compare(wb, wb)

    L = ["# نمایش سناریو، حالت خطا، مقایسه با صف ثابت و نتیجه آزمون‌های پذیرش", "",
         "> این فایل با `python scripts/make_report.py` از خروجی کد ساخته شده است و هیچ عددی دستی نوشته نشده.", ""]
    for title, sc in [("سناریوی اصلی", main_s), ("حالت خطا", err_s)]:
        ok = sum(s["pass"] for s in sc["steps"])
        L += [f"## {title}: {ok} از {len(sc['steps'])} گام قبول", "",
              "| # | گام | ساعت سناریو | خروجی مورد انتظار | نتیجه واقعی | وضعیت |", "|---|---|---|---|---|---|"]
        for s in sc["steps"]:
            L.append(f"| {s['n']} | {esc(s['title'])} | {s['as_of']:g} | {esc(s['expected'])} | {esc(s['actual'])} | "
                     f"{'قبول' if s['pass'] else 'رد'} |")
        L += ["", f"شمارنده پایانی: `{sc['counts']}`", ""]

    c = cmp_
    L += ["## عامل در برابر صف قواعد ثابت", "",
          f"- اقدام درست: عامل **{c['agent_correct']} از {c['n']}**، صف ثابت **{c['fixed_correct']} از {c['n']}**",
          f"- رتبه درست (فقط سناریوی اصلی): عامل {c['agent_rank_correct']} از {c['n_ranked']}، صف ثابت {c['fixed_rank_correct']} از {c['n_ranked']}",
          f"- هزینه عامل روی {c['cost']['open_cases']} پرونده باز نمونه: {c['cost']['agent_tool_calls']} فراخوانی ابزار، "
          f"{c['cost']['agent_ms']:.0f} میلی‌ثانیه، {c['cost']['llm_tokens']} توکن LLM. صف ثابت هیچ ابزاری نمی‌خواند.", "",
          "| حالت | پرونده | پاسخ مورد انتظار | عامل | صف ثابت |", "|---|---|---|---|---|"]
    for r in c["rows"]:
        L.append(f"| {r['variant']} | {esc(r['case'])} | {esc(r['expected'])} | {'✓' if r['agent_ok'] else '✗'} {esc(r['agent'])} | "
                 f"{'✓' if r['fixed_ok'] else '✗'} {esc(r['fixed'])} |")
    L += ["", "**پرونده‌های واقعی نمونه که عامل اقدام دقیق‌تری داد:**", "",
          "| پرونده | صف ثابت | عامل | چرا |", "|---|---|---|---|"]
    for e in c["examples"]:
        L.append(f"| {e['case_id']} | {esc(e['fixed'])} | {esc(e['agent'])} | {esc(e['why'])} |")
    L += ["", "محدودیت: نمونه کوچک است و پاسخ‌های درست را خود تیم پیش از اجرا تعریف کرده است. ادعای برتری در مقیاس واقعی "
          "نیاز به داوری مستقل کارشناسان روی پرونده‌های بیشتر دارد.", ""]

    L += [f"## آزمون‌های پذیرش شیت «آزمون‌ها»: {acc['passed']} از {acc['total']} قبول", "",
          "همین متن در `results/acceptance_filled.xlsx` در ستون «نتیجه و شاهد اجرای تیم» نوشته شده است.", "",
          "| # | آزمون | معیار پذیرش | نتیجه واقعی و شاهد | وضعیت | تابع |", "|---|---|---|---|---|---|"]
    for t in acc["tests"]:
        L.append(f"| {t['n']} | {esc(t['name'])} | {esc(t['criterion'])} | {esc(t['actual'])} | {'قبول' if t['pass'] else 'رد'} | "
                 f"`{t['function']}` |")
    (ROOT / "docs" / "04_demo_and_acceptance.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print(f"wrote docs/04_demo_and_acceptance.md  (acceptance {acc['passed']}/{acc['total']})")


if __name__ == "__main__":
    main()
