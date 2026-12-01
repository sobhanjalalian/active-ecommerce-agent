"""Model-driven review of one case, guarded by the rules.

The model works like an analyst with the same read-only tools as the rule agent: it decides which tool to
call next, reads the results, and ends by calling `submit_draft` with a decision and a Persian message.
It cannot write anything else and cannot change prices, budgets or orders.

Who decides what
  model   which evidence to read, in what order; how the problem is explained to the manager
  rules   the decision itself, the numbers (every figure must come from a tool), the money estimate
          (the `estimate_impact` tool is the rule calculator), freshness and caps

The guard keeps the model's draft only if
  1. it submitted a draft within LLM_MAX_STEPS tool steps,
  2. its decision equals the rule decision for the same case at the same time,
  3. every reference it cites appeared in a tool result,
  4. every number in its text appears in a tool result or in the rule draft,
  5. it kept the safety phrases the rule draft uses for that situation (for example «عدم اجرا اعلام نشود»).
Otherwise the rule draft is used and the reason is recorded with the draft, so the panel can show
how often and why the model was overruled.
"""

from __future__ import annotations

import json
import re
import time

from . import agent, matching
from .agent import ACTION, CHECK, DECISIONS, HUMAN, Tools, ToolUnavailable, acc, ago, pct, when
from .llm import Client, LLMError

KEY_PHRASES = ["همان فروشگاه", "بررسی منبع", "دریافت تازه", "عدم اجرا اعلام نشود", "سامانه خودش هیچ قیمتی را تغییر نمی‌دهد"]

SYSTEM = f"""تو عامل تحلیل اکانت‌های فروش آنلاین برند «اکتیو» در دیجی‌کالا، اکالا و اسنپ‌مارکت هستی.
برای یک «پرونده»ی باز، با ابزارهای فقط‌خواندنی شاهد جمع می‌کنی و در پایان دقیقاً یک بار ابزار submit_draft را صدا می‌زنی.
خروجی تو فقط یک پیش‌نویس است که مدیر تأیید یا رد می‌کند. سامانه هیچ قیمت، بودجه یا سفارشی را تغییر نمی‌دهد؛ هرگز ننویس که تغییری انجام شده یا خواهد شد.

سه تصمیم ممکن:
- «{ACTION}»: شاهد تازه و کافی است. مثلاً تخفیف بیش از سقف مصوب، یا ناموجودی تازه. اگر پرونده در وضعیت «در انتظار بازبینی» است و مشاهده‌ی تازه رفع مشکل را نشان می‌دهد، اقدام پیشنهادی این است که انسان شاهد رفع را ببیند و پرونده را ببندد.
- «{CHECK}»: شاهد قدیمی است (سن مشاهده بیشتر از max_age_h)، دریافت صفحه خطا داده، قیمت مرجع نیست، تخفیف در حد مجاز است (اقدامی لازم نیست، فقط پایش ادامه یابد)، یا شاهد مستقل رسانه ناکافی است.
  - خطای دریافت نه یعنی ناموجودی و نه یعنی رفع مشکل؛ بنویس «بررسی منبع» و پرونده باز بماند.
  - شاهد قدیمی: بنویس «دریافت تازه».
  - نبودِ شاهد مستقل رسانه به معنی اجرا نشدن تبلیغ نیست؛ بنویس «عدم اجرا اعلام نشود».
- «{HUMAN}»: داده‌ای نیست، سقف تخفیف مصوبی پیدا نشد، تطبیق صفحه با کالا قطعی نیست، یا مقایسه‌ی طرح/لینک مقصد تبلیغ قضاوت انسانی می‌خواهد.

ترتیب کار پیشنهادی (خودت تصمیم بگیر چه چیزی لازم است):
- پرونده‌ی تخفیف یا ناموجودی: read_latest_observation روی scope_id. اگر تازه و معتبر بود:
  - تخفیف: read_valid_policy با همان account_id، product_id، offer_id، location و day مشاهده.
  - ناموجودی: read_account_stock. اگر اکانت در کل موجودی مثبت دارد ولی این فروشگاه ناموجود است، مشکل «همان فروشگاه» است (موجودی به این فروشگاه نرسیده یا عرضه به کد کالای درست وصل نیست).
  - برای اولویت: read_category_performance و estimate_impact.
- پرونده‌ی عنوان: check_offer_match.
- پرونده‌های رسانه: read_media_report.

قواعد نوشتن (پیام را مدیر شلوغی می‌خواند و باید سریع بفهمد مشکل کجاست):
- فارسی ساده و دقیق، با ارقام فارسی.
- action: یک یا دو جمله. اول بگو دقیقاً چه چیزی، کجا (نام کالا، پلتفرم، فروشگاه) مشکل دارد؛ بعد بگو چه کسی (owner پرونده) چه کاری بکند.
- reason: با برچسب‌های «مشکل:»، «شاهد:» و در صورت وجود «اولویت:». در «شاهد» زمان مشاهده را همان‌طور که ابزار در فیلدهای *_fa داده بنویس و شناسه‌ی شاهد را بیاور (مثل OBS-069).
- هیچ عددی را خودت حساب یا حدس نزن. هر عدد (درصد، قیمت، موجودی، روز و ساعت، مبلغ) باید عیناً از خروجی یک ابزار بیاید. برای برآورد زیان فقط از estimate_impact استفاده کن.
- اگر شاهد کافی نیست، تصمیم محتاطانه‌تر را انتخاب کن.
- evidence_refs: فقط شناسه‌هایی که در خروجی ابزارها دیدی."""

_P = {"type": "object"}
TOOLS = [
    {"name": "read_latest_observation", "description": "آخرین مشاهده‌ی صفحه‌ی یک عرضه: موجودی، قیمت، تخفیف، سن داده، وضعیت تازگی.",
     "parameters": {**_P, "properties": {"offer_id": {"type": "string"}}, "required": ["offer_id"]}},
    {"name": "read_valid_policy", "description": "سقف تخفیف مصوب معتبر برای یک عرضه در یک روز.",
     "parameters": {**_P, "properties": {"account_id": {"type": "string"}, "product_id": {"type": "string"},
                                         "offer_id": {"type": "string"}, "location": {"type": "string"},
                                         "day": {"type": "integer"}},
                    "required": ["account_id", "product_id", "offer_id", "location", "day"]}},
    {"name": "read_category_performance", "description": "فروش دسته نسبت به هدف ماه و مصرف بودجه‌ی تخفیف در یک اکانت.",
     "parameters": {**_P, "properties": {"account_id": {"type": "string"}}, "required": ["account_id"]}},
    {"name": "read_account_stock", "description": "موجودی کل یک کالا در یک اکانت (جمع همه‌ی فروشگاه‌ها، نه یک فروشگاه).",
     "parameters": {**_P, "properties": {"account_id": {"type": "string"}, "product_id": {"type": "string"}},
                    "required": ["account_id", "product_id"]}},
    {"name": "estimate_impact", "description": "ماشین‌حساب قاعده‌ای: برآورد تومان در روز (فروش در خطر یا هزینه‌ی تخفیف اضافه) برای این پرونده، با فرض‌هایش. اگر برآورد ممکن نباشد null برمی‌گرداند.",
     "parameters": {**_P, "properties": {}, "required": []}},
    {"name": "read_product", "description": "نام رسمی و قیمت مرجع یک کالا.",
     "parameters": {**_P, "properties": {"product_id": {"type": "string"}}, "required": ["product_id"]}},
    {"name": "check_offer_match", "description": "تطبیق خودکار صفحه‌ی یک عرضه با کالای مرجع (نام، وزن، بسته، بارکد).",
     "parameters": {**_P, "properties": {"offer_id": {"type": "string"}}, "required": ["offer_id"]}},
    {"name": "read_media_report", "description": "آخرین گزارش اجرای یک تعهد رسانه‌ای و نتیجه‌ی بررسی‌های مستقل.",
     "parameters": {**_P, "properties": {"commitment_id": {"type": "string"}}, "required": ["commitment_id"]}},
    {"name": "read_evidence", "description": "آخرین نسخه‌ی یک سند شاهد (fixture://...).",
     "parameters": {**_P, "properties": {"uri": {"type": "string"}}, "required": ["uri"]}},
    {"name": "submit_draft", "description": "ثبت پیش‌نویس نهایی برای این پرونده. فقط یک بار، در پایان.",
     "parameters": {**_P, "properties": {
         "decision": {"type": "string", "enum": DECISIONS},
         "action": {"type": "string", "description": "مشکل در یک خط + چه کسی چه کند"},
         "reason": {"type": "string", "description": "مشکل: … شاهد: … اولویت: …"},
         "evidence_refs": {"type": "array", "items": {"type": "string"}},
         "missing": {"type": "array", "items": {"type": "string"}, "description": "چه داده‌ای کم است (اگر هست)"}},
         "required": ["decision", "action", "reason", "evidence_refs"]}},
]

_FRAC = {"observed_discount", "max_discount", "realization", "discount_budget_usage", "delivery_ratio", "brand_share"}


def readable(x):
    """Add Persian-formatted twins next to raw values, so the model copies a number instead of computing it."""
    if isinstance(x, list):
        return [readable(v) for v in x]
    if not isinstance(x, dict):
        return x
    out = {}
    for k, v in x.items():
        out[k] = readable(v)
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            if k.endswith("_hour"):
                out[k + "_fa"] = when(v)
            elif k == "age_h":
                out["age_fa"] = ago(v)
            elif k in _FRAC:
                out[k + "_fa"] = pct(v)
            elif k == "toman_per_day":
                out["toman_per_day_fa"] = agent.money(v)
            elif abs(v) >= 1000:
                out[k + "_fa"] = agent.fa(v)
    return out


class CaseSession:
    """Dispatches the model's tool calls to the read-only Tools of one case."""

    def __init__(self, case: dict, tools: Tools, rule_draft: dict):
        self.case, self.tools, self.rule = case, tools, rule_draft
        self.results: list = []          # everything the model saw (for the number and reference checks)
        self.submitted: dict | None = None

    def call(self, name: str, args: dict):
        t = self.tools
        try:
            if name == "submit_draft":
                self.submitted = args
                return {"ok": True}
            if name == "estimate_impact":
                res = self.rule.get("impact")
                t.trace.append({"tool": "estimate_impact", "args": {}, "result": res, "ms": 0, "as_of": t.as_of})
            elif name == "read_product":
                pid = args["product_id"]
                res = {"product_id": pid, "name": t.product_name(pid), "reference_price": t.product_price(pid)}
            elif name == "check_offer_match":
                offers = t.wb["offers"].set_index("شناسه عرضه تمرینی")
                oid = args["offer_id"]
                if oid not in offers.index:
                    return {"error": f"عرضه‌ی {oid} پیدا نشد"}
                pid = self.case.get("product_id")
                prod = t.wb["products"].set_index("شناسه داخلی محصول").loc[pid]
                m = matching.match_offer(offers.at[oid, "نام خام پلتفرم"], prod["فرم"], prod["وزن (گرم)"],
                                         prod["تعداد بسته تمرینی"], offers.at[oid, "بارکد صفحه"])
                res = {"offer_id": oid, "page_title": offers.at[oid, "نام خام پلتفرم"], "product_id": pid,
                       "product_name": t.product_name(pid), "status": m["status"], "issues": m["issues"],
                       "missing": m["missing"], "uri": offers.at[oid, "آدرس شبیه‌سازی عرضه"]}
                t.trace.append({"tool": "check_offer_match", "args": args, "result": res, "ms": 0, "as_of": t.as_of})
            elif name in {"read_latest_observation", "read_valid_policy", "read_category_performance",
                          "read_account_stock", "read_media_report", "read_evidence"}:
                res = getattr(t, name)(**args)
            else:
                return {"error": f"ابزار {name} وجود ندارد"}
        except ToolUnavailable as e:
            return {"error": f"ابزار {e} در دسترس نیست"}
        except (TypeError, KeyError, IndexError, ValueError) as e:
            return {"error": f"ورودی نامعتبر برای {name}: {e}"}
        res = readable(_plain(res))
        self.results.append(res)
        return res if res is not None else {"result": None, "note": "داده‌ای پیدا نشد"}


def _plain(x):
    return json.loads(json.dumps(x, ensure_ascii=False, default=str))


# ------------------------------------------------------------------ guard

_DIG = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
_NUM = re.compile(r"\d+(?:\.\d+)?")


def numbers(text: str) -> list[float]:
    t = str(text).translate(_DIG).replace("٫", ".").replace("٬", "").replace(",", "")
    return [float(n) for n in _NUM.findall(t)]


def allowed_numbers(*sources) -> set[float]:
    out: set[float] = set()
    for src in sources:
        for n in numbers(json.dumps(src, ensure_ascii=False, default=str)):
            out |= {round(n, 1), float(round(n))}
            if n <= 1.5:
                out.add(round(n * 100, 1))
    return out


def guard(session: CaseSession, rule: dict) -> list[str]:
    """Problems with the model's draft; empty list = keep it."""
    s = session.submitted
    if not s:
        return ["مدل در سقف گام‌ها پیش‌نویس ثبت نکرد"]
    probs = []
    if s.get("decision") not in DECISIONS:
        return [f"تصمیم نامعتبر: {s.get('decision')}"]
    if s["decision"] != rule["decision"]:
        probs.append(f"مدل «{s['decision']}» پیشنهاد داد ولی قاعده‌ها «{rule['decision']}» می‌گویند")
    action, reason = str(s.get("action") or "").strip(), str(s.get("reason") or "").strip()
    if not action or not reason:
        probs.append("متن اقدام یا دلیل خالی است")
    if len(action) > 700 or len(reason) > 1500:
        probs.append("متن بیش از حد طولانی است")
    seen = json.dumps(session.results, ensure_ascii=False)
    bad_refs = [r for r in s.get("evidence_refs") or [] if str(r) not in seen]
    if bad_refs:
        probs.append("شناسه‌ی شاهدی که در خروجی ابزارها نبود: " + "، ".join(map(str, bad_refs)))
    ok = allowed_numbers(session.results, rule.get("action"), rule.get("reason"), rule.get("impact"),
                         {k: v for k, v in session.case.items() if k != "last_draft"})
    stray = sorted({n for n in numbers(action + " " + reason)
                    if n > 10 and round(n, 1) not in ok and float(round(n)) not in ok})
    if stray:
        probs.append("عددی که از هیچ ابزاری نیامده: " + "، ".join(agent.fa(n, 0 if n == int(n) else 1) for n in stray[:5]))
    rule_txt = f"{rule.get('action', '')} {rule.get('reason', '')}"
    lost = [p for p in KEY_PHRASES if p in rule_txt and p not in action + " " + reason]
    if lost:
        probs.append("عبارت ایمنی جاافتاده: " + "، ".join(f"«{p}»" for p in lost))
    return probs


# ------------------------------------------------------------------ one case

def case_brief(c: dict) -> str:
    keep = ["case_id", "issue_type", "status", "account_id", "product_id", "scope_id", "location", "owner"]
    x = {k: c.get(k) for k in keep}
    x["account_name"] = acc(c.get("account_id"))
    x["opened_fa"] = when(c["opened_hour"]) if c.get("opened_hour") is not None else None
    return ("پرونده‌ی زیر را بررسی کن و در پایان submit_draft را صدا بزن.\n"
            + json.dumps(x, ensure_ascii=False, indent=1))


def review(case: dict, wb, as_of: float, store, rule_draft: dict, client: Client,
           broken: set[str] | None = None) -> tuple[dict, Tools, dict]:
    """Run the model on one case. Returns (draft, tools, info). The draft is the model's when it passes the
    guard, otherwise the rule draft; `info` records the model run in either case."""
    tools = Tools(wb, as_of, store, broken)
    sess = CaseSession(case, tools, rule_draft)
    msgs: list[dict] = [{"role": "user", "content": case_brief(case)}]
    info = {"provider": client.s.provider, "model": client.s.model, "steps": 0, "ms": 0.0, "tokens": 0,
            "cached": True, "used": False, "guard": [], "model_decision": None, "error": None}
    t0, tok0 = time.perf_counter(), client.tokens
    try:
        for _ in range(client.s.max_steps):
            r = client.chat(SYSTEM, msgs, TOOLS)
            info["steps"] += 1
            info["cached"] = info["cached"] and r.cached
            msgs.append({"role": "assistant", "content": r.text, "tool_calls": r.tool_calls})
            if not r.tool_calls:
                msgs.append({"role": "user", "content": "برای پایان کار باید ابزار submit_draft را صدا بزنی."})
                continue
            for c in r.tool_calls:
                res = sess.call(c["name"], c["args"] if isinstance(c["args"], dict) else {})
                msgs.append({"role": "tool", "tool_call_id": c["id"], "name": c["name"],
                             "content": json.dumps(res, ensure_ascii=False, default=str)})
            if sess.submitted:
                break
    except LLMError as e:
        info["error"] = str(e)
    info["ms"] = round((time.perf_counter() - t0) * 1000, 1)
    info["tokens"] = client.tokens - tok0
    info["model"] = client.used_model if client.calls else info["model"]     # the model that really answered
    if info["error"]:
        info["guard"] = [f"مدل در دسترس نبود: {info['error']}"]
        return rule_draft, None, info
    s = sess.submitted or {}
    info["model_decision"] = s.get("decision")
    info["model_text"] = {"action": s.get("action"), "reason": s.get("reason")} if s else None
    info["guard"] = guard(sess, rule_draft)
    if info["guard"]:
        return rule_draft, None, info
    d = dict(rule_draft)
    d["action"], d["reason"] = s["action"].strip(), s["reason"].strip()
    if isinstance(s.get("missing"), list) and s["missing"]:
        d["missing"] = [str(m) for m in s["missing"]]
    info["used"] = True
    tools.trace.append({"tool": "submit_draft", "args": {"decision": s["decision"],
                                                         "evidence_refs": s.get("evidence_refs")},
                        "result": "پیش‌نویس از اعتبارسنج قاعده‌ها گذشت", "ms": 0, "as_of": tools.as_of})
    return d, tools, info


# ------------------------------------------------------------------ chat: ask the agent

ASK_SYSTEM = f"""تو دستیار مدیر اکانت‌های فروش آنلاین برند «اکتیو» هستی. به سؤال مدیر درباره‌ی پرونده‌ها و پیش‌نویس‌های عامل جواب بده.
- فقط با ابزارها داده بخوان؛ هیچ عددی را حدس نزن یا خودت حساب نکن.
- کوتاه و فارسی جواب بده: اول جواب مستقیم، بعد شاهد (شناسه‌ها مثل OBS-069 یا CASE-…).
- اگر داده‌ای نیست، صریح بگو نیست.
- تو هیچ چیزی را تغییر نمی‌دهی و نمی‌توانی تأیید کنی؛ تأیید فقط کار مدیر در صف تأیید است.
- تصمیم‌ها یکی از این سه است: «{ACTION}»، «{CHECK}»، «{HUMAN}»."""

ASK_TOOLS = [t for t in TOOLS if t["name"] not in ("submit_draft", "estimate_impact", "check_offer_match")] + [
    {"name": "list_open_cases", "description": "فهرست پرونده‌های باز با آخرین پیش‌نویس عامل (تصمیم، اولویت، زیان تخمینی).",
     "parameters": {**_P, "properties": {}, "required": []}},
    {"name": "get_case", "description": "جزئیات یک پرونده: رویدادها، آخرین پیش‌نویس، دلیل و شواهد.",
     "parameters": {**_P, "properties": {"case_id": {"type": "string"}}, "required": ["case_id"]}},
]


def _open_cases(store) -> list[dict]:
    out = []
    for c in store.cases(only_open=True):
        d = c.get("last_draft") or {}
        out.append({"case_id": c["case_id"], "issue_type": c["issue_type"], "account": acc(c["account_id"]),
                    "product_id": c.get("product_id"), "scope_id": c["scope_id"], "status": c["status"],
                    "decision": d.get("decision"), "action": d.get("action"),
                    "impact_toman_per_day": (d.get("impact") or {}).get("toman_per_day"),
                    "approval": d.get("approval_status")})
    out.sort(key=lambda x: -(x["impact_toman_per_day"] or 0))
    return out


def ask(question: str, store, wb, as_of: float, client: Client | None = None, history: list | None = None) -> dict:
    """Answer a manager's question with tools. Numbers not found in any tool result are listed as a warning."""
    client = client or Client()
    tools = Tools(wb, as_of, store)
    seen: list = []
    msgs = list(history or []) + [{"role": "user", "content": question}]
    t0 = time.perf_counter()
    answer = ""
    for _ in range(client.s.max_steps):
        r = client.chat(ASK_SYSTEM, msgs, ASK_TOOLS, max_tokens=1200)
        msgs.append({"role": "assistant", "content": r.text, "tool_calls": r.tool_calls})
        if not r.tool_calls:
            answer = r.text.strip()
            break
        for c in r.tool_calls:
            a = c["args"] if isinstance(c["args"], dict) else {}
            try:
                if c["name"] == "list_open_cases":
                    res = _open_cases(store)
                elif c["name"] == "get_case":
                    res = store.case(a["case_id"])
                    if len(json.dumps(res, ensure_ascii=False, default=str)) > 12000:
                        res.pop("events", None)
                elif c["name"] == "read_product":
                    res = {"product_id": a["product_id"], "name": tools.product_name(a["product_id"]),
                           "reference_price": tools.product_price(a["product_id"])}
                elif c["name"] in {t["name"] for t in ASK_TOOLS}:
                    res = getattr(tools, c["name"])(**a)
                else:
                    res = {"error": f"ابزار {c['name']} وجود ندارد"}
            except Exception as e:     # a bad id or argument goes back to the model, not to the user
                res = {"error": f"{type(e).__name__}: {e}"}
            res = readable(_plain(res))
            seen.append(res)
            msgs.append({"role": "tool", "tool_call_id": c["id"], "name": c["name"],
                         "content": json.dumps(res, ensure_ascii=False, default=str)[:15000]})
    else:
        answer = "به سقف گام‌ها رسیدم و جواب کاملی ندارم؛ سؤال را دقیق‌تر بپرسید."
    ok = allowed_numbers(seen, question)
    stray = sorted({n for n in numbers(answer) if n > 10 and round(n, 1) not in ok and float(round(n)) not in ok})
    return {"answer": answer,
            "warnings": (["این عددها در خروجی هیچ ابزاری نبود؛ به آن‌ها اعتماد نکنید: "
                          + "، ".join(agent.fa(n, 0 if n == int(n) else 1) for n in stray[:6])] if stray else []),
            "tools": [{"tool": m["name"]} for m in msgs if m.get("role") == "tool"],
            "model": client.s.model, "tokens": client.tokens, "ms": round((time.perf_counter() - t0) * 1000, 1),
            "history": [m for m in msgs if m["role"] in ("user", "assistant") and (m.get("content") or "").strip()
                        and not m.get("tool_calls")][-8:]}
