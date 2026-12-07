"""A short Persian summary a manager can copy into the official decision note. It only repeats what the answer already shows."""

from __future__ import annotations

from .normalize import clean_text

STATUS_FA = {"DATA_OK": "داده‌ی کافی", "PARTIAL": "داده‌ی ناقص", "INSUFFICIENT_DATA": "داده‌ی کافی نیست",
             "SIMULATED": "شبیه‌سازی", "OUT_OF_SCOPE": "خارج از توان دستیار"}
NONE_FOUND = "شاهد نقضی پیدا نشد"


def _first(items) -> str | None:
    for x in items or []:
        s = x.get("summary") if isinstance(x, dict) else x
        if s:
            return clean_text(s, 240)
    return None


def build(question: str, out: dict, page: str | None = None) -> str:
    """"" when there is nothing worth copying (a refusal, an out-of-scope or an unknown question)."""
    if out.get("status") == "OUT_OF_SCOPE" or not out.get("evidence") or not out.get("tools_used"):
        return ""
    summary = next((ln.strip() for ln in str(out.get("answer", "")).split("\n") if ln.strip()), "")
    lines = [f"صفحه: {page}" if page else None,
             f"پرسش: {clean_text(question, 160)}",
             f"جمع‌بندی: {clean_text(summary, 260)}",
             f"وضعیت داده: {STATUS_FA.get(out.get('status'), out.get('status'))}",
             f"شاهد نقض یا احتیاط: {_first(out.get('counter_evidence')) or NONE_FOUND}"]
    miss = _first(out.get("missing_data"))
    if miss:
        lines.append(f"داده‌ی کم‌شده: {miss}")
    tools = [t["name"] for t in out.get("tools_used", [])]
    if tools:
        lines.append("ابزارها: " + "، ".join(tools))
    lines.append("تأیید نهایی: توسط مدیر در صفحه‌ی رسمی پنل ثبت می‌شود.")
    return "\n".join(x for x in lines if x)
