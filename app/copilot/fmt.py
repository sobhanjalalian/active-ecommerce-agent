"""Number and name formatting for answers. Latin digits only (the panel shows Latin digits)."""

PLATFORM_FA = {"digikala": "دیجی‌کالا", "snappmarket": "اسنپ‌مارکت", "okala": "اکالا"}
STATUS_FA = {"ok": "موفق", "partial": "ناقص", "failed": "ناموفق", "unavailable": "در دسترس نبود", "running": "در حال اجرا"}
SEVERITY_FA = {"high": "زیاد", "medium": "متوسط", "low": "کم"}
RUN_STATUS_FA = {"OPTIMAL": "بهینه", "INSUFFICIENT_DATA": "داده‌ی کافی نبود", "INFEASIBLE": "شدنی نبود", "EMPTY": "هیچ جایگاهی انتخاب نشد"}
ORIGIN_FA = {"SIMULATED": "داده‌ی نمونه", "IMPORTED": "داده‌ی واردشده", "SCRAPED": "داده‌ی خوانده‌شده از سایت"}


def plat(p) -> str:
    return PLATFORM_FA.get(p, str(p))


def money(x) -> str:
    return f"{x:,.0f}"


def pct(ratio, d: int = 1) -> str:
    return f"{ratio * 100:.{d}f}%"


def num(x, d: int = 0) -> str:
    return f"{x:,.{d}f}"
