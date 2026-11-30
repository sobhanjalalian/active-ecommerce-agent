"""File import, validation/quarantine, idempotency, promotion detection and cap compliance."""

import io
import json

import openpyxl
import pytest
from sqlalchemy import select

from app.config import DataOrigin
from app.db import product_observations, promotion_events, quarantined_records
from app.ingestion.readers import UnsupportedFile, read_rows
from app.ingestion.runner import import_file
from app.intelligence import promotions as promo
from app.config import load_settings

HEAD = "platform,platform_product_id,product_id,title,list_price,sale_price,availability,observed_at\n"


def csv(*rows):
    return (HEAD + "\n".join(rows) + "\n").encode("utf-8")


def imp(eng, content, name="obs.csv", dataset="product_observations", origin=DataOrigin.IMPORTED):
    return import_file(eng, content, name, dataset=dataset, origin=origin, actor="tester")


def test_invalid_rows_are_quarantined_with_reasons(v2_engine):
    out = imp(v2_engine, csv(
        "digikala,dkp-1,P1,Active hand soap,100000,80000,in_stock,2026-11-01T10:00:00+03:30",   # valid
        "digikala,dkp-2,P1,x,100000,-5,in_stock,2026-11-01T10:00:00+03:30",                    # negative price
        "digikala,dkp-3,P1,x,100000,80000,in_stock,2099-01-01T00:00:00+00:00",                 # future
        "digikala,dkp-4,P1,x,100000,120000,in_stock,2026-11-01T10:00:00+03:30",                # sale > list
        "digikala,dkp-5,P1,x,100000,1000,in_stock,2026-11-01T10:00:00+03:30",                  # 99% discount
        "amazon,dkp-6,P1,x,100000,80000,in_stock,2026-11-01T10:00:00+03:30",                   # unknown platform
        "digikala,,P1,x,100000,80000,in_stock,2026-11-01T10:00:00+03:30",                      # missing id
        "digikala,dkp-1,P1,Active hand soap,100000,80000,in_stock,2026-11-01T10:00:00+03:30",  # duplicate in file
    ))
    assert (out["valid"], out["rejected"], out["status"]) == (1, 7, "partial")
    with v2_engine.connect() as c:
        codes = sorted(i["code"] for q in c.execute(select(quarantined_records)).mappings() for i in q["issues"])
    assert {"range", "future", "inconsistent", "implausible", "invalid", "missing", "duplicate"} <= set(codes)


def test_missing_reference_price_stays_unknown_not_zero(v2_engine):
    imp(v2_engine, csv("okala,ok-1,P1,x,,50000,in_stock,2026-11-01T10:00:00Z"))
    with v2_engine.connect() as c:
        r = c.execute(select(product_observations)).mappings().one()
    assert r["list_price"] is None and r["discount_pct"] is None


def test_reimport_is_idempotent(v2_engine):
    content = csv("digikala,dkp-1,P1,x,100000,80000,in_stock,2026-11-01T10:00:00Z")
    first, second = imp(v2_engine, content), imp(v2_engine, content)
    assert first["valid"] == 1 and second["valid"] == 0 and second["duplicates"] == 1
    with v2_engine.connect() as c:
        assert len(c.execute(select(product_observations)).all()) == 1


def test_uploaded_file_can_never_be_live(v2_engine):
    with pytest.raises(ValueError):
        imp(v2_engine, csv(), origin=DataOrigin.LIVE)


def test_readers_accept_json_and_xlsx_and_refuse_others():
    rows = [{"platform": "okala", "sale_price": 1}]
    assert read_rows(json.dumps({"records": rows}).encode(), "a.json") == rows
    wb = openpyxl.Workbook()
    wb.active.append(["platform", "sale_price"])
    wb.active.append(["okala", 1])
    buf = io.BytesIO()
    wb.save(buf)
    assert read_rows(buf.getvalue(), "a.xlsx") == rows
    with pytest.raises(UnsupportedFile):
        read_rows(b"MZ\x90\x00", "a.exe")
    with pytest.raises(UnsupportedFile):
        read_rows(b"not a zip", "a.xlsx")


# ---------------------------------------------------------------- promotions
def _events(eng):
    with eng.connect() as c:
        return [e["event_type"] for e in c.execute(select(promotion_events).order_by(promotion_events.c.at,
                                                                                    promotion_events.c.event_id)).mappings()]


def test_promotion_lifecycle_start_change_end(v2_engine):
    imp(v2_engine, csv("digikala,dkp-1,P1,x,100000,90000,in_stock,2026-11-01T10:00:00Z"))   # 10 % → STARTED
    imp(v2_engine, csv("digikala,dkp-1,P1,x,100000,90000,in_stock,2026-11-02T10:00:00Z"))   # same → no event
    imp(v2_engine, csv("digikala,dkp-1,P1,x,100000,75000,in_stock,2026-11-03T10:00:00Z"))   # 25 % → CHANGED
    imp(v2_engine, csv("digikala,dkp-1,P1,x,,75000,in_stock,2026-11-04T10:00:00Z"))         # unknown → no end
    imp(v2_engine, csv("digikala,dkp-1,P1,x,100000,100000,in_stock,2026-11-05T10:00:00Z"))  # 0 % → ENDED
    assert _events(v2_engine) == ["STARTED", "DISCOUNT_CHANGED", "ENDED"]
    with v2_engine.connect() as c:
        p = promo.list_promotions(c, load_settings())["items"][0]
        h = promo.history(c, p["promotion_id"])
    assert p["status"] == "ENDED" and len(h["events"]) == 3


def test_inflated_reference_price_is_flagged(v2_engine):
    imp(v2_engine, csv("snappmarket,sm-1,P1,x,100000,100000,in_stock,2026-11-01T10:00:00Z"))
    imp(v2_engine, csv("snappmarket,sm-1,P1,x,130000,100000,in_stock,2026-11-02T10:00:00Z"))  # list +30 %
    assert "SUSPICIOUS_PRICE" in _events(v2_engine)


def test_displayed_discount_is_checked_against_approved_cap(v2_engine):
    pol = ("policy_id,platform,product_id,max_discount,valid_from,valid_to,priority\n"
           "POL-ALL,*,*,0.30,2026-01-01,2026-12-31,0\n"
           "POL-P1,digikala,P1,0.15,2026-01-01,2026-12-31,1\n").encode()
    assert imp(v2_engine, pol, "p.csv", "discount_policies")["valid"] == 2
    imp(v2_engine, csv("digikala,dkp-1,P1,x,100000,80000,in_stock,2026-11-01T10:00:00Z",     # 20 % > 15 %
                       "okala,ok-1,P1,x,100000,80000,in_stock,2026-11-01T10:00:00Z",          # 20 % ≤ 30 %
                       "okala,ok-2,,x,100000,80000,in_stock,2026-11-01T10:00:00Z"))           # unmatched
    with v2_engine.connect() as c:
        items = {p["platform_product_id"]: p for p in promo.list_promotions(c, load_settings())["items"]}
        both = promo.cross_platform(c, "P1")
    assert items["dkp-1"]["compliance"] == "BREACH" and items["dkp-1"]["policy_id"] == "POL-P1"
    assert items["ok-1"]["compliance"] == "COMPLIANT"
    assert items["ok-2"]["compliance"] == "UNKNOWN_NO_POLICY"
    assert {b["platform"] for b in both} == {"digikala", "okala"}
