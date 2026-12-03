"""The single V2 schema source (SQLAlchemy Core). Alembic migrations are generated from `metadata`.

SQLite is the default (`data/runtime/v2.db`) so local Windows runs need nothing extra;
set DATABASE_URL=postgresql+psycopg://... for PostgreSQL. All timestamps are stored in UTC.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

from sqlalchemy import (JSON, Boolean, Column, Date, DateTime, Float, ForeignKey, Index, Integer, MetaData, String,
                        Table, Text, UniqueConstraint, create_engine, event)
from sqlalchemy.engine import Engine

from app.config import ROOT, load_settings

metadata = MetaData(naming_convention={
    "ix": "ix_%(column_0_label)s", "uq": "uq_%(table_name)s_%(column_0_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s", "pk": "pk_%(table_name)s"})

TS = DateTime(timezone=True)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def as_utc(dt: datetime | None) -> datetime | None:
    """SQLite returns naive datetimes; everything is stored as UTC, so attach UTC on read."""
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


# ------------------------------------------------------------------ data collection
ingestion_runs = Table(
    "ingestion_runs", metadata,
    Column("run_id", String(40), primary_key=True),
    Column("source", String(40), nullable=False),          # connector | file_import
    Column("platform", String(20)),
    Column("dataset", String(40), nullable=False),
    Column("origin", String(12), nullable=False),          # LIVE | IMPORTED | SIMULATED
    Column("status", String(20), nullable=False),          # running | ok | partial | failed | unavailable
    Column("triggered_by", String(200)),
    Column("started_at", TS, nullable=False),
    Column("finished_at", TS),
    Column("records_fetched", Integer, nullable=False, default=0),
    Column("records_valid", Integer, nullable=False, default=0),
    Column("records_rejected", Integer, nullable=False, default=0),
    Column("error_count", Integer, nullable=False, default=0),
    Column("retry_count", Integer, nullable=False, default=0),
    Column("access_status", String(30)),
    Column("detail", JSON),
    Column("content_sha256", String(64)),
    Index("ix_ingestion_runs_started", "started_at"),
)

raw_records = Table(
    "raw_records", metadata,
    Column("raw_id", Integer, primary_key=True, autoincrement=True),
    Column("run_id", String(40), ForeignKey("ingestion_runs.run_id", ondelete="CASCADE"), nullable=False),
    Column("row_number", Integer),
    Column("payload", JSON, nullable=False),               # exactly as received, before any change
    Column("received_at", TS, nullable=False),
    Index("ix_raw_records_run", "run_id"),
)

quarantined_records = Table(
    "quarantined_records", metadata,
    Column("quarantine_id", Integer, primary_key=True, autoincrement=True),
    Column("run_id", String(40), ForeignKey("ingestion_runs.run_id", ondelete="CASCADE"), nullable=False),
    Column("raw_id", Integer, ForeignKey("raw_records.raw_id", ondelete="CASCADE")),
    Column("dataset", String(40), nullable=False),
    Column("issues", JSON, nullable=False),                # [{field, code, message}]
    Column("created_at", TS, nullable=False),
    Index("ix_quarantine_run", "run_id"),
)

# ------------------------------------------------------------------ market observations & promotions
product_observations = Table(
    "product_observations", metadata,
    Column("observation_id", Integer, primary_key=True, autoincrement=True),
    Column("run_id", String(40), ForeignKey("ingestion_runs.run_id"), nullable=False),
    Column("raw_id", Integer, ForeignKey("raw_records.raw_id")),
    Column("platform", String(20), nullable=False),
    Column("platform_product_id", String(80), nullable=False),
    Column("product_id", String(40)),                       # internal catalogue id (null = unmatched)
    Column("title", Text),
    Column("list_price", Float),                            # null = not shown, never 0
    Column("sale_price", Float, nullable=False),
    Column("discount_pct", Float),                          # derived; null when list price unknown
    Column("availability", String(20)),
    Column("observed_at", TS, nullable=False),
    Column("source_url", Text),
    Column("origin", String(12), nullable=False),
    UniqueConstraint("platform", "platform_product_id", "observed_at", name="uq_observation_natural"),
    Index("ix_obs_offer_time", "platform", "platform_product_id", "observed_at"),
)

discount_policies = Table(
    "discount_policies", metadata,
    Column("policy_id", String(40), primary_key=True),
    Column("platform", String(20), nullable=False),        # platform or "*"
    Column("product_id", String(40), nullable=False),      # internal product id or "*"
    Column("max_discount", Float, nullable=False),
    Column("valid_from", Date, nullable=False),
    Column("valid_to", Date, nullable=False),
    Column("priority", Integer, nullable=False, default=0),
    Column("run_id", String(40), ForeignKey("ingestion_runs.run_id")),
    Column("origin", String(12), nullable=False),
)

promotions = Table(
    "promotions", metadata,
    Column("promotion_id", Integer, primary_key=True, autoincrement=True),
    Column("platform", String(20), nullable=False),
    Column("platform_product_id", String(80), nullable=False),
    Column("product_id", String(40)),
    Column("status", String(12), nullable=False),           # ACTIVE | ENDED
    Column("original_price", Float),
    Column("displayed_price", Float, nullable=False),
    Column("discount_amount", Float),
    Column("discount_pct", Float),
    Column("first_seen_at", TS, nullable=False),
    Column("last_seen_at", TS, nullable=False),
    Column("ended_at", TS),
    Column("last_observation_id", Integer, ForeignKey("product_observations.observation_id")),
    Column("origin", String(12), nullable=False),
    Index("ix_promotions_offer", "platform", "platform_product_id", "status"),
)

promotion_events = Table(
    "promotion_events", metadata,
    Column("event_id", Integer, primary_key=True, autoincrement=True),
    Column("promotion_id", Integer, ForeignKey("promotions.promotion_id", ondelete="CASCADE"), nullable=False),
    Column("event_type", String(30), nullable=False),       # STARTED | DISCOUNT_CHANGED | ENDED | SUSPICIOUS_PRICE
    Column("at", TS, nullable=False),
    Column("old_value", Float),
    Column("new_value", Float),
    Column("observation_id", Integer, ForeignKey("product_observations.observation_id")),
    UniqueConstraint("promotion_id", "event_type", "observation_id", name="uq_promotion_event"),
)

keyword_rankings = Table(
    "keyword_rankings", metadata,
    Column("ranking_id", Integer, primary_key=True, autoincrement=True),
    Column("run_id", String(40), ForeignKey("ingestion_runs.run_id"), nullable=False),
    Column("raw_id", Integer, ForeignKey("raw_records.raw_id")),
    Column("platform", String(20), nullable=False),
    Column("keyword", String(200), nullable=False),          # the search word, as typed
    Column("platform_product_id", String(80), nullable=False),
    Column("product_id", String(40)),                       # internal catalogue id (null = unmatched)
    Column("title", Text),
    Column("brand", String(120)),
    Column("rank", Integer, nullable=False),                # position the shop served, 1 = first
    Column("is_sponsored", Boolean, nullable=False, default=False),
    Column("observed_at", TS, nullable=False),
    Column("source_url", Text),
    Column("origin", String(12), nullable=False),
    UniqueConstraint("platform", "keyword", "platform_product_id", "observed_at", name="uq_keyword_ranking_natural"),
    Index("ix_kw_lookup", "platform", "keyword", "observed_at"),
)

media_placements = Table(
    "media_placements", metadata,
    Column("placement_id", Integer, primary_key=True, autoincrement=True),
    Column("run_id", String(40), ForeignKey("ingestion_runs.run_id"), nullable=False),
    Column("raw_id", Integer, ForeignKey("raw_records.raw_id")),
    Column("platform", String(20), nullable=False),
    Column("placement_type", String(20), nullable=False),    # slider_a/b/c | carousel | store_banner | keyword | other
    Column("page", String(120)),                             # home, a category or store slug
    Column("position", Integer),                             # place inside the slot, 1 = first; null = not known
    Column("advertiser", String(120)),                       # brand whose banner it is; null = not read
    Column("title", Text),                                   # banner text
    Column("target_url", Text),
    Column("image_url", Text),
    Column("evidence_uri", Text),                            # screenshot / saved file that shows it
    Column("observed_at", TS, nullable=False),
    Column("origin", String(12), nullable=False),
    Index("ix_placements_lookup", "platform", "observed_at"),
)

# ------------------------------------------------------------------ performance
media_performance_daily = Table(
    "media_performance_daily", metadata,
    Column("perf_id", Integer, primary_key=True, autoincrement=True),
    Column("run_id", String(40), ForeignKey("ingestion_runs.run_id"), nullable=False),
    Column("platform", String(20), nullable=False),
    Column("campaign_id", String(80), nullable=False),
    Column("date", Date, nullable=False),
    Column("spend", Float, nullable=False),
    Column("impressions", Integer),                         # null = not reported (different from 0)
    Column("clicks", Integer),
    Column("attributed_orders", Integer),
    Column("attributed_revenue", Float),
    Column("attribution_method", String(30), nullable=False),
    Column("gross_margin", Float),
    Column("is_estimated", Boolean, nullable=False, default=False),
    Column("origin", String(12), nullable=False),
    UniqueConstraint("platform", "campaign_id", "date", name="uq_media_perf_day"),
)

# ------------------------------------------------------------------ budget, agents, governance
budget_optimization_runs = Table(
    "budget_optimization_runs", metadata,
    Column("opt_id", String(40), primary_key=True),
    Column("created_at", TS, nullable=False),
    Column("created_by", String(200), nullable=False),
    Column("total_budget", Float, nullable=False),
    Column("status", String(30), nullable=False),           # OPTIMAL | INSUFFICIENT_DATA | INFEASIBLE
    Column("origin", String(12), nullable=False),
    Column("inputs", JSON, nullable=False),
    Column("result", JSON, nullable=False),
)

# one row per run of the daily web scraping (app.connectors.daily_all): what each part collected, what went
# wrong, what was retried, and what the market agent proposed. The agent and the panel read this, never the files.
scrape_runs = Table(
    "scrape_runs", metadata,
    Column("run_id", String(40), primary_key=True),
    Column("day", String(10), nullable=False),
    Column("trigger", String(40), nullable=False),          # schedule | manual | test
    Column("started_at", TS, nullable=False),
    Column("finished_at", TS),
    Column("status", String(12), nullable=False),           # ok | partial | failed
    Column("steps", JSON, nullable=False),                  # [{step, ok, error, seconds}]
    Column("outcomes", JSON, nullable=False),               # [{part, platform, status, error, rows, keywords}]
    Column("issues", JSON, nullable=False),                 # app.intelligence.run_health issues, with their resolution
    Column("counts", JSON, nullable=False),                 # {"part:platform": rows} for the next run's volume check
    Column("agent", JSON),                                  # the market agent's summary for this run
    Index("ix_scrape_runs_started", "started_at"),
)

recommendations = Table(
    "recommendations", metadata,
    Column("recommendation_id", String(40), primary_key=True),
    Column("agent", String(40), nullable=False),
    Column("entity_type", String(40), nullable=False),
    Column("entity_id", String(120), nullable=False),
    Column("finding", Text, nullable=False),
    Column("severity", String(10), nullable=False),         # low | medium | high
    Column("priority", Float, nullable=False),
    Column("evidence", JSON, nullable=False),
    Column("source", String(200), nullable=False),
    Column("confidence", Float, nullable=False),
    Column("data_freshness", String(40), nullable=False),
    Column("suggested_action", Text, nullable=False),
    Column("expected_impact", Text),
    Column("risk", Text),
    Column("origin", String(12), nullable=False),
    Column("created_at", TS, nullable=False),
    Column("approval_status", String(20), nullable=False),  # PENDING | APPROVED | EDITED | REJECTED | SUPERSEDED
    Column("decided_by", String(200)),
    Column("decided_at", TS),
    Column("final_action", Text),
    Column("decision_note", Text),
    Column("dedup_key", String(200), nullable=False),
    UniqueConstraint("dedup_key", name="uq_recommendation_dedup"),
    Index("ix_reco_status", "approval_status"),
)

audit_events = Table(
    "audit_events", metadata,
    Column("audit_id", Integer, primary_key=True, autoincrement=True),
    Column("at", TS, nullable=False),
    Column("actor", String(200), nullable=False),
    Column("action", String(60), nullable=False),
    Column("entity_type", String(40)),
    Column("entity_id", String(120)),
    Column("detail", JSON),
    Index("ix_audit_at", "at"),
)


# ------------------------------------------------------------------ engine
def _sqlite_fk(dbapi_conn, _record):
    cur = dbapi_conn.cursor()
    cur.execute("PRAGMA foreign_keys=ON")
    cur.close()


def make_engine(url: str) -> Engine:
    if url.startswith("sqlite"):
        if url.startswith("sqlite:///") and ":memory:" not in url:
            Path(url.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
        eng = create_engine(url, connect_args={"check_same_thread": False}, future=True)
        event.listen(eng, "connect", _sqlite_fk)
        return eng
    return create_engine(url, pool_pre_ping=True, future=True)


def migrate(engine: Engine) -> None:
    """Bring the schema to the latest Alembic revision."""
    from alembic import command
    from alembic.config import Config
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    with engine.begin() as conn:
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, "head")


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    eng = make_engine(load_settings().database_url)
    migrate(eng)
    return eng


def dumps(x) -> str:
    return json.dumps(x, ensure_ascii=False, default=str)
