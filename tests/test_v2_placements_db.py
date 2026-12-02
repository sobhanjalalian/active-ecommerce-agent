"""Observed media placements through the database and HTTP: import, quarantine, idempotency, API."""

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect, select

from api import auth
from api.main import app
from app import api_v2
from app.config import DataOrigin
from app.db import media_placements, quarantined_records
from app.ingestion.runner import import_file, _placement_record

NOW = datetime.now(timezone.utc)
HEAD = "platform,placement_type,page,position,advertiser,title,evidence_uri,observed_at\n"


def ts(**d):
    return (NOW - timedelta(**d)).isoformat()


def csv(*rows):
    return (HEAD + "\n".join(rows) + "\n").encode("utf-8")


def imp(eng, content):
    return import_file(eng, content, "placements.csv", dataset="media_placements", origin=DataOrigin.IMPORTED, actor="tester")


def test_migration_created_the_table_and_its_index(v2_engine):
    insp = inspect(v2_engine)
    assert "media_placements" in insp.get_table_names()
    assert "ix_placements_lookup" in {i["name"] for i in insp.get_indexes("media_placements")}


def test_bad_rows_are_quarantined_with_reasons(v2_engine):
    t = ts(hours=2)
    out = imp(v2_engine, csv(
        f"digikala,slider_a,home,1,اکتیو,جشنواره اکتیو,shots/1.png,{t}",       # valid
        f"digikala,slider_z,home,1,اکتیو,x,,{t}",                                # unknown type
        f"digikala,slider_a,home,0,اکتیو,x,,{t}",                                # position 0
        f"digikala,slider_a,home,2,,,,{t}",                                      # nobody's banner
        f"amazon,slider_a,home,3,اکتیو,x,,{t}",                                  # unknown shop
        f"digikala,slider_a,home,4,اکتیو,x,,{(NOW + timedelta(days=2)).isoformat()}",   # future
        f"digikala,slider_a,home,1,اکتیو,جشنواره اکتیو,shots/1.png,{t}"))      # duplicate in file
    assert (out["valid"], out["rejected"], out["status"]) == (1, 6, "partial")
    with v2_engine.connect() as c:
        codes = {i["code"] for q in c.execute(select(quarantined_records)).mappings() for i in q["issues"]}
    assert {"invalid", "range", "missing", "future", "duplicate"} <= codes


def test_reimporting_is_idempotent_and_an_empty_position_is_kept_unknown(v2_engine):
    t = ts(hours=2)
    content = csv(f"okala,store_banner,shop-12,,اکتیو,بنر فروشگاه,,{t}")
    first, again = imp(v2_engine, content), imp(v2_engine, content)
    assert (first["valid"], again["valid"], again["duplicates"]) == (1, 0, 1)
    with v2_engine.connect() as c:
        r = c.execute(select(media_placements)).mappings().one()
    assert r["position"] is None and r["page"] == "shop-12" and r["origin"] == "IMPORTED"


def test_connector_record_maps_to_a_placement_row():
    row = _placement_record({"platform": "digikala", "placement_type": "carousel", "position": 2, "brand": "اکتیو",
                             "image": "i.png", "observed_at": "2026-12-01T10:00:00+00:00"}, {})
    assert (row["advertiser"], row["image_url"], row["position"]) == ("اکتیو", "i.png", 2)


@pytest.fixture()
def client(v2_engine, tmp_path, monkeypatch):
    monkeypatch.setattr(auth, "REVOKED", tmp_path / "revoked.json")
    auth._fail.clear()
    app.dependency_overrides[api_v2.engine] = lambda: v2_engine
    c = TestClient(app)
    assert c.post("/api/auth/login", json={"email": auth.admin_email(), "password": auth.DEFAULT_PASSWORD}).status_code == 200
    yield c
    app.dependency_overrides.clear()


def upload(c, content):
    r = c.post("/api/v2/ingestion/import", data={"dataset": "media_placements", "origin": "IMPORTED"},
               files={"file": ("placements.csv", content, "text/csv")})
    assert r.status_code == 200, r.text


def test_placements_require_login(v2_engine):
    app.dependency_overrides[api_v2.engine] = lambda: v2_engine
    try:
        assert TestClient(app).get("/api/v2/placements").status_code == 401
    finally:
        app.dependency_overrides.clear()


def test_placements_api_share_changes_and_history(client):
    old, new = ts(days=1), ts(hours=1)
    upload(client, csv(f"digikala,slider_a,home,1,اکتیو,بنر,,{old}", f"digikala,slider_a,home,2,سافتلن,بنر,,{old}",
                       f"digikala,carousel,home,1,اکتیو,بنر,,{old}"))
    first = client.get("/api/v2/placements").json()["items"][0]
    assert (first["slots"], first["own"], first["changes"]) == (3, 2, None)
    upload(client, csv(f"digikala,slider_a,home,1,سافتلن,بنر,,{new}", f"digikala,slider_a,home,2,اکتیو,بنر,,{new}"))
    item = client.get("/api/v2/placements", params={"platform": "digikala"}).json()["items"][0]
    assert item["looks"] == 2 and (item["slots"], item["own"]) == (2, 1) and item["origin"] == "IMPORTED"
    kinds = {e["type"] for e in item["changes"]}
    assert {"LOST_TO_RIVAL", "WON_FROM_RIVAL", "REMOVED"} <= kinds
    h = client.get("/api/v2/placements/history", params={"platform": "digikala"}).json()["items"]
    assert [x["own"] for x in h] == [2, 1]


def test_placements_api_rejects_unknown_shop_and_reports_missing_history(client):
    assert client.get("/api/v2/placements", params={"platform": "amazon"}).status_code == 422
    assert client.get("/api/v2/placements/history", params={"platform": "okala"}).status_code == 404


def test_the_upload_endpoint_accepts_exactly_the_datasets_the_importer_knows():
    from typing import get_args

    from app.ingestion.datasets import DATASETS
    assert set(get_args(api_v2.DatasetName)) == set(DATASETS)


def test_the_dataset_is_listed_for_import(client):
    assert "media_placements" in client.get("/api/v2/ingestion/datasets").json()["datasets"]
