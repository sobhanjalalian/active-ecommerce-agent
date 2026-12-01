"""Load the bootcamp sample workbook into the V2 tables, so the V2 pages have something to show.

Everything loaded here is labelled SIMULATED (the workbook's own guide: sales, prices, contracts, budgets,
platform pages and monitoring evidence are all made up for the exercise).

* discount_policies   <- «سیاست تخفیف» (approved policies only)
* product_observations <- «پایش عرضه» (latest revision, only what was accessible by the analysis cut-off;
                         rows with a fetch error carry no price and are skipped)
* media_performance    <- «اجرای رسانه» (latest cumulative report per commitment; reports of one commitment
                         are cumulative and are never summed, as the workbook says)

The workbook has NO attributed sales for media. To let the optimizer run in the demo, attributed revenue is
an explicit assumption: spend x a fixed return per channel (below), marked is_estimated with attribution
method "manual". The budget page shows this. Real use needs the platforms' own attributed sales.

Not read: «مرجع محاسبات» (reference calculations) and «ورودی آزمون» (quarantined test inputs).

The scenario has no year. To store timestamps, scenario day 1 (1 Mehr) is placed on 2025-09-23 (1 Mehr 1404),
Tehran time. This is a display convention, not a real calendar.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.engine import Engine

from app.config import DataOrigin, load_settings
from app.db import discount_policies, media_performance_daily, product_observations, promotions
from app.ingestion.runner import ingest_rows

ROOT = Path(__file__).resolve().parents[1]
WORKBOOK = ROOT / "data" / "active_sample.xlsx"
DAY1 = date(2025, 9, 23)                     # 1 Mehr 1404
TEHRAN = timezone(timedelta(hours=3, minutes=30))
PLATFORM = {"ACC-DIGI": "digikala", "ACC-OKALA": "okala", "ACC-SNAPP": "snappmarket"}
AVAIL = {"قابل سفارش": "in_stock", "ناموجود": "out_of_stock"}
# ASSUMED attributed revenue per toman of media (the workbook has none); gross margin assumed 35 %
ASSUMED_RETURN = {"سرچ کیوورد": 7.0, "بنر": 4.5, "پیامک": 3.0}
ASSUMED_RETURN_OTHER = 4.0
ASSUMED_MARGIN = 0.35
SOURCE = "sample_workbook"


def scenario_time(hour: float) -> datetime:
    """Continuous scenario hour (0 = 1 Mehr 00:00) -> aware datetime, Tehran time."""
    return datetime(DAY1.year, DAY1.month, DAY1.day, tzinfo=TEHRAN) + timedelta(hours=float(hour))


def scenario_date(day: float) -> date:
    return DAY1 + timedelta(days=int(day) - 1)


def _num(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if f != f else f                 # NaN -> None


def build(path: Path = WORKBOOK) -> dict[str, list[dict]]:
    from core import ingest
    wb = ingest.load(path)
    t = wb.tables

    pols = []
    for r in t["policies"].to_dict("records"):
        if r.get("approval_status") and "مصوب" not in str(r["approval_status"]):
            continue
        pols.append({"policy_id": r["policy_id"], "platform": PLATFORM.get(r["account_id"], "*"),
                     "product_id": str(r.get("product_scope") or "*"), "max_discount": float(r["max_discount"]),
                     "valid_from": scenario_date(r["start_day"]).isoformat(),
                     "valid_to": scenario_date(r["end_day"]).isoformat(), "priority": int(r.get("priority") or 0)})

    obs = []
    for r in t["observations"].to_dict("records"):
        sale, ref = _num(r.get("sale_price")), _num(r.get("reference_price"))
        platform = PLATFORM.get(r.get("account_id"))
        if not platform or not sale:                         # fetch error: no price was seen
            continue
        obs.append({"platform": platform, "platform_product_id": r["offer_id"], "product_id": r.get("product_id"),
                    "title": r.get("عنوان خام مشاهده‌شده"), "list_price": ref, "sale_price": sale,
                    "availability": AVAIL.get(r.get("availability"), "unknown"),
                    "observed_at": scenario_time(r["observed_hour"]).isoformat(),
                    "source_url": r.get("آدرس شاهد شبیه‌سازی")})
    obs.sort(key=lambda x: x["observed_at"])                 # promotion events are detected in time order

    plan = {r["commitment_id"]: r for r in t["media_plan"].to_dict("records")}
    latest: dict[str, dict] = {}
    for r in t["media_exec"].to_dict("records"):
        cid = r["commitment_id"]
        if cid not in latest or float(r["report_hour"]) > float(latest[cid]["report_hour"]):
            latest[cid] = r
    media = []
    for cid, r in sorted(latest.items()):
        platform = PLATFORM.get(r.get("account_id"))
        spend = _num(r.get("reported_cost_toman"))
        if not platform or spend is None:
            continue
        p = plan.get(cid, {})
        ret = ASSUMED_RETURN.get(p.get("channel"), ASSUMED_RETURN_OTHER)
        clicks = _num(r.get("reported_clicks"))
        delivered = _num(r.get("delivered_units"))
        impressions = delivered * 1000 if p.get("unit") == "هزار نمایش" and delivered is not None else None
        if impressions is not None and clicks is not None and clicks > impressions:
            impressions = None
        media.append({"platform": platform, "campaign_id": cid, "date": scenario_date(r["report_day"]).isoformat(),
                      "spend": spend, "impressions": impressions, "clicks": clicks,
                      "attributed_revenue": round(spend * ret), "attribution_method": "manual",
                      "gross_margin": ASSUMED_MARGIN, "is_estimated": "true"})
    return {"discount_policies": pols, "product_observations": obs, "media_performance": media}


def status(engine: Engine) -> dict:
    with engine.connect() as c:
        n = lambda t: c.execute(select(func.count()).select_from(t)).scalar_one()  # noqa: E731
        return {"product_observations": n(product_observations), "promotions": n(promotions),
                "discount_policies": n(discount_policies), "media_performance": n(media_performance_daily)}


def load(engine: Engine, actor: str, path: Path = WORKBOOK) -> dict:
    """Idempotent: a second load stores nothing new (natural-key duplicates)."""
    data = build(path)
    s = load_settings()
    runs = {ds: ingest_rows(engine, data[ds], dataset=ds, origin=DataOrigin.SIMULATED, actor=actor, source=SOURCE,
                            settings=s)
            for ds in ("discount_policies", "product_observations", "media_performance")}
    return {"runs": runs, "status": status(engine)}
