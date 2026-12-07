"""/api/v2 routes. Thin: validate input (Pydantic / Query), call a service, map errors to HTTP codes.

Authentication is enforced by api.auth.AuthGate for every /api/* path; the decision maker of every
approval is taken from the server-side session (`request.state.user`), never from the request body.
"""

from __future__ import annotations

import json
import threading
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi import Path as Path_
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.engine import Engine

from api import auth
from app.agents import recommendations as reco
from app.agents.agents import BudgetAgent, MediaPlanAgent, orchestrate
from app.analytics.kpi import media_kpis
from app.config import PLATFORMS, DataOrigin, load_settings
from app.connectors.base import Capability
from app.connectors import digikala_public as dk
from app.connectors.platforms import all_connectors, get_connector
from app.db import as_utc, budget_optimization_runs, get_engine, ingestion_runs, quarantined_records, raw_records, utcnow
from app.governance import audit, list_audit
from app.ingestion.datasets import DATASETS
from app.ingestion.readers import ALLOWED, UnsupportedFile
from app.ingestion.runner import collect as collect_one, collect_all, import_file
from app.intelligence import promotions as promo
from app.intelligence import keyword_store as kw_store
from app.intelligence import placement_store as pl_store
from app.media import model as media
from app import sample_data
from app.optimization.budget import SCENARIOS, compare
from app.optimization.inputs import lines_from_history

router = APIRouter(prefix="/api/v2", tags=["v2"])


def engine() -> Engine:          # overridden in tests
    return get_engine()


def actor(request: Request) -> str:
    return auth.actor_label(request.state.user)


Page = Query(50, ge=1, le=200)
Offset = Query(0, ge=0)


# ------------------------------------------------------------------ connectors & ingestion
@router.get("/connectors")
def connectors():
    """Connection status and per-capability access status of the three platforms (nothing is fetched)."""
    return [c.health_check() for c in all_connectors()]


class CollectIn(BaseModel):
    capability: Capability
    platforms: list[Literal["digikala", "snappmarket", "okala"]] | None = None


@router.post("/ingestion/collect")
def collect(body: CollectIn, request: Request, eng: Engine = Depends(engine)):
    """Run one capability on each platform independently; unavailable ones are recorded, not faked."""
    return collect_all(eng, body.capability, actor=actor(request), platforms=body.platforms)


# ------------------------------------------------------------------ Digikala public catalogue
# Any search text, category or product id (not only Active). OFF unless DIGIKALA_PUBLIC_COLLECTION_ENABLED=true
# and DIGIKALA_PUBLIC_BASE_URL are set; then every call goes through the polite HTTP client.
_dk_lock = threading.Lock()                 # one Digikala request sequence at a time (keeps the interval honest)
_dk_cache: dict = {}


def digikala_connector():                   # overridden in tests
    s = load_settings()
    ps = s.platforms["digikala"]
    key = (ps.public_collection_enabled, ps.public_base_url)
    with _dk_lock:
        if key not in _dk_cache:            # reuse the client: robots.txt cache + per-host interval survive
            _dk_cache.clear()
            _dk_cache[key] = get_connector("digikala", s)
        return _dk_cache[key]


def _dk_fetch(con, cap: Capability, params: dict):
    try:
        with _dk_lock:
            return con.fetch(cap, **params)
    except ValueError as e:
        raise HTTPException(422, str(e))


def _dk_out(res, query: dict) -> dict:
    first = res.records[0] if res.records else {}
    return {"platform": "digikala", "capability": res.capability.value, "status": res.status.value,
            "reason": res.reason, "method": res.method, "request_id": res.request_id,
            "fetched_at": res.fetched_at.isoformat(), "query": query, "count": len(res.records),
            "pager": {"total_pages": first.get("total_pages"), "total_items": first.get("total_items")}
            if "total_pages" in first else None,
            "price_unit": "toman", "items": res.records}


def _dk_audit(eng: Engine, request: Request, action: str, res, query: dict) -> None:
    with eng.begin() as c:
        audit(c, actor(request), action, "digikala", res.request_id,
              {"query": query, "status": res.status.value, "count": len(res.records)})


@router.get("/digikala/status")
def digikala_status(con=Depends(digikala_connector)):
    """Is public collection enabled, and what each public capability would do right now (fetches nothing)."""
    h = con.health_check()
    caps = {c["capability"]: c for c in h["capabilities"]}
    return {"enabled": con.settings.public_collection_enabled, "base_url": con.settings.public_base_url,
            "connected": h["connected"],
            "capabilities": {k.value: {"status": caps[k.value]["status"], "reason": caps[k.value]["reason"]}
                             for k in dk.PARSER_BY_CAPABILITY}}


@router.get("/digikala/search")
def digikala_search(request: Request, q: str | None = Query(None, max_length=100),
                    category: str | None = Query(None, max_length=100),
                    page: int = Query(1, ge=1, le=500), pages: int = Query(1, ge=1, le=dk.MAX_PAGES),
                    con=Depends(digikala_connector), eng: Engine = Depends(engine)):
    """Search text (`q`) or a category slug (`category`, e.g. category-shampoo). Nothing is stored."""
    query = {k: v for k, v in {"q": q, "category": category, "page": page, "pages": pages}.items() if v}
    res = _dk_fetch(con, Capability.SEARCH_RESULTS, query)
    _dk_audit(eng, request, "digikala.search", res, query)
    return _dk_out(res, query)


@router.get("/digikala/products/{product_id}")
def digikala_product(product_id: str, request: Request, con=Depends(digikala_connector),
                     eng: Engine = Depends(engine)):
    """One product page by id (123456 or dkp-123456). Nothing is stored."""
    query = {"product_id": product_id}
    res = _dk_fetch(con, Capability.PRODUCTS, query)
    _dk_audit(eng, request, "digikala.product", res, query)
    if res.status.value == "AVAILABLE" and not res.records:
        raise HTTPException(404, "product not found")
    out = _dk_out(res, query)
    out["item"] = res.records[0] if res.records else None
    return out


class DigikalaCollectIn(BaseModel):
    capability: Literal["products", "prices", "availability", "promotions"] = "prices"
    q: str | None = Field(None, max_length=100)
    category: str | None = Field(None, max_length=100)
    product_ids: list[str] | None = Field(None, max_length=dk.MAX_PRODUCT_IDS)
    page: int = Field(1, ge=1, le=500)
    pages: int = Field(1, ge=1, le=dk.MAX_PAGES)


@router.post("/digikala/collect")
def digikala_collect(body: DigikalaCollectIn, request: Request, con=Depends(digikala_connector),
                     eng: Engine = Depends(engine)):
    """Collect and STORE observations (origin LIVE) through the normal ingestion pipeline: validation,
    quarantine, de-duplication, promotion detection and audit. Changes nothing on Digikala."""
    params = body.model_dump(exclude_none=True, exclude={"capability"})
    try:
        with _dk_lock:
            return collect_one(eng, "digikala", Capability(body.capability), actor=actor(request),
                               connector=con, **params)
    except ValueError as e:
        raise HTTPException(422, str(e))


DatasetName = Literal["product_observations", "media_performance", "discount_policies", "keyword_rankings",
                      "media_placements"]          # must equal the keys of DATASETS (a test checks it)


@router.post("/ingestion/import")
async def import_(request: Request, file: UploadFile = File(...),
                  dataset: DatasetName = Form(...),
                  origin: Literal["IMPORTED", "SIMULATED"] = Form(...),
                  platform: Literal["digikala", "snappmarket", "okala"] | None = Form(None),
                  eng: Engine = Depends(engine)):
    s = load_settings()
    name = file.filename or ""
    if not name.lower().endswith(ALLOWED):
        raise HTTPException(415, f"allowed file types: {', '.join(ALLOWED)}")
    content = await file.read(s.upload_max_bytes + 1)
    if len(content) > s.upload_max_bytes:
        raise HTTPException(413, f"file larger than {s.upload_max_bytes // (1024 * 1024)} MB")
    try:
        return import_file(eng, content, name, dataset=dataset, origin=DataOrigin(origin), actor=actor(request),
                           platform=platform, settings=s)
    except UnsupportedFile as e:
        raise HTTPException(415, str(e))


@router.get("/ingestion/datasets")
def datasets():
    return {"datasets": list(DATASETS), "file_types": list(ALLOWED), "origins": ["IMPORTED", "SIMULATED"]}


@router.get("/ingestion/runs")
def runs(limit: int = Page, offset: int = Offset, platform: str | None = None, status: str | None = None,
         eng: Engine = Depends(engine)):
    q = select(ingestion_runs).order_by(ingestion_runs.c.started_at.desc())
    if platform:
        q = q.where(ingestion_runs.c.platform == platform)
    if status:
        q = q.where(ingestion_runs.c.status == status)
    with eng.connect() as c:
        rows = [dict(r) for r in c.execute(q).mappings()]
    for r in rows:
        r["started_at"], r["finished_at"] = as_utc(r["started_at"]), as_utc(r["finished_at"])
    return {"total": len(rows), "items": rows[offset:offset + limit]}


@router.get("/data-quality/quarantine")
def quarantine(run_id: str | None = None, limit: int = Page, offset: int = Offset, eng: Engine = Depends(engine)):
    q = (select(quarantined_records, raw_records.c.payload, raw_records.c.row_number)
         .join(raw_records, raw_records.c.raw_id == quarantined_records.c.raw_id)
         .order_by(quarantined_records.c.quarantine_id.desc()))
    if run_id:
        q = q.where(quarantined_records.c.run_id == run_id)
    with eng.connect() as c:
        rows = [dict(r) for r in c.execute(q).mappings()]
    return {"total": len(rows), "items": rows[offset:offset + limit]}


# ------------------------------------------------------------------ sample data (SIMULATED, from the bootcamp workbook)
@router.get("/sample/status")
def sample_status(eng: Engine = Depends(engine)):
    """Row counts of the V2 tables, so a page can offer to load the sample when they are empty."""
    return sample_data.status(eng)


_sample_lock = threading.Lock()


@router.post("/sample/load")
def sample_load(request: Request, eng: Engine = Depends(engine)):
    """Load the bootcamp sample workbook (SIMULATED) into the V2 tables. Idempotent."""
    if not _sample_lock.acquire(blocking=False):
        raise HTTPException(409, "the sample is already being loaded")
    try:
        st = sample_data.status(eng)
        if st["product_observations"]:
            return {"loaded": False, "reason": "already loaded", "status": st}
        out = sample_data.load(eng, actor(request))
        return {"loaded": True, **out}
    finally:
        _sample_lock.release()


# ------------------------------------------------------------------ real market snapshots (outside the graded demo)
@router.get("/market/snapshots")
def market_snapshots():
    """Dated public-market snapshots saved by `python -m app.connectors.market_snapshot` (read-only)."""
    from app.connectors import market_snapshot as ms
    out = []
    for d in sorted(ms.SNAP_DIR.glob("????-??-??"), reverse=True):
        f = d / "summary.json"
        if f.exists():
            doc = json.loads(f.read_text(encoding="utf-8"))
            out.append({"date": d.name, "source": doc.get("source"), "checks": len(doc.get("checks", []))})
    return out


@router.get("/market/snapshots/{day}")
def market_snapshot(day: str = Path_(..., pattern=r"^\d{4}-\d{2}-\d{2}$")):
    from app.connectors import market_snapshot as ms
    f = ms.SNAP_DIR / day / "summary.json"
    if not f.exists():
        raise HTTPException(404, "no snapshot for that date")
    return json.loads(f.read_text(encoding="utf-8"))


@router.get("/market/brands")
def market_brand_days():
    """Days with a brand collection (python -m app.connectors.daily_collect run), newest first."""
    from app.intelligence import brand_report as br
    return br.days()


@router.get("/market/brands/{day}")
def market_brand_report(day: str = Path_(..., pattern=r"^\d{4}-\d{2}-\d{2}$")):
    """Manager report: Active against the other brands on each platform (read-only, public data)."""
    from app.intelligence import brand_report as br
    try:
        return br.report(day)
    except FileNotFoundError:
        raise HTTPException(404, "no brand collection for that date")


@router.get("/market/ads")
def market_ad_days():
    """Days with banner or search-rank files (python -m app.connectors.daily_all), newest first."""
    from app.intelligence import daily_compare as dc
    return dc.days()


@router.get("/market/ads/{day}")
def market_ad_report(day: str = Path_(..., pattern=r"^\d{4}-\d{2}-\d{2}$")):
    """Banners, sponsored places and search ranks of every brand, compared with the day before (read-only)."""
    from app.intelligence import daily_compare as dc
    try:
        rep = dc.report(day)
    except FileNotFoundError:
        raise HTTPException(404, "no banner or keyword collection for that date")
    run = dc.SNAP_DIR / day / "run.json"
    rep["run"] = json.loads(run.read_text(encoding="utf-8")) if run.exists() else None
    return rep


def _slim_run(r: dict) -> dict:
    issues = r.get("issues") or []
    return {"run_id": r["run_id"], "day": r["day"], "trigger": r["trigger"], "started_at": r["started_at"],
            "finished_at": r["finished_at"], "status": r["status"], "steps": r.get("steps") or [],
            "issues_open": sum(1 for i in issues if not i.get("resolved")),
            "issues_fixed": sum(1 for i in issues if i.get("resolved")),
            "created": len((run_store_brief(r, "market") or {}).get("created") or []),
            "created_brand": len((run_store_brief(r, "brand") or {}).get("created") or [])}


def run_store_brief(r: dict, name: str) -> dict | None:
    from app.intelligence import run_store
    return run_store.brief(r, name)


@router.get("/market/agent")
def market_agent_state(eng: Engine = Depends(engine)):
    """The market agent's latest brief, the market items waiting for a decision, the runs of the daily web scraping
    and whether the schedule is keeping up (NO_FRESH_RUN). Read-only."""
    from datetime import datetime, timezone

    from app.intelligence import run_health as rh
    from app.intelligence import run_store
    with eng.connect() as c:
        runs = run_store.latest(c, 20)
        last_ok = run_store.last_ok_at(c)
        pending = reco.list_recommendations(c, status="PENDING", agent="market", limit=200)["items"]
        decided = [r for s in ("APPROVED", "EDITED", "REJECTED")
                   for r in reco.list_recommendations(c, status=s, agent="market", limit=20)["items"]]
    decided.sort(key=lambda r: r["decided_at"] or r["created_at"], reverse=True)
    latest = runs[0] if runs else None
    stale = rh.stale(last_ok, datetime.now(timezone.utc))
    brief = next((b for b in (run_store.brief(r, "market") for r in runs) if b), None)   # a run going now has none yet
    if latest:
        latest = {k: v for k, v in latest.items() if k != "agent"}
    return {"brief": brief, "latest_run": latest, "runs": [_slim_run(r) for r in runs],
            "pending": pending, "decided": decided[:20], "stale": stale,
            "last_ok_at": last_ok}


@router.post("/market/agent/run")
def market_agent_rerun(request: Request, eng: Engine = Depends(engine)):
    """Let the market agent look again at the latest run (no scraping): e.g. after a decision or a fixed file."""
    from app.agents import market_agent
    from app.intelligence import daily_compare as dc
    from app.intelligence import run_store
    with eng.begin() as c:
        runs = run_store.latest(c, 1)
        if not runs:
            raise HTTPException(404, "no run of the daily web scraping yet")
        run = runs[0]
        try:
            report = dc.report(run["day"])
        except FileNotFoundError:
            report = {"date": run["day"], "banners": {}, "keywords": {}, "insights": [], "kpi": None}
        brief = json.loads(market_agent.dumps(market_agent.run(c, report, {**run, "date": run["day"]})))
        run_store.set_agent(c, run["run_id"], brief, "market")
        audit(c, actor(request), "market_agent.run", "scrape_run", run["run_id"],
              {"created": len(brief["created"]), "suppressed": len(brief["suppressed"])})
    return brief


@router.get("/market/collect")
def market_collect_state():
    """Collecting: the run going now, a request from the panel, whether the collector service is alive, the time
    slots and what the collector will do next and why (app.connectors.collector)."""
    from app.connectors import collector as col
    return col.state()


@router.post("/market/collect")
def market_collect_now(request: Request, eng: Engine = Depends(engine)):
    """Collect now (the panel button). With the collector service alive (Docker) the request is left for it and the
    run starts within a minute; without it the backend starts the run itself in the background. 409 while a run
    is going."""
    import subprocess
    import sys

    from app.connectors import collector as col
    from app.connectors import daily_all as da
    if da.lock_alive():
        raise HTTPException(409, "a run of the daily web scraping is going now")
    who = actor(request)
    beat = col.heartbeat()
    if col.pending_request():
        how = "collector"
    elif beat and beat.get("alive"):
        col.request(who)
        how = "collector"
    else:
        flags = {"start_new_session": True} if sys.platform != "win32" else \
            {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS}
        subprocess.Popen([sys.executable, "-m", "app.connectors.daily_all", "--trigger", "panel"], cwd=str(da.ROOT),
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **flags)
        how = "backend"
    with eng.begin() as c:
        audit(c, who, "collect.request", "scrape_run", None, {"how": how})
    return {"requested": True, "how": how, "state": col.state()}


@router.get("/market/brand-agent")
def brand_agent_state(eng: Engine = Depends(engine)):
    """The brand agent's latest brief (every gap against the rivals with cause and action, strengths, scorecard,
    plan, Okala stores), the brand items waiting for a decision and the latest decisions. Read-only."""
    from datetime import datetime, timezone

    from app.intelligence import brand_report as br
    from app.intelligence import run_health as rh
    from app.intelligence import run_store
    with eng.connect() as c:
        runs = run_store.latest(c, 20)
        last_ok = run_store.last_ok_at(c)
        pending = reco.list_recommendations(c, status="PENDING", agent="brand", limit=200)["items"]
        decided = [r for s in ("APPROVED", "EDITED", "REJECTED")
                   for r in reco.list_recommendations(c, status=s, agent="brand", limit=20)["items"]]
    decided.sort(key=lambda r: r["decided_at"] or r["created_at"], reverse=True)
    run = next((r for r in runs if run_store.brief(r, "brand")), None)
    brief = run_store.brief(run, "brand")
    if brief is None:                                  # no run in the database yet: the file of the newest day, if any
        for d in br.days():
            f = br.SNAP_DIR / d / "brand_brief.json"
            if f.exists():
                brief = json.loads(f.read_text(encoding="utf-8"))
                break
    days = br.days()
    return {"brief": brief, "run": _slim_run(run) if run else None, "pending": pending, "decided": decided[:20],
            "stale": rh.stale(last_ok, datetime.now(timezone.utc)) if runs else None,
            "newest_day": days[0] if days else None}


@router.post("/market/brand-agent/run")
def brand_agent_rerun(request: Request, eng: Engine = Depends(engine)):
    """Let the brand agent look again (no scraping) at the newest day with brand files; the brief goes on that day's
    latest run, if there is one, and into market_checks/<day>/brand_brief.json."""
    from app.agents import brand_agent, market_agent
    from app.intelligence import brand_report as br
    from app.intelligence import run_store
    days = br.days()
    if not days:
        raise HTTPException(404, "no brand collection yet")
    day = days[0]
    rep = br.report(day)
    with eng.begin() as c:
        run = next((r for r in run_store.latest(c, 20) if r["day"] == day), None)
        brief = json.loads(market_agent.dumps(brand_agent.run(c, rep, run)))
        if run:
            run_store.set_agent(c, run["run_id"], brief, "brand")
        audit(c, actor(request), "brand_agent.run", "brand_day", day,
              {"created": len(brief["created"]), "suppressed": len(brief["suppressed"])})
    (br.SNAP_DIR / day / "brand_brief.json").write_text(market_agent.dumps(brief), encoding="utf-8")
    return brief


# ------------------------------------------------------------------ promotions
@router.get("/promotions")
def promotions_(platform: str | None = None, status: Literal["ACTIVE", "ENDED"] | None = None,
                product_id: str | None = None, breach_only: bool = False, sort: str = "-last_seen_at",
                limit: int = Page, offset: int = Offset, eng: Engine = Depends(engine)):
    with eng.connect() as c:
        return promo.list_promotions(c, load_settings(), platform=platform, status=status, product_id=product_id,
                                     breach_only=breach_only, sort=sort, limit=limit, offset=offset)


@router.get("/promotions/{promotion_id}/history")
def promotion_history(promotion_id: int, eng: Engine = Depends(engine)):
    with eng.connect() as c:
        try:
            return promo.history(c, promotion_id)
        except KeyError:
            raise HTTPException(404, "promotion not found")


@router.get("/products/{product_id}/cross-platform")
def cross_platform(product_id: str, eng: Engine = Depends(engine)):
    with eng.connect() as c:
        return promo.cross_platform(c, product_id)


# ------------------------------------------------------------------ keyword rankings
def _check_platform(platform: str | None) -> None:
    if platform is not None and platform not in PLATFORMS:
        raise HTTPException(422, f"platform must be one of {', '.join(PLATFORMS)}")


@router.get("/keywords")
def keywords(platform: str | None = None, keyword: str | None = Query(None, max_length=200),
             eng: Engine = Depends(engine)):
    """Latest look at every (shop, search word): the brand's best rank, who leads, and what changed since the look before."""
    _check_platform(platform)
    with eng.connect() as c:
        items = kw_store.overview(c, platform=platform, keyword=keyword)
    return {"total": len(items), "items": items,
            "note": "Ranks are positions the shop served for that search at that time and place; a change is a lead to check, not proof."}


@router.get("/keywords/history")
def keyword_history(platform: str, keyword: str = Query(..., max_length=200), limit: int = Query(50, ge=1, le=200),
                    eng: Engine = Depends(engine)):
    _check_platform(platform)
    with eng.connect() as c:
        items = kw_store.history(c, platform, keyword, max_snapshots=limit)
    if not items:
        raise HTTPException(404, "no ranking recorded for that shop and search word")
    return {"platform": platform, "keyword": keyword, "items": items}


# ------------------------------------------------------------------ observed media placements
@router.get("/placements")
def placements(platform: str | None = None, eng: Engine = Depends(engine)):
    """Latest look at each shop's slots: the brand's share per placement type and what changed since the look before."""
    _check_platform(platform)
    with eng.connect() as c:
        items = pl_store.overview(c, platform=platform)
    return {"total": len(items), "items": items,
            "note": "What was seen in the shops' slots, typed in or imported; it says nothing about what was bought or paid."}


@router.get("/placements/history")
def placements_history(platform: str, limit: int = Query(50, ge=1, le=200), eng: Engine = Depends(engine)):
    _check_platform(platform)
    with eng.connect() as c:
        items = pl_store.history(c, platform, max_looks=limit)
    if not items:
        raise HTTPException(404, "no placement recorded for that shop")
    return {"platform": platform, "items": items}


# ------------------------------------------------------------------ analytics
@router.get("/analytics/media-kpis")
def kpis(group_by: Literal["platform", "campaign", "total"] = "platform", platform: str | None = None,
         date_from: date | None = None, date_to: date | None = None, eng: Engine = Depends(engine)):
    with eng.connect() as c:
        return media_kpis(c, group_by=group_by, platform=platform, date_from=date_from, date_to=date_to)


# ------------------------------------------------------------------ budget optimisation
class LineOverride(BaseModel):
    min_spend: float | None = Field(None, ge=0)
    max_spend: float | None = Field(None, ge=0)
    committed: float | None = Field(None, ge=0)
    capacity: float | None = Field(None, ge=0)
    gross_margin: float | None = Field(None, gt=0, le=1)
    inventory_available: bool | None = None


class OptimizeIn(BaseModel):
    total_budget: float = Field(..., ge=0)
    level: Literal["platform", "campaign"] = "platform"
    scenario: Literal["conservative", "balanced", "aggressive"] = "balanced"
    date_from: date | None = None
    date_to: date | None = None
    include_platforms: list[Literal["digikala", "snappmarket", "okala"]] = list(PLATFORMS)
    overrides: dict[str, LineOverride] = {}


@router.post("/budgets/optimize")
def optimize_(body: OptimizeIn, request: Request, eng: Engine = Depends(engine)):
    """Draft allocation for all three scenarios; the chosen one becomes a PENDING recommendation."""
    import uuid
    who = actor(request)
    ov = {k: v.model_dump(exclude_none=True) for k, v in body.overrides.items()}
    with eng.begin() as c:
        lines = lines_from_history(c, level=body.level, date_from=body.date_from, date_to=body.date_to, overrides=ov,
                                   platforms=body.include_platforms)
        scenarios = compare(lines, body.total_budget)
        chosen = scenarios[body.scenario]
        opt_id = "OPT-" + uuid.uuid4().hex[:10]
        c.execute(budget_optimization_runs.insert().values(
            opt_id=opt_id, created_at=utcnow(), created_by=who, total_budget=body.total_budget, status=chosen["status"],
            origin=chosen["origin"], inputs={"request": body.model_dump(mode="json"),
                                             "lines": [vars(x) for x in lines]},
            result={"chosen": chosen, "scenarios": scenarios}))
        audit(c, who, "budget.optimize", "budget_run", opt_id, {"total": body.total_budget, "status": chosen["status"]})
        created = [reco.save(c, r)[0] for r in BudgetAgent().run_for(c, load_settings(), opt_id)]
    return {"opt_id": opt_id, "recommendation_ids": created, "chosen": body.scenario, "scenarios": scenarios}


@router.get("/budgets/runs")
def budget_runs(limit: int = Page, offset: int = Offset, eng: Engine = Depends(engine)):
    with eng.connect() as c:
        rows = [dict(r) for r in c.execute(select(budget_optimization_runs).order_by(
            budget_optimization_runs.c.created_at.desc())).mappings()]
    return {"total": len(rows), "items": rows[offset:offset + limit]}


@router.get("/budgets/scenarios")
def scenario_defs():
    return SCENARIOS


# ------------------------------------------------------------------ media plan: banners + search keywords
class MediaItemIn(BaseModel):
    item_id: str = Field(min_length=1, max_length=60)
    platform: Literal["digikala", "snappmarket", "okala"]
    placement: Literal["slider_a", "slider_b", "slider_c", "carousel", "store_banner", "keyword"]
    title: str | None = Field(None, max_length=120)
    title_en: str | None = Field(None, max_length=120)
    page: str | None = Field(None, max_length=80)
    price: float = Field(gt=0)
    period_days: int = Field(7, ge=1, le=366)
    ctr: float = Field(ge=0, le=1)
    cvr: float = Field(ge=0, le=1)
    average_order_value: float = Field(gt=0)
    daily_page_views: float | None = Field(None, ge=0)
    monthly_searches: float | None = Field(None, ge=0)
    relevance: float = Field(1.0, ge=0, le=1)
    incrementality: float = Field(1.0, ge=0, le=1)
    available: bool = True
    note: str | None = Field(None, max_length=300)


class MediaEvalIn(BaseModel):
    gross_margin: float = Field(0.30, gt=0, le=1)
    scenario: Literal["conservative", "balanced", "optimistic"] = "balanced"
    items: list[MediaItemIn] | None = Field(None, max_length=200)     # empty = the sample rate card


class MediaPlanIn(MediaEvalIn):
    budget: float = Field(gt=0, le=1e13)
    platforms: list[Literal["digikala", "snappmarket", "okala"]] | None = None
    must_include: list[str] = []
    exclude: list[str] = []
    min_roas: float = Field(0.0, ge=0)


def _media_items(body: MediaEvalIn):
    """(items, origin, version): the manager's own rate card if sent, otherwise the simulated sample."""
    if body.items:
        try:
            return media.parse_items([i.model_dump() for i in body.items]), "IMPORTED", "custom"
        except media.RateCardError as e:
            raise HTTPException(422, str(e))
    doc = media.load_sample()
    return doc["items"], doc["origin"], doc["version"]


@router.get("/media/rate-card")
def media_rate_card():
    """The sample rate card (SIMULATED), placement types and scenario assumptions."""
    doc = media.load_sample()
    return {**doc, "items": [vars(i) | {"show_probability": i.show_probability} for i in doc["items"]],
            "placement_types": media.PLACEMENT_TYPES, "scenarios": media.SCENARIOS, "grid_toman": media.GRID}


@router.post("/media/evaluate")
def media_evaluate(body: MediaEvalIn):
    """Expected impressions, clicks, orders, revenue, contribution, ROAS, CPM, CPC and break-even CTR per item."""
    items, origin, version = _media_items(body)
    rows = [media.evaluate(i, gross_margin=body.gross_margin, scenario=body.scenario) for i in items]
    return {"origin": origin, "rate_card_version": version, "scenario": body.scenario,
            "gross_margin": body.gross_margin, "items": sorted(rows, key=lambda r: -r["contribution"])}


@router.post("/media/keywords")
def media_keywords(body: MediaEvalIn):
    """Search keywords ranked by expected contribution, with a buy / skip / unavailable verdict."""
    items, origin, version = _media_items(body)
    return {"origin": origin, "rate_card_version": version, "scenario": body.scenario,
            "items": media.rank_keywords(items, gross_margin=body.gross_margin, scenario=body.scenario)}


@router.post("/media/plan")
def media_plan(body: MediaPlanIn, request: Request, eng: Engine = Depends(engine)):
    """Best set of banners + keywords within the budget, for all three scenarios. The chosen scenario
    is stored and becomes a PENDING recommendation; nothing is booked on any platform."""
    import uuid
    who = actor(request)
    items, origin, version = _media_items(body)
    kw = dict(gross_margin=body.gross_margin, platforms=body.platforms, must_include=body.must_include,
              exclude=body.exclude, min_roas=body.min_roas, origin=origin)
    try:
        scenarios = media.compare(items, body.budget, **kw)
    except ValueError as e:
        raise HTTPException(422, str(e))
    chosen = scenarios[body.scenario]
    plan_id = "MPL-" + uuid.uuid4().hex[:10]
    with eng.begin() as c:
        c.execute(budget_optimization_runs.insert().values(
            opt_id=plan_id, created_at=utcnow(), created_by=who, total_budget=body.budget, status=chosen["status"],
            origin=origin, inputs={"kind": "media_plan", "rate_card_version": version,
                                   "request": body.model_dump(mode="json", exclude={"items"}),
                                   "items": [vars(i) for i in items]},
            result={"kind": "media_plan", "chosen": chosen, "scenarios": scenarios}))
        audit(c, who, "media.plan", "media_plan", plan_id, {"budget": body.budget, "status": chosen["status"],
                                                           "origin": origin})
        created = [reco.save(c, r)[0] for r in MediaPlanAgent().run_for(c, load_settings(), plan_id)]
    return {"plan_id": plan_id, "origin": origin, "rate_card_version": version, "recommendation_ids": created,
            "chosen": body.scenario, "scenarios": scenarios}


# ------------------------------------------------------------------ agents & approvals
class AgentRunIn(BaseModel):
    agents: list[Literal["promotion"]] = ["promotion"]


@router.post("/agents/run")
def agents_run(body: AgentRunIn, request: Request, eng: Engine = Depends(engine)):
    with eng.begin() as c:
        out = orchestrate(c, load_settings(), agents=tuple(body.agents))
        audit(c, actor(request), "agents.run", None, None, out["agents"])
    return out


@router.get("/recommendations")
def recos(status: str | None = None, agent: str | None = None, limit: int = Page, offset: int = Offset,
          eng: Engine = Depends(engine)):
    with eng.connect() as c:
        return reco.list_recommendations(c, status=status, agent=agent, limit=limit, offset=offset)


class DecisionIn(BaseModel):
    edited_action: str | None = Field(None, max_length=2000)
    note: str = Field("", max_length=2000)


def _decide(rid, request, body, approve, eng):
    with eng.begin() as c:
        try:
            return reco.decide(c, rid, actor(request), approve=approve, edited_action=body.edited_action, note=body.note)
        except KeyError:
            raise HTTPException(404, "recommendation not found")
        except reco.DecisionError as e:
            raise HTTPException(409, str(e))


@router.post("/recommendations/{rid}/approve")
def approve(rid: str, body: DecisionIn, request: Request, eng: Engine = Depends(engine)):
    return _decide(rid, request, body, True, eng)


@router.post("/recommendations/{rid}/reject")
def reject(rid: str, body: DecisionIn, request: Request, eng: Engine = Depends(engine)):
    return _decide(rid, request, body, False, eng)


@router.get("/audit")
def audit_log(action: str | None = None, limit: int = Page, offset: int = Offset, eng: Engine = Depends(engine)):
    with eng.connect() as c:
        return list_audit(c, limit=limit, offset=offset, action=action)
