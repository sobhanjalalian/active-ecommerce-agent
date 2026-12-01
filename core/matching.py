"""Offer page -> reference SKU matching (candidate only; uncertain mappings go to a human).

Word order and digit style (Persian vs Latin) must NOT raise a false alarm.
Differences in model, unit, weight and pack count MUST be flagged.
"""

from __future__ import annotations

import re

import pandas as pd

FA_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
MODELS = ["شفاف", "صدفی", "کرمی"]
PACK_WORDS = {"دوعددی": 2, "دو عددی": 2, "سه‌عددی": 3, "سه عددی": 3, "چهارعددی": 4}
UNITS = {"گرم": "g", "گرمی": "g", "کیلوگرم": "kg", "کیلو": "kg", "میلی‌لیتر": "ml", "میلی لیتر": "ml", "لیتر": "l"}

MATCH = "مطابق است؛ بدون بارکد، تأیید نهایی با کارشناس"
AMBIGUOUS = "اطلاعات ناقص است؛ برای بررسی کارشناس ثبت شد"
MISMATCH = "مغایرت وجود دارد؛ برای پیگیری کارشناس ثبت شد"


def normalize(text: str) -> str:
    t = str(text or "").translate(FA_DIGITS).replace("‌", " ")
    return re.sub(r"\s+", " ", t).strip()


def parse_title(title: str) -> dict:
    """Extract model, amount, unit and pack count from a raw platform title."""
    t = normalize(title)
    tz = str(title or "").translate(FA_DIGITS)
    model = next((m for m in MODELS if m in t), None)
    pack = next((n for w, n in PACK_WORDS.items() if w.replace("‌", " ") in t), 1)
    amount, unit = None, None
    m = re.search(r"(\d+(?:\.\d+)?)\s*(کیلوگرم|کیلو|میلی\s?لیتر|لیتر|گرمی|گرم)", t)
    if m:
        amount = float(m.group(1))
        u = m.group(2)
        unit = "ml" if "میلی" in u else UNITS.get(u, u)
        if unit == "kg":
            amount, unit = amount * 1000, "g"
    return {"model": model, "amount": amount, "unit": unit, "pack": pack, "raw": tz}


def match_offer(title: str, ref_model: str, ref_grams: float, ref_pack: int, barcode: object) -> dict:
    p = parse_title(title)
    issues = []
    if p["unit"] is not None and p["unit"] != "g":
        issues.append(f"واحد «{'میلی‌لیتر' if p['unit'] == 'ml' else p['unit']}» با واحد مرجع (گرم) قابل مقایسه نیست")
    elif p["amount"] is not None and abs(p["amount"] - float(ref_grams)) > 1e-9:
        issues.append(f"وزن {p['amount']:g} گرم در برابر {float(ref_grams):g} گرم مرجع")
    if p["pack"] != int(ref_pack):
        issues.append(f"تعداد در بسته {p['pack']} در برابر {int(ref_pack)}")
    if p["model"] is not None and p["model"] != ref_model:
        issues.append(f"مدل «{p['model']}» در برابر «{ref_model}»")
    missing = []
    if p["model"] is None:
        missing.append("مدل در عنوان درج نشده")
    if p["amount"] is None:
        missing.append("وزن در عنوان درج نشده")
    has_barcode = barcode is not None and not (isinstance(barcode, float) and pd.isna(barcode)) and str(barcode).strip()
    if not has_barcode:
        missing.append("بارکد صفحه موجود نیست")
    status = MISMATCH if issues else (AMBIGUOUS if any("درج نشده" in m for m in missing) else MATCH)
    return {"parsed": p, "issues": issues, "missing": missing, "status": status}


def match_all(wb) -> pd.DataFrame:
    offers = wb["offers"]
    prods = wb["products"].set_index("شناسه داخلی محصول")
    rows = []
    for _, o in offers.iterrows():
        ref = prods.loc[o["شناسه داخلی محصول"]]
        r = match_offer(o["نام خام پلتفرم"], ref["فرم"], ref["وزن (گرم)"], ref["تعداد بسته تمرینی"], o["بارکد صفحه"])
        rows.append({"offer_id": o["شناسه عرضه تمرینی"], "account_id": o["شناسه اکانت"],
                     "product_id": o["شناسه داخلی محصول"], "title": o["نام خام پلتفرم"],
                     "reference_name": ref["نام دقیق مرجع رسمی"], "city": o["شهر"], "location": o["لوکیشن"],
                     "status": r["status"], "issues": r["issues"], "missing": r["missing"],
                     "uri": o["آدرس شبیه‌سازی عرضه"]})
    cols = ["offer_id", "account_id", "product_id", "title", "reference_name", "city", "location", "status",
            "issues", "missing", "uri"]
    return pd.DataFrame(rows, columns=cols)
