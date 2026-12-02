"""Ingestion runs: extraction → raw storage → validation → quarantine → normalized persistence.

Every run is recorded in `ingestion_runs` (who, what, origin, counts, status). Re-importing the same
rows is idempotent: a row whose natural key is already stored is counted as a duplicate, not re-inserted.
A failure on one platform never stops the others (`collect_all`).
"""

from __future__ import annotations

import hashlib
import logging
import uuid

from sqlalchemy import and_, insert, select, update
from sqlalchemy.engine import Engine

from app.config import DataOrigin, Settings, load_settings
from app.connectors.base import AccessStatus, Capability
from app.connectors.platforms import get_connector
from app.db import (discount_policies, ingestion_runs, keyword_rankings, media_performance_daily, media_placements,
                    product_observations, quarantined_records, raw_records, utcnow)
from app.governance import audit
from app.ingestion.datasets import DATASETS, Issue, natural_key, validate
from app.ingestion.readers import read_rows
from app.intelligence import promotions

log = logging.getLogger("active.ingestion")

# which dataset a connector capability feeds
CAPABILITY_DATASET = {Capability.PRICES: "product_observations", Capability.PROMOTIONS: "product_observations",
                      Capability.PRODUCTS: "product_observations", Capability.CAMPAIGN_DATA: "media_performance",
                      Capability.SEARCH_RESULTS: "keyword_rankings", Capability.MEDIA_PLACEMENTS: "media_placements"}


def _search_record(rec: dict, params: dict) -> dict:
    """A connector's search-result record as a keyword_rankings row. The search word is the one the record carries
    or, failing that, the one the request asked for; without either the row is quarantined (never guessed)."""
    return {"platform": rec.get("platform"), "keyword": rec.get("search_query") or rec.get("query") or params.get("q") or params.get("query"),
            "platform_product_id": rec.get("platform_product_id"), "product_id": rec.get("product_id"),
            "title": rec.get("title"), "brand": rec.get("brand"), "rank": rec.get("result_rank"),
            "is_sponsored": bool(rec.get("is_sponsored")), "observed_at": rec.get("observed_at"), "source_url": rec.get("url")}


def _placement_record(rec: dict, params: dict) -> dict:
    """A connector's banner record as a media_placements row (no connector produces these yet; kept so one can)."""
    return {"platform": rec.get("platform"), "placement_type": rec.get("placement_type"), "page": rec.get("page"),
            "position": rec.get("position"), "advertiser": rec.get("advertiser") or rec.get("brand"), "title": rec.get("title"),
            "target_url": rec.get("target_url") or rec.get("url"), "image_url": rec.get("image_url") or rec.get("image"),
            "evidence_uri": rec.get("evidence_uri"), "observed_at": rec.get("observed_at")}


RECORD_MAPPERS = {"keyword_rankings": _search_record, "media_placements": _placement_record}


def _exists(conn, dataset: str, row: dict) -> bool:
    if dataset == "product_observations":
        t = product_observations
        q = select(t.c.observation_id).where(and_(t.c.platform == row["platform"],
                                                  t.c.platform_product_id == row["platform_product_id"],
                                                  t.c.observed_at == row["observed_at"]))
    elif dataset == "media_placements":
        t = media_placements
        q = select(t.c.placement_id).where(and_(t.c.platform == row["platform"], t.c.placement_type == row["placement_type"],
                                                t.c.page == row["page"], t.c.position == row["position"],
                                                t.c.observed_at == row["observed_at"]))
    elif dataset == "keyword_rankings":
        t = keyword_rankings
        q = select(t.c.ranking_id).where(and_(t.c.platform == row["platform"], t.c.keyword == row["keyword"],
                                              t.c.platform_product_id == row["platform_product_id"],
                                              t.c.observed_at == row["observed_at"]))
    elif dataset == "media_performance":
        t = media_performance_daily
        q = select(t.c.perf_id).where(and_(t.c.platform == row["platform"], t.c.campaign_id == row["campaign_id"],
                                           t.c.date == row["date"]))
    else:
        q = select(discount_policies.c.policy_id).where(discount_policies.c.policy_id == row["policy_id"])
    return conn.execute(q).first() is not None


def _store(conn, dataset: str, row: dict, run_id: str, raw_id: int, origin: str) -> int | None:
    if dataset == "product_observations":
        res = conn.execute(insert(product_observations).values(run_id=run_id, raw_id=raw_id, origin=origin, **row))
        return res.inserted_primary_key[0]
    if dataset == "media_placements":
        conn.execute(insert(media_placements).values(run_id=run_id, raw_id=raw_id, origin=origin, **row))
    elif dataset == "keyword_rankings":
        conn.execute(insert(keyword_rankings).values(run_id=run_id, raw_id=raw_id, origin=origin, **row))
    elif dataset == "media_performance":
        conn.execute(insert(media_performance_daily).values(run_id=run_id, origin=origin, **row))
    else:
        conn.execute(insert(discount_policies).values(run_id=run_id, origin=origin, **row))
    return None


def ingest_rows(engine: Engine, rows: list[dict], *, dataset: str, origin: DataOrigin, actor: str,
                source: str, platform: str | None = None, settings: Settings | None = None,
                content_sha256: str | None = None, run_id: str | None = None) -> dict:
    if dataset not in DATASETS:
        raise ValueError(f"unknown dataset {dataset!r}; one of {', '.join(DATASETS)}")
    s = settings or load_settings()
    run_id = run_id or "ING-" + uuid.uuid4().hex[:10]
    counts = {"fetched": len(rows), "valid": 0, "rejected": 0, "duplicates": 0}
    new_obs: list[int] = []
    seen_keys: set = set()
    with engine.begin() as conn:
        conn.execute(insert(ingestion_runs).values(
            run_id=run_id, source=source, platform=platform, dataset=dataset, origin=origin.value, status="running",
            triggered_by=actor, started_at=utcnow(), records_fetched=len(rows), content_sha256=content_sha256))
        for i, raw in enumerate(rows, 1):
            raw_id = conn.execute(insert(raw_records).values(run_id=run_id, row_number=i, payload=raw,
                                                             received_at=utcnow())).inserted_primary_key[0]
            row, issues = validate(dataset, raw, s.max_discount_sanity)
            if platform and row.get("platform") not in (None, platform) and dataset != "discount_policies":
                issues.append(Issue("platform", "mismatch", f"row platform {row.get('platform')!r} ≠ run platform {platform!r}"))
            if not issues:
                key = natural_key(dataset, row)
                if key in seen_keys:
                        issues.append(Issue("*", "duplicate", f"duplicate of an earlier row in this file: {key}"))
            if issues:
                counts["rejected"] += 1
                conn.execute(insert(quarantined_records).values(run_id=run_id, raw_id=raw_id, dataset=dataset,
                                                                issues=[x.as_dict() for x in issues],
                                                                created_at=utcnow()))
                continue
            seen_keys.add(natural_key(dataset, row))
            if _exists(conn, dataset, row):
                counts["duplicates"] += 1          # already stored by an earlier run: idempotent
                continue
            oid = _store(conn, dataset, row, run_id, raw_id, origin.value)
            counts["valid"] += 1
            if oid:
                new_obs.append(oid)
        promo = promotions.process_observations(conn, new_obs, s) if new_obs else {"events": 0}
        status = "ok" if counts["rejected"] == 0 else ("partial" if counts["valid"] or counts["duplicates"] else "failed")
        if not rows:
            status = "ok"
        conn.execute(update(ingestion_runs).where(ingestion_runs.c.run_id == run_id).values(
            status=status, finished_at=utcnow(), records_valid=counts["valid"], records_rejected=counts["rejected"],
            error_count=counts["rejected"], detail={"duplicates": counts["duplicates"], "promotion_events": promo["events"]}))
        audit(conn, actor, "ingestion.run", "ingestion_run", run_id,
              {"dataset": dataset, "origin": origin.value, "source": source, **counts, "status": status})
    log.info("ingestion %s %s %s: %s", run_id, dataset, status, counts)
    return {"run_id": run_id, "status": status, "dataset": dataset, "origin": origin.value, **counts,
            "promotion_events": promo["events"]}


def import_file(engine: Engine, content: bytes, filename: str, *, dataset: str, origin: DataOrigin, actor: str,
                platform: str | None = None, settings: Settings | None = None) -> dict:
    """Internal report upload. `origin` must be stated by the uploader: IMPORTED (real) or SIMULATED (sample)."""
    if origin == DataOrigin.LIVE:
        raise ValueError("an uploaded file is never LIVE; use IMPORTED or SIMULATED")
    rows = read_rows(content, filename)
    return ingest_rows(engine, rows, dataset=dataset, origin=origin, actor=actor, source="file_import",
                       platform=platform, settings=settings, content_sha256=hashlib.sha256(content).hexdigest())


def collect(engine: Engine, platform: str, capability: Capability, *, actor: str,
            settings: Settings | None = None, connector=None, **params) -> dict:
    """Run one connector capability. Unavailable capabilities are recorded as such, with no data."""
    s = settings or load_settings()
    conn_ = connector or get_connector(platform, s)
    res = conn_.fetch(capability, **params)
    dataset = CAPABILITY_DATASET.get(capability)
    if res.status != AccessStatus.AVAILABLE or dataset is None:
        run_id = "ING-" + uuid.uuid4().hex[:10]
        reason = res.reason if dataset else f"no dataset mapping for {capability.value} yet"
        with engine.begin() as conn:
            conn.execute(insert(ingestion_runs).values(
                run_id=run_id, source="connector", platform=platform, dataset=dataset or capability.value,
                origin=DataOrigin.LIVE.value, status="unavailable" if res.status != AccessStatus.ERROR else "failed",
                triggered_by=actor, started_at=res.fetched_at, finished_at=utcnow(), records_fetched=0,
                access_status=res.status.value, error_count=int(res.status == AccessStatus.ERROR),
                detail={"reason": reason, "method": res.method, "request_id": res.request_id}))
            audit(conn, actor, "ingestion.unavailable", "ingestion_run", run_id,
                  {"platform": platform, "capability": capability.value, "status": res.status.value, "reason": reason})
        return {"run_id": run_id, "status": "unavailable", "access_status": res.status.value, "reason": reason,
                "platform": platform, "capability": capability.value}
    mapper = RECORD_MAPPERS.get(dataset)
    rows = [mapper({**r, "platform": platform}, params) if mapper else {**r, "platform": platform} for r in res.records]
    out = ingest_rows(engine, rows, dataset=dataset,
                      origin=DataOrigin.LIVE, actor=actor, source="connector", platform=platform, settings=s)
    with engine.begin() as conn:
        conn.execute(update(ingestion_runs).where(ingestion_runs.c.run_id == out["run_id"]).values(
            access_status=res.status.value,
            retry_count=sum(max(0, r.get("attempts", 1) - 1) for r in res.raw)))
    return {**out, "access_status": res.status.value, "platform": platform, "capability": capability.value}


def collect_all(engine: Engine, capability: Capability, *, actor: str, platforms=None,
                settings: Settings | None = None) -> list[dict]:
    """Every platform independently: one platform's failure is recorded and the others continue."""
    s = settings or load_settings()
    out = []
    for p in platforms or s.platforms:
        try:
            out.append(collect(engine, p, capability, actor=actor, settings=s))
        except Exception as e:      # isolate the platform; keep the error visible
            log.exception("collection failed for %s", p)
            out.append({"platform": p, "capability": capability.value, "status": "failed",
                        "access_status": AccessStatus.ERROR.value, "reason": f"{type(e).__name__}: {e}"})
    return out
