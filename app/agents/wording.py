"""Persian wording shared by the V2 agents: every recommendation is read cold by a manager, so it says what is
wrong («مشکل»), on which data («شاهد») and why it matters («اولویت»), with plain numbers and Persian digits."""

from __future__ import annotations

_FA = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")
PLATFORM_FA = {"digikala": "دیجی‌کالا", "okala": "اکالا", "snappmarket": "اسنپ‌مارکت"}
SCENARIO_FA = {"conservative": "محتاطانه", "balanced": "متعادل", "aggressive": "تهاجمی", "optimistic": "خوش‌بینانه"}
RISK_FA = {"low": "کم", "medium": "متوسط", "high": "زیاد"}
STATUS_FA = {"INFEASIBLE": "شدنی نیست", "INSUFFICIENT_DATA": "داده کافی نیست", "OPTIMAL": "بهینه"}


def fa(x, nd: int = 0) -> str:
    return f"{x:,.{nd}f}".replace(",", "٬").replace(".", "٫").translate(_FA)


def pct(x) -> str:
    if x is None:
        return "نامشخص"
    v = round(x * 100, 1)
    return f"{fa(v, 0 if v == int(v) else 1)}٪"


def points(x) -> str:
    """A difference of two percentages, in percentage points."""
    v = round(x * 100, 1)
    return f"{fa(v, 0 if v == int(v) else 1)} واحد درصد"


def money(x) -> str:
    if x is None:
        return "نامشخص"
    a = abs(x)
    if a >= 1e9:
        return f"{fa(x / 1e9, 1)} میلیارد تومان"
    if a >= 1e6:
        return f"{fa(x / 1e6, 1)} میلیون تومان"
    if a >= 1e3:
        return f"{fa(round(x / 1e3))} هزار تومان"
    return f"{fa(x)} تومان"


def pf(platform) -> str:
    return PLATFORM_FA.get(platform, str(platform))


def day(d) -> str:
    """A date as YYYY-MM-DD in Persian digits (the panel shows the Persian calendar)."""
    return str(d)[:10].translate(_FA)
