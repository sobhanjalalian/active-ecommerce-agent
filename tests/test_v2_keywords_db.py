"""Keyword rankings through the database and HTTP: import, quarantine, idempotency, connector mapping, API."""

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect, select

from api import auth
from api.main import app
from app import api_v2
from app.config import DataOrigin
from app.db import keyword_rankings, quarantined_records
from app.ingestion.runner import _search_record, import_file

NOW = datetime.now(timezone.utc)
HEAD = "platform,keyword,platform_product_id,title,brand,rank,is_sponsored,observed_at\n"


def ts(**d):
    return (NOW - timedelta(**d)).isoformat()


def csv(*rows):
    return (HEAD + "\n".join(rows) + "\n").encode("utf-8")


def imp(eng, content):
    return import_file(eng, content, "rank.csv", dataset="keyword_rankings", origin=DataOrigin.IMPORTED, actor="tester")


def test_migration_created_the_table_and_its_index(v2_engine):
    insp = inspect(v2_engine)
    assert "keyword_rankings" in insp.get_table_names()
    assert "ix_kw_lookup" in {i["name"] for i in insp.get_indexes("keyword_rankings")}


def test_bad_rows_are_quarantined_with_reasons(v2_engine):
    t = ts(hours=2)
    out = imp(v2_engine, csv(
        f"okala,مایع لباسشویی,ok-1,مایع لباسشویی اکتیو,,1,false,{t}",       # valid
        f"okala,مایع لباسشویی,ok-2,x,,0,false,{t}",                          # rank 0
        f"okala,مایع لباسشویی,ok-3,x,,abc,false,{t}",                        # rank not a number
        f"okala,,ok-4,x,,2,false,{t}",                                       # no search word
        f"amazon,مایع لباسشویی,ok-5,x,,2,false,{t}",                         # unknown shop
        f"okala,مایع لباسشویی,ok-6,x,,2,false,{(NOW + timedelta(days=3)).isoformat()}",   # future
        f"okala,مایع لباسشویی,ok-1,مایع لباسشویی اکتیو,,1,false,{t}"))      # duplicate in file
    assert (out["valid"], out["rejected"], out["status"]) == (1, 6, "partial")
    with v2_engine.connect() as c:
        codes = {i["code"] for q in c.execute(select(quarantined_records)).mappings() for i in q["issues"]}
    assert {"range", "type", "missing", "invalid", "future", "duplicate"} <= codes


def test_reimporting_the_same_rows_is_idempotent_and_spaces_in_the_search_word_are_collapsed(v2_engine):
    t = ts(hours=2)
    content = csv(f"digikala,  مایع   لباسشویی ,dkp-1,مایع لباسشویی اکتیو,اکتیو,3,true,{t}")
    first = imp(v2_engine, content)
    again = imp(v2_engine, content)
    assert (first["valid"], again["valid"], again["duplicates"]) == (1, 0, 1)
    with v2_engine.connect() as c:
        r = c.execute(select(keyword_rankings)).mappings().one()
    assert r["keyword"] == "مایع لباسشویی" and r["rank"] == 3 and r["is_sponsored"] is True and r["origin"] == "IMPORTED"


def test_connector_record_becomes_a_ranking_row_and_falls_back_to_the_requested_word():
    rec = {"platform": "snappmarket", "platform_product_id": "snappmarket-1", "title": "t", "brand": None,
           "result_rank": 4, "search_query": "اکتیو", "observed_at": "2026-12-01T10:00:00+00:00", "url": "u"}
    row = _search_record(rec, {})
    assert (row["keyword"], row["rank"], row["source_url"]) == ("اکتیو", 4, "u")
    dk = {**rec, "platform": "digikala", "search_query": None}
    assert _search_record(dk, {"q": "پودر لباسشویی"})["keyword"] == "پودر لباسشویی"
    assert _search_record(dk, {})["keyword"] is None              # no word anywhere: the row will be quarantined


@pytest.fixture()
def client(v2_engine, tmp_path, monkeypatch):
    monkeypatch.setattr(auth, "REVOKED", tmp_path / "revoked.json")
    auth._fail.clear()
    app.dependency_overrides[api_v2.engine] = lambda: v2_engine
    c = TestClient(app)
    r = c.post("/api/auth/login", json={"email": auth.admin_email(), "password": auth.DEFAULT_PASSWORD})
    assert r.status_code == 200
    yield c
    app.dependency_overrides.clear()


def upload(c, content):
    r = c.post("/api/v2/ingestion/import", data={"dataset": "keyword_rankings", "origin": "IMPORTED"},
               files={"file": ("rank.csv", content, "text/csv")})
    assert r.status_code == 200, r.text
    return r.json()


def test_keywords_require_login(v2_engine):
    app.dependency_overrides[api_v2.engine] = lambda: v2_engine
    try:
        assert TestClient(app).get("/api/v2/keywords").status_code == 401
    finally:
        app.dependency_overrides.clear()


def test_keywords_api_shows_the_latest_look_the_change_and_the_history(client):
    kw = "مایع لباسشویی"
    old, new = ts(days=1), ts(hours=1)
    upload(client, csv(f"okala,{kw},a1,مایع لباسشویی اکتیو 1.5 لیتری,,1,false,{old}",
                       f"okala,{kw},b1,مایع سافتلن,سافتلن,2,false,{old}",
                       f"okala,{kw},c1,مایع پرسیل,پرسیل,3,false,{old}",
                       f"okala,{kw},d1,مایع لطیفه,لطیفه,4,false,{old}",
                       f"okala,{kw},e1,مایع شون,شون,5,false,{old}"))
    first = client.get("/api/v2/keywords").json()
    assert first["total"] == 1 and first["items"][0]["changes"] is None and first["items"][0]["own_best"] == 1
    upload(client, csv(f"okala,{kw},b1,مایع سافتلن,سافتلن,1,false,{new}",
                       f"okala,{kw},c1,مایع پرسیل,پرسیل,2,false,{new}",
                       f"okala,{kw},d1,مایع لطیفه,لطیفه,3,false,{new}",
                       f"okala,{kw},a1,مایع لباسشویی اکتیو 1.5 لیتری,,4,false,{new}",
                       f"okala,{kw},e1,مایع شون,شون,5,false,{new}"))
    item = client.get("/api/v2/keywords", params={"platform": "okala"}).json()["items"][0]
    assert item["snapshots"] == 2 and item["own_best"] == 4 and item["leader_brand"] == "سافتلن" and item["origin"] == "IMPORTED"
    kinds = {e["type"] for e in item["changes"]}
    assert {"DROPPED", "NEW_LEADER"} <= kinds
    h = client.get("/api/v2/keywords/history", params={"platform": "okala", "keyword": kw}).json()["items"]
    assert [x["own_best"] for x in h] == [1, 4]


def test_keywords_api_rejects_unknown_platform_and_reports_missing_history(client):
    assert client.get("/api/v2/keywords", params={"platform": "amazon"}).status_code == 422
    assert client.get("/api/v2/keywords/history", params={"platform": "okala", "keyword": "نیست"}).status_code == 404


def test_the_dataset_is_listed_for_import(client):
    assert "keyword_rankings" in client.get("/api/v2/ingestion/datasets").json()["datasets"]
