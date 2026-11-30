"""/api/v2 routes. Thin: validate input (Pydantic / Query), call a service, map errors to HTTP codes.

Authentication is enforced by api.auth.AuthGate for every /api/* path; the decision maker of every
approval is taken from the server-side session (`request.state.user`), never from the request body.
"""

from __future__ import annotations

from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.engine import Engine

from api import auth
from app.agents import recommendations as reco
from app.agents.agents import BudgetAgent, orchestrate
from app.analytics.kpi import media_kpis
from app.config import PLATFORMS, DataOrigin, load_settings
from app.connectors.base import Capability
from app.connectors.platforms import all_connectors
from app.db import as_utc, budget_optimization_runs, get_engine, ingestion_runs, quarantined_records, raw_records, utcnow
from app.governance import audit, list_audit
from app.ingestion.datasets import DATASETS
from app.ingestion.readers import ALLOWED, UnsupportedFile
from app.ingestion.runner import collect_all, import_file
from app.intelligence import promotions as promo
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


@router.post("/ingestion/import")
async def import_(request: Request, file: UploadFile = File(...),
                  dataset: Literal["product_observations", "media_performance", "discount_policies"] = Form(...),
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
