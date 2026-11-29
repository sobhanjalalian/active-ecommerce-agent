"""Sales & budget analysis (optional part of the brief).

The system reads sales, discount-budget use, media-budget use and open cases side by side,
states hypotheses WITH their evidence and missing data, and drafts a proposal.
Approving a budget or plan change belongs to the e-commerce manager only; nothing is changed here.
"""

from __future__ import annotations

import json

import numpy as np

from . import rules
from .cases import CaseError, CaseStore

MANAGER = "مدیر ایکامرس"
ATTRIBUTION_LIMIT = ("گزارش فروشِ منتسب به تبلیغ و روش انتساب در داده وجود ندارد؛ بنابراین اثر رسانه بر فروش "
                     "اندازه‌گیری نمی‌شود و هر رابطه‌ای بین هزینه رسانه و فروش فقط فرضیه است.")

SCHEMA = """CREATE TABLE IF NOT EXISTS budget_proposals (
  proposal_id TEXT PRIMARY KEY, account_id TEXT, month TEXT, hour REAL, text TEXT, amount_toman REAL,
  evidence TEXT, missing TEXT, status TEXT, decided_by TEXT, note TEXT)"""


def account_month_view(wb) -> list[dict]:
    r = rules.realization(wb)
    d = rules.discount_budget_usage(wb)[["account_id", "month", "discount_budget_toman", "usage"]]
    m = rules.media_budget_usage(wb)[["account_id", "month", "media_budget_toman", "reported_cost_toman", "usage"]]
    x = r.merge(d, on=["account_id", "month"]).merge(m.rename(columns={"usage": "media_usage"}), on=["account_id", "month"])
    cur = x[(x["days_elapsed"] > 0)]
    cur = cur[cur["month_order"] == cur["month_order"].max()]
    out = []
    for _, a in cur.iterrows():
        pace = a["days_elapsed"] / a["days_in_month"]
        f = lambda v: None if v is None or (isinstance(v, float) and np.isnan(v)) else float(v)
        out.append({"account_id": a["account_id"], "month": a["month"], "pace": float(pace),
                    "realization": f(a["realization_to_date"]), "month_target": f(a["month_target"]),
                    "sales_to_date": f(a["sales_to_date"]), "required_daily_rate": f(a["required_daily_rate"]),
                    "discount_usage": f(a["usage"]), "discount_budget": f(a["discount_budget_toman"]),
                    "discount_spent": f(a["brand_discount_support_toman"]),
                    "media_usage": f(a["media_usage"]), "media_budget": f(a["media_budget_toman"]),
                    "media_spent": f(a["reported_cost_toman"])})
    return out


def _pct(v, digits: int = 1) -> str:
    return "نامشخص" if v is None else f"{v * 100:.{digits}f}٪"


def analyse(wb, store: CaseStore) -> dict:
    view = account_month_view(wb)
    open_cases = store.cases(only_open=True)
    hyps = []
    for a in view:
        acc_cases = [c for c in open_cases if c["account_id"] == a["account_id"]]
        types = sorted({c["issue_type"] for c in acc_cases})
        ev = [f"تحقق تا مقطع {_pct(a['realization'])} با گذشت {_pct(a['pace'], 0)} ماه",
              f"مصرف بودجه تخفیف {_pct(a['discount_usage'])}",
              f"مصرف بودجه رسانه (گزارش اکانت) {_pct(a['media_usage'])}"]
        if types:
            ev.append("پرونده‌های باز: " + "، ".join(f"{t} ({sum(c['issue_type'] == t for c in acc_cases)})" for t in types))
        lines = []
        if (a["media_usage"] is not None and a["realization"] is not None
                and a["media_usage"] > a["pace"] + 0.1 and a["realization"] < 0.9):
            lines.append("هزینه رسانه جلوتر از زمان‌بندی ماه است ولی فروش عقب است")
        if a["discount_usage"] is not None and a["discount_usage"] < a["pace"] - 0.02:
            lines.append("بودجه تخفیف کندتر از زمان‌بندی مصرف شده؛ کمبود تخفیف به‌تنهایی عقب‌ماندگی را توضیح نمی‌دهد")
        if "خلاقه رسانه" in types or "مقصد رسانه" in types:
            lines.append("مغایرت اجرای رسانه باز است و می‌تواند اثر هزینه رسانه را کم کرده باشد")
        if "ناموجودی" in types:
            lines.append("ناموجودی باز در همین اکانت می‌تواند بخشی از عقب‌ماندگی باشد")
        hyps.append({**a, "hypotheses": lines, "evidence": ev,
                     "missing": [ATTRIBUTION_LIMIT, "قیمت و تخفیف رقبا در همان زمان و موقعیت",
                                 "فروش در سطح فروشگاه/موقعیت (فروش فقط در سطح اکانت و محصول است)"]})
    measured = [h for h in hyps if h["realization"] is not None]
    if not measured:       # no account has a computable realization: no basis for a proposal
        proposal = {"account_id": None, "month": None, "amount_toman": 0.0,
                    "text": "تحقق هیچ اکانتی تا این مقطع قابل محاسبه نیست (داده فروش ناقص)؛ پیشنهادی ساخته نمی‌شود.",
                    "evidence": [], "missing": ["فروش کامل تا مقطع"]}
        return {"accounts": hyps, "proposal": proposal, "attribution_limit": ATTRIBUTION_LIMIT, "approver": MANAGER}
    worst = min(measured, key=lambda h: h["realization"])
    remaining_media = (worst["media_budget"] or 0) - (worst["media_spent"] or 0)
    proposal = {
        "account_id": worst["account_id"], "month": worst["month"], "amount_toman": float(max(remaining_media, 0)),
        "text": (f"پیشنهاد پیش‌نویس: مانده بودجه رسانه {worst['account_id']} در {worst['month']} "
                 f"({max(remaining_media, 0):,.0f} تومان) تا بازبینی مغایرت‌های اجرای رسانه نگه داشته شود و پس از آن "
                 "درباره ادامه یا جابه‌جایی تصمیم گرفته شود. هیچ بودجه یا برنامه‌ای در این سامانه تغییر نمی‌کند."),
        "evidence": worst["evidence"], "missing": worst["missing"]}
    return {"accounts": hyps, "proposal": proposal, "attribution_limit": ATTRIBUTION_LIMIT, "approver": MANAGER}


def save_proposal(store: CaseStore, proposal: dict, hour: float) -> str:
    if not proposal.get("account_id"):
        raise CaseError("پیشنهاد قابل ثبتی وجود ندارد (تحقق هیچ اکانتی قابل محاسبه نیست)")
    store.db.execute(SCHEMA)
    existing = store.db.execute("SELECT proposal_id FROM budget_proposals WHERE account_id=? AND month=? AND text=?",
                                (proposal["account_id"], proposal["month"], proposal["text"])).fetchone()
    if existing:
        return existing[0]
    n = store.db.execute("SELECT COUNT(*) FROM budget_proposals").fetchone()[0] + 1
    pid = f"BUD-{n:03d}"
    store.db.execute("INSERT INTO budget_proposals VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                     (pid, proposal["account_id"], proposal["month"], float(hour), proposal["text"],
                      proposal["amount_toman"], json.dumps(proposal["evidence"], ensure_ascii=False),
                      json.dumps(proposal["missing"], ensure_ascii=False), "در انتظار تصویب مدیر", None, None))
    store.db.commit()
    return pid


def decide_proposal(store: CaseStore, proposal_id: str, actor: str, approve: bool, note: str = "") -> dict:
    store.db.execute(SCHEMA)
    if not str(actor).startswith(MANAGER):
        raise CaseError("تصویب بودجه و تغییر برنامه فقط با مدیر ایکامرس است")
    row = store.db.execute("SELECT status FROM budget_proposals WHERE proposal_id=?", (proposal_id,)).fetchone()
    if row is None:
        raise CaseError(f"پیشنهاد {proposal_id} وجود ندارد")
    if row[0] != "در انتظار تصویب مدیر":
        raise CaseError("برای این پیشنهاد قبلاً تصمیم گرفته شده است")
    status = "تصویب‌شده (شبیه‌سازی؛ اجرای بیرونی ندارد)" if approve else "ردشده"
    store.db.execute("UPDATE budget_proposals SET status=?, decided_by=?, note=? WHERE proposal_id=?",
                     (status, actor, note, proposal_id))
    store.db.commit()
    return {"proposal_id": proposal_id, "status": status}


def proposals(store: CaseStore) -> list[dict]:
    store.db.execute(SCHEMA)
    out = []
    for r in store.db.execute("SELECT * FROM budget_proposals ORDER BY proposal_id"):
        d = dict(r)
        d["evidence"], d["missing"] = json.loads(d["evidence"]), json.loads(d["missing"])
        out.append(d)
    return out
