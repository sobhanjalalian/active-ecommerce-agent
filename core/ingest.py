"""Ingestion layer: read the Active workbook strictly inside Excel Table bounds.

Rules (from the workbook guide sheet and the bootcamp brief):
- Read each sheet only inside its Excel Table range (footnotes outside tables are ignored).
- Scenario config (cutoff day/hour, max observation age, base cap) is read from the guide sheet,
  never hard-coded, so changing the workbook changes the app.
- Time is a continuous scenario hour: (day - 1) * 24 + hour.
- Nothing after the cutoff hour is visible ("future evidence must not enter decisions").
- Quarantined sheets (test inputs, reference calculations) are NOT part of the operational data.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import openpyxl
import pandas as pd

# Persian sheet names -> technical English keys
SHEETS = {
    "guide": "راهنما",
    "daily_plan": "تحقق روزانه",
    "media_plan": "مدیاپلن",
    "media_exec": "اجرای رسانه",
    "products": "کالاهای مرجع",
    "offers": "جامعه عرضه",
    "sampling": "نمونه‌گیری",
    "observations": "پایش عرضه",
    "stock": "موجودی اکانت",
    "policies": "سیاست تخفیف",
    "sales": "فروش روزانه",
    "monthly_plan": "برنامه ماهانه",
    "cases": "پرونده‌ها",
    "case_events": "رویداد پرونده",
    "evidence": "شواهد خواندنی",
    # Not operational data: used only by tests / import simulation
    "test_imports": "ورودی آزمون",
    "reference": "مرجع محاسبات",
    "acceptance_tests": "آزمون‌ها",
}

# Columns renamed to English for the code; all other columns keep their Persian names.
COLUMNS = {
    "sales": {
        "شناسه رکورد": "record_id", "روز از مهر": "day", "ماه": "month", "شناسه اکانت": "account_id",
        "شناسه داخلی محصول": "product_id", "ثبت‌شده (بسته)": "ordered", "لغو (بسته)": "cancelled",
        "مرجوع (بسته)": "returned", "قیمت مرجع تمرینی (تومان)": "reference_price",
        "تخفیف مصرف‌کننده": "consumer_discount", "سهم برند": "brand_share",
        "فروش خالص (بسته)": "net_units", "فروش مصرف‌کننده (تومان)": "consumer_sales_toman",
        "حمایت تخفیف برند (تومان)": "brand_discount_support_toman",
        "زمان رکورد (ساعت سناریو)": "record_hour", "ترتیب اصلاح رکورد": "revision",
    },
    "daily_plan": {
        "روز از مهر": "day", "ماه": "month", "شناسه اکانت": "account_id",
        "وزن برنامه روز": "day_weight", "جمع وزن روزهای ماه": "month_weight_sum",
        "هدف روز (بسته)": "sheet_day_target",
    },
    "monthly_plan": {
        "ماه": "month", "ترتیب ماه": "month_order", "شناسه اکانت": "account_id",
        "هدف خالص بسته": "target_units", "بودجه مدیا (تومان)": "media_budget_toman",
        "بودجه حمایت تخفیف برند (تومان)": "discount_budget_toman", "سهم برند در تخفیف": "brand_share",
        "سقف کمپین": "campaign_cap",
    },
    "policies": {
        "شناسه سیاست": "policy_id", "شناسه اکانت": "account_id", "شناسه محصول یا *": "product_scope",
        "دامنه عرضه": "offer_scope", "دامنه موقعیت": "location_scope", "روز آغاز از مهر": "start_day",
        "روز پایان از مهر": "end_day", "حداکثر تخفیف": "max_discount", "اولویت": "priority",
        "عنوان سیاست": "title", "وضعیت تصویب": "approval_status",
    },
    "observations": {
        "شناسه مشاهده": "observation_id", "دور یا مأموریت": "round", "روز شاهد از مهر": "day",
        "شناسه اکانت": "account_id", "شناسه عرضه": "offer_id", "شناسه داخلی محصول": "product_id",
        "شهر": "city", "لوکیشن": "location", "وضعیت قابل سفارش بودن": "availability",
        "قیمت مرجع (تومان)": "reference_price", "قیمت فروش (تومان)": "sale_price",
        "زمان شاهد (ساعت سناریو)": "observed_hour", "زمان دسترسی شاهد (ساعت سناریو)": "access_hour",
        "ترتیب اصلاح رکورد": "revision", "نوع نمونه": "sample_type",
    },
    "stock": {
        "شناسه گزارش": "report_id", "روز از مهر": "day", "شناسه اکانت": "account_id",
        "شناسه داخلی محصول": "product_id", "موجودی قابل فروش (بسته)": "available_units",
        "رزرو (بسته)": "reserved_units", "فروش خالص ۷ روز (بسته)": "net_units_7d",
        "زمان گزارش (ساعت سناریو)": "report_hour", "ترتیب اصلاح رکورد": "revision",
    },
    "media_plan": {
        "شناسه تعهد": "commitment_id", "ماه": "month", "شناسه اکانت": "account_id", "رسانه": "channel",
        "روز شروع از مهر": "start_day", "روز پایان از مهر": "end_day",
        "جایگاه و شرط نمایش": "placement", "خلاقه مصوب فرضی": "creative",
        "مقصد مصوب فرضی": "destination", "دامنه جغرافیایی یا مخاطب": "scope",
        "واحد تعهد": "unit", "حجم تعهد کل": "committed_volume", "نرخ هر واحد (تومان)": "unit_rate",
        "مقسوم‌علیه صورتحساب": "billing_divisor", "بودجه تعهد (تومان)": "budget_toman",
        "حداقل تحویل قابل پذیرش": "min_delivery_ratio",
    },
    "media_exec": {
        "شناسه گزارش": "report_id", "شناسه تعهد": "commitment_id", "شناسه اکانت": "account_id",
        "روز گزارش از مهر": "report_day", "واحد تحویل گزارش‌شده": "delivered_units",
        "هزینه گزارش‌شده (تومان)": "reported_cost_toman", "کلیک گزارش‌شده": "reported_clicks",
        "نتیجه مشاهده مستقل": "independent_check", "جایگاه مشاهده‌شده": "obs_placement",
        "خلاقه مشاهده‌شده": "obs_creative", "مقصد مشاهده‌شده": "obs_destination",
        "دامنه گزارش‌شده": "obs_scope", "زمان گزارش (ساعت سناریو)": "report_hour",
        "زمان دسترسی (ساعت سناریو)": "access_hour", "ترتیب اصلاح رکورد": "revision",
    },
    "evidence": {
        "نشانی شاهد": "uri", "نوع محتوا": "content_type", "زمان تولید (ساعت سناریو)": "created_hour",
        "زمان دسترسی (ساعت سناریو)": "access_hour", "رکورد مرتبط": "related_record",
        "محتوای قابل خواندن ابزار": "content",
    },
    "cases": {
        "شناسه پرونده": "case_id", "نوع مسئله": "issue_type", "شناسه اکانت": "account_id",
        "شناسه محصول": "product_id", "دامنه عرضه یا تعهد": "scope_id",
        "زمان آغاز (ساعت سناریو)": "opened_hour", "وضعیت در آخرین رویداد": "status",
        "زمان بستن (ساعت سناریو)": "closed_hour", "مسئول": "owner",
    },
    "case_events": {
        "شناسه رویداد": "event_id", "شناسه پرونده": "case_id",
        "زمان رویداد (ساعت سناریو)": "event_hour", "نوع رویداد": "event_type",
        "وضعیت پس از رویداد": "status_after", "وضعیت تأیید": "approval_status",
        "مرجع شاهد یا رکورد": "evidence_ref",
    },
}

# Business key of each operational table (used for upsert / de-duplication)
KEYS = {
    "sales": "record_id", "observations": "observation_id", "stock": "report_id",
    "media_exec": "report_id", "media_plan": "commitment_id", "policies": "policy_id",
}

# Guide-sheet rows that hold the scenario configuration
GUIDE_KEYS = {
    "روز تحلیل از ابتدای مهر": "cutoff_day",
    "ساعت تحلیل": "cutoff_hour_of_day",
    "حداکثر سن معتبر پایش (ساعت)": "max_observation_age_h",
    "آخرین روز کامل فایل فروش": "last_complete_sales_day",
    "سقف عادی تخفیف x": "base_discount_cap",
    "حد بررسی تکمیلی عامل در هر دور": "agent_extra_checks_per_round",
}

# Persian placeholders that appear inside numeric columns
SENTINELS = {"آینده", "شروع نشده", "داده کهنه", "نامشخص", "خطای دریافت"}


def scenario_hour(day: float, hour: float) -> float:
    return (day - 1) * 24 + hour


@dataclass
class Config:
    cutoff_day: int
    cutoff_hour_of_day: float
    max_observation_age_h: float
    last_complete_sales_day: int
    base_discount_cap: float
    agent_extra_checks_per_round: int

    @property
    def cutoff_hours(self) -> float:
        return scenario_hour(self.cutoff_day, self.cutoff_hour_of_day)

    @property
    def last_sales_day(self) -> int:
        """Last day for which sales may be used: never past the cutoff or past the file's data."""
        return min(self.cutoff_day, self.last_complete_sales_day)


@dataclass
class Workbook:
    config: Config
    tables: dict[str, pd.DataFrame]
    rejected: list[dict[str, Any]] = field(default_factory=list)

    def __getitem__(self, key: str) -> pd.DataFrame:
        return self.tables[key]


def read_tables(path: str | Path) -> dict[str, pd.DataFrame]:
    """Read every sheet inside its first Excel Table range. Returns Persian-named raw frames."""
    wb = openpyxl.load_workbook(path, data_only=True)
    out: dict[str, pd.DataFrame] = {}
    for ws in wb.worksheets:
        if not ws.tables:
            continue
        table = next(iter(ws.tables.values()))
        ref = table if isinstance(table, str) else table.ref
        rows = [[c.value for c in r] for r in ws[ref]]
        out[ws.title] = pd.DataFrame(rows[1:], columns=rows[0])
    return out


def split_sentinel(series: pd.Series) -> tuple[pd.Series, pd.Series]:
    """Split a mixed column into (numeric values, status text). Text never becomes zero."""
    status = series.where(series.astype(str).isin(SENTINELS))
    numeric = pd.to_numeric(series.where(~series.astype(str).isin(SENTINELS)), errors="coerce")
    return numeric, status


def read_config(guide: pd.DataFrame) -> Config:
    values = dict(zip(guide["موضوع"], guide["مقدار یا تعریف"]))
    missing = [k for k in GUIDE_KEYS if k not in values]
    if missing:
        raise ValueError(f"Guide sheet is missing config rows: {missing}")
    kw = {GUIDE_KEYS[k]: values[k] for k in GUIDE_KEYS}
    return Config(
        cutoff_day=int(kw["cutoff_day"]),
        cutoff_hour_of_day=float(kw["cutoff_hour_of_day"]),
        max_observation_age_h=float(kw["max_observation_age_h"]),
        last_complete_sales_day=int(kw["last_complete_sales_day"]),
        base_discount_cap=float(kw["base_discount_cap"]),
        agent_extra_checks_per_round=int(kw["agent_extra_checks_per_round"]),
    )


def latest_revision(df: pd.DataFrame, key: str) -> pd.DataFrame:
    """Keep the highest revision per business key (upsert semantics)."""
    if "revision" not in df.columns:
        return df.drop_duplicates(subset=[key], keep="last")
    return df.sort_values([key, "revision"]).drop_duplicates(subset=[key], keep="last")


def apply_cutoff(name: str, df: pd.DataFrame, cfg: Config) -> pd.DataFrame:
    """Hide everything after the analysis cutoff."""
    cut = cfg.cutoff_hours
    if name == "sales":
        return df[df["day"] <= cfg.last_sales_day]
    if name == "observations":
        return df[df["access_hour"] <= cut]
    if name == "stock":
        return df[df["report_hour"] <= cut]
    if name == "media_exec":
        return df[df["access_hour"] <= cut]
    if name == "evidence":
        return df[df["access_hour"] <= cut]
    if name == "case_events":
        return df[df["event_hour"] <= cut]
    if name == "cases":
        return df[df["opened_hour"] <= cut]
    return df


def load(path: str | Path, config_override: dict[str, Any] | None = None) -> Workbook:
    raw = read_tables(path)
    cfg = read_config(raw[SHEETS["guide"]])
    if config_override:
        for k, v in config_override.items():
            setattr(cfg, k, v)

    tables: dict[str, pd.DataFrame] = {}
    for key, sheet in SHEETS.items():
        df = raw[sheet].copy()
        df = df.rename(columns=COLUMNS.get(key, {}))
        if key in KEYS:
            df = latest_revision(df, KEYS[key])
        df = apply_cutoff(key, df, cfg)
        tables[key] = df.reset_index(drop=True)
    return Workbook(config=cfg, tables=tables)


# ---------------------------------------------------------------------------
# Incremental import (upsert) used for re-imports and the workbook's test inputs
# ---------------------------------------------------------------------------

SALES_JSON_MAP = {
    "record_id": "record_id", "account_id": "account_id", "product_id": "product_id",
    "scenario_day": "day", "ordered": "ordered", "cancelled": "cancelled", "returned": "returned",
    "reference_price_toman": "reference_price", "consumer_discount": "consumer_discount",
    "brand_share": "brand_share",
}
SALES_REQUIRED = ["record_id", "account_id", "product_id", "day", "ordered", "cancelled", "returned"]


@dataclass
class ImportResult:
    status: str  # inserted | replaced | duplicate_ignored | stale_ignored | conflict_held | rejected
    reason: str = ""


def derive_sales_fields(row: dict[str, Any]) -> dict[str, Any]:
    row = dict(row)
    row["net_units"] = row["ordered"] - row["cancelled"] - row["returned"]
    if row.get("reference_price") is not None and row.get("consumer_discount") is not None:
        row["consumer_sales_toman"] = row["net_units"] * row["reference_price"] * (1 - row["consumer_discount"])
        if row.get("brand_share") is not None:
            row["brand_discount_support_toman"] = (
                row["net_units"] * row["reference_price"] * row["consumer_discount"] * row["brand_share"]
            )
    return row


def validate_sales_row(row: dict[str, Any]) -> str:
    missing = [k for k in SALES_REQUIRED if row.get(k) is None]
    if missing:
        return f"داده مفقود: {', '.join(missing)} (مفقود با صفر یکی نیست)"
    for k in ("ordered", "cancelled", "returned"):
        if row[k] < 0:
            return f"مقدار منفی در {k}"
    if row["cancelled"] + row["returned"] > row["ordered"]:
        return "لغو و مرجوع بیشتر از ثبت‌شده است"
    return ""


class SalesStore:
    """Upsert store for sales records keyed by record_id and revision.

    - same key, same revision, same content  -> duplicate ignored (totals unchanged)
    - same key, higher revision              -> replaces the record
    - same key, lower revision arriving late -> ignored (stale)
    - same key, same revision, other content -> held for review, record unchanged
    - missing/invalid fields                 -> rejected with a reason
    """

    VALUE_FIELDS = ["account_id", "product_id", "day", "ordered", "cancelled", "returned",
                    "reference_price", "consumer_discount", "brand_share"]

    def __init__(self, sales: pd.DataFrame):
        self.rows: dict[str, dict[str, Any]] = {r["record_id"]: r for r in sales.to_dict("records")}
        self.held: list[dict[str, Any]] = []
        self.log: list[tuple[str, ImportResult]] = []

    def upsert(self, row: dict[str, Any], revision: int, transfer_id: str = "") -> ImportResult:
        error = validate_sales_row(row)
        if error:
            res = ImportResult("rejected", error)
        else:
            row = derive_sales_fields({**row, "revision": revision})
            cur = self.rows.get(row["record_id"])
            if cur is None:
                self.rows[row["record_id"]] = row
                res = ImportResult("inserted")
            elif revision > cur.get("revision", 1):
                self.rows[row["record_id"]] = {**cur, **row}
                res = ImportResult("replaced")
            elif revision < cur.get("revision", 1):
                res = ImportResult("stale_ignored", "نسخه قدیمی‌تر از رکورد موجود")
            else:
                same = all(_eq(cur.get(f), row.get(f)) for f in self.VALUE_FIELDS)
                if same:
                    res = ImportResult("duplicate_ignored")
                else:
                    self.held.append({"transfer_id": transfer_id, **row})
                    res = ImportResult("conflict_held", "کلید و ترتیب اصلاح یکسان با محتوای متفاوت؛ برای بررسی نگه داشته شد")
        self.log.append((transfer_id, res))
        return res

    def frame(self) -> pd.DataFrame:
        return pd.DataFrame(list(self.rows.values()))


def _eq(a: Any, b: Any) -> bool:
    try:
        return float(a) == float(b)
    except (TypeError, ValueError):
        return a == b


def parse_sales_payload(raw_json: str) -> dict[str, Any]:
    data = json.loads(raw_json)
    return {SALES_JSON_MAP[k]: v for k, v in data.items() if k in SALES_JSON_MAP}
