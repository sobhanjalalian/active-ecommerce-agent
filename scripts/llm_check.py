"""Live check of the language model with your key (reads .env). Changes nothing in the panel's database.

    python scripts/llm_check.py                 # ping + model review of the costliest cases + one question
    python scripts/llm_check.py --cases 8       # more cases
    python scripts/llm_check.py --fresh         # ignore saved answers, call the API again
    python scripts/llm_check.py --local         # use the local Ollama model (LLM_LOCAL_MODEL, default gemma4:e4b)
    python scripts/llm_check.py --local --model qwen3.5:4b

Writes results/llm_check.md (readable report) and results/llm_check.json.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from core import agent, cases, ingest, llm, llm_agent, monitor  # noqa: E402

try:                                           # Windows console: print Persian text
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", type=int, default=None, help="how many cases the model reviews (default LLM_MAX_CASES)")
    ap.add_argument("--fresh", action="store_true", help="call the API even if a saved answer exists")
    ap.add_argument("--local", action="store_true", help="test the local Ollama model instead of the cloud one")
    ap.add_argument("--model", default=None, help="model name (with --local: the Ollama model)")
    ap.add_argument("--question", default="امروز مهم‌ترین مشکل چیست و چه کسی باید چه کار کند؟")
    a = ap.parse_args()
    if a.local:                                  # a few cases only: a CPU is slow
        os.environ.update(LLM_PROVIDER="ollama", LLM_MODEL=a.model or os.environ.get("LLM_LOCAL_MODEL") or "gemma4:e4b",
                          LLM_FALLBACK_MODELS="", LLM_LOCAL_MODEL="", LLM_BASE_URL=os.environ.get("LLM_LOCAL_URL", "http://localhost:11434"),
                          LLM_TIMEOUT="600", LLM_MAX_CASES=str(a.cases or 2))
    elif a.model:
        os.environ["LLM_MODEL"] = a.model
    if a.fresh:
        os.environ["LLM_MODE"] = "fresh"
    if a.cases:
        os.environ["LLM_MAX_CASES"] = str(a.cases)
    s = llm.settings()
    print("settings:", json.dumps(s.public(), ensure_ascii=False))
    if not s.enabled:
        print("\nمدل خاموش است. در .env بگذارید:\n  LLM_PROVIDER=anthropic\n  LLM_API_KEY=...\n  LLM_MODEL=claude-sonnet-5-5")
        return 1

    report = {"settings": s.public(), "started": time.strftime("%Y-%m-%d %H:%M:%S")}
    # 1. ping
    c = llm.Client(s)
    try:
        r = c.chat("فقط یک کلمه جواب بده.", [{"role": "user", "content": "بنویس: سلام"}], max_tokens=20)
        report["ping"] = {"ok": True, "text": r.text, "ms": r.ms, "tokens": r.input_tokens + r.output_tokens, "cached": r.cached}
        print(f"\n1) ping: OK ({r.ms:.0f} ms) -> {r.text!r}")
    except llm.LLMError as e:
        report["ping"] = {"ok": False, "error": str(e)}
        print(f"\n1) ping FAILED: {e}")
        if s.provider == "ollama":
            print("   Ollama اجرا نیست یا مدل دانلود نشده. بررسی: ollama list  و  ollama pull " + s.model)
        _write(report)
        return 2

    # 2. the agent on a private copy of the case store
    wb = ingest.load(ROOT / "data" / "active_sample.xlsx")
    st = cases.CaseStore()
    st.replay_history(wb)
    st.apply_findings(monitor.findings(wb), wb.config.cutoff_hours)
    client = llm.Client(s)
    t0 = time.perf_counter()
    run = agent.run_agent(st, wb, wb.config.cutoff_hours, client=client)
    report["agent"] = {"meta": run["llm"], "seconds": round(time.perf_counter() - t0, 1), "cases": []}
    print(f"\n2) agent: {json.dumps(run['llm'], ensure_ascii=False)}")
    for x in sorted(run["results"], key=lambda r: -r["priority"]):
        info = x.get("llm")
        if not info:
            continue
        model_tools = [t["tool"] for t in x["trace"]] if info["used"] else None
        row = {"case_id": x["case_id"], "issue": x["issue_type"], "rule_decision": x["decision"],
               "model_decision": info.get("model_decision"), "used": info["used"], "guard": info["guard"],
               "steps": info["steps"], "tokens": info["tokens"], "ms": info["ms"], "cached": info["cached"],
               "error": info.get("error"), "model_text": info.get("model_text"), "final_action": x["action"],
               "final_reason": x["reason"], "tools": model_tools}
        report["agent"]["cases"].append(row)
        mark = "KEPT" if info["used"] else ("ERROR" if info.get("error") else "OVERRULED")
        print(f"\n  {x['case_id']} [{x['issue_type']}] rules={x['decision']} model={info.get('model_decision')} -> {mark}"
              f"  ({info['steps']} steps, {info['tokens']} tokens, {info['ms'] / 1000:.1f}s)")
        for g in info["guard"]:
            print("    guard:", g)
        if info.get("model_text"):
            print("    model action:", info["model_text"].get("action"))

    # 3. ask
    try:
        ans = llm_agent.ask(a.question, st, wb, wb.config.cutoff_hours, llm.Client(s))
        report["ask"] = {"question": a.question, **{k: ans[k] for k in ("answer", "warnings", "tools", "tokens", "ms")}}
        print(f"\n3) ask: {a.question}\n{ans['answer']}\n  warnings: {ans['warnings']}\n  tools: {[t['tool'] for t in ans['tools']]}")
    except llm.LLMError as e:
        report["ask"] = {"error": str(e)}
        print("\n3) ask FAILED:", e)
    _write(report)
    print("\nreport: results/llm_check.md")
    return 0


def _write(rep: dict) -> None:
    out = ROOT / "results"
    out.mkdir(exist_ok=True)
    (out / "llm_check.json").write_text(json.dumps(rep, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    s = rep["settings"]
    L = [f"# بررسی زنده‌ی مدل زبانی — {rep['started']}", "",
         f"- سرویس: `{s['provider']}` · مدل: `{s['model']}` · حالت: `{s['mode']}`"]
    p = rep.get("ping", {})
    L.append(f"- اتصال: {'موفق، ' + str(round(p['ms'])) + ' میلی‌ثانیه' if p.get('ok') else 'ناموفق — ' + str(p.get('error'))}")
    ag = rep.get("agent")
    if ag:
        m = ag["meta"]
        L += [f"- عامل: {m['reviewed']} پرونده به مدل رفت؛ {m['used']} پیش‌نویس مدل پذیرفته شد، {m['overruled']} را اعتبارسنج رد کرد، "
              f"{m['errors']} خطا؛ {m['tokens']} توکن، {m['requests']} درخواست، {ag['seconds']} ثانیه", "",
              "| پرونده | نوع | تصمیم قاعده | تصمیم مدل | نتیجه | گام | توکن | ثانیه |", "|---|---|---|---|---|---|---|---|"]
        for c in ag["cases"]:
            res = "پذیرفته" if c["used"] else ("خطا" if c["error"] else "رد شد")
            L.append(f"| {c['case_id']} | {c['issue']} | {c['rule_decision']} | {c['model_decision'] or '—'} | {res} | "
                     f"{c['steps']} | {c['tokens']} | {c['ms'] / 1000:.1f} |")
        for c in ag["cases"]:
            L += ["", f"## {c['case_id']} — {'پیش‌نویس مدل پذیرفته شد' if c['used'] else 'پیش‌نویس قاعده‌ای ماند'}"]
            if c["tools"]:
                L.append("ابزارهایی که مدل صدا زد: " + "، ".join(f"`{t}`" for t in c["tools"]))
            for g in c["guard"]:
                L.append(f"- اعتبارسنج: {g}")
            if c.get("model_text"):
                L += ["", "**متن مدل — اقدام:** " + str(c["model_text"].get("action")), "",
                      "**متن مدل — دلیل:** " + str(c["model_text"].get("reason"))]
    ask = rep.get("ask")
    if ask:
        L += ["", "## از عامل بپرس", f"**سؤال:** {ask.get('question', '')}", "", str(ask.get("answer") or ask.get("error"))]
        for w in ask.get("warnings") or []:
            L.append(f"- ⚠ {w}")
    (out / "llm_check.md").write_text("\n".join(L) + "\n", encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
