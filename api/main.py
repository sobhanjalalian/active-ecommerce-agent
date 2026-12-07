"""FastAPI app. Run:  uvicorn api.main:app --port 8000   then open http://localhost:8000"""

from __future__ import annotations

import logging
import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from core.cases import CaseError

from app import api_copilot, api_v2

from . import auth, ops, service

log = logging.getLogger("active.scheduler")


# optional scheduled pipeline: PIPELINE_INTERVAL_MIN=30 runs it every 30 minutes (idempotent)
def _interval_minutes() -> float | None:
    raw = auth.setting("PIPELINE_INTERVAL_MIN")
    if not raw:
        return None
    try:
        minutes = float(raw)
    except ValueError:
        log.warning("PIPELINE_INTERVAL_MIN=%r is not a number; scheduled pipeline disabled", raw)
        return None
    if minutes <= 0:
        log.warning("PIPELINE_INTERVAL_MIN=%r must be positive; scheduled pipeline disabled", raw)
        return None
    return minutes


def _scheduler(minutes: float, stop: threading.Event):
    while not stop.wait(minutes * 60):
        try:
            ops.run_pipeline("schedule", "زمان‌بندی خودکار")
        except Exception:      # keep the loop alive, but never silently
            log.exception("scheduled pipeline run failed")


@asynccontextmanager
async def lifespan(_app):
    """Start the scheduler when the server starts (not on import), stop it on shutdown."""
    stop = threading.Event()
    minutes = _interval_minutes()
    if minutes:
        threading.Thread(target=_scheduler, args=(minutes, stop), daemon=True, name="pipeline-scheduler").start()
        log.info("scheduled pipeline every %g minutes", minutes)
    yield
    stop.set()


app = FastAPI(title="Active e-commerce accounts – manager panel", lifespan=lifespan)
app.include_router(api_v2.router)          # V2: connectors, ingestion, promotions, analytics, budget, agents
app.include_router(api_copilot.router)      # manager copilot: read-only, deterministic
app.add_middleware(auth.AuthGate)
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173"], allow_methods=["*"],
                   allow_headers=["*"], allow_credentials=True)


# ============================================================ authentication (manager only)

class LoginIn(BaseModel):
    email: str
    password: str


class GoogleIn(BaseModel):
    credential: str


def _session_response(user: dict) -> JSONResponse:
    r = JSONResponse({"ok": True, "user": {k: user.get(k) for k in ("email", "name", "picture", "method")}})
    r.set_cookie(auth.COOKIE, auth.make_token(user), httponly=True, samesite="lax", secure=auth.is_production(),
                 max_age=int(float(auth.setting("SESSION_HOURS", "12") or 12) * 3600), path="/")
    return r


def _auth_error(e: auth.AuthError) -> JSONResponse:
    return JSONResponse({"detail": e.code}, status_code=e.status)


@app.get("/api/auth/config")
def auth_config():
    return {"google_client_id": auth.google_client_id() or None, "demo_hint": auth.using_default_password(),
            "demo_email": auth.admin_email() if auth.using_default_password() else None}


@app.post("/api/auth/login")
def auth_login(body: LoginIn):
    try:
        return _session_response(auth.password_login(body.email, body.password))
    except auth.AuthError as e:
        return _auth_error(e)


@app.post("/api/auth/google")
def auth_google(body: GoogleIn):
    try:
        return _session_response(auth.google_login(body.credential))
    except auth.AuthError as e:
        return _auth_error(e)


@app.get("/api/auth/me")
def auth_me(request: Request):
    user = auth.read_token(request.cookies.get(auth.COOKIE))
    if not user:
        return JSONResponse({"detail": "unauthenticated"}, status_code=401)
    return {k: user.get(k) for k in ("email", "name", "picture", "method", "role")}


@app.post("/api/auth/logout")
def auth_logout(request: Request):
    auth.revoke(request.cookies.get(auth.COOKIE))
    r = JSONResponse({"ok": True})
    r.delete_cookie(auth.COOKIE, path="/")
    return r


def _actor(request: Request) -> str:
    return auth.actor_label(request.state.user)


@app.get("/api/health")
def health():
    return {"ok": True}


@app.get("/api/results")
def get_results():
    try:
        return service.results_summary()
    except FileNotFoundError as e:
        raise HTTPException(status_code=503, detail=str(e))


@app.get("/api/cells")
def get_cells(target: str | None = None, window: str | None = None, k: str | None = None):
    try:
        return service.cells(target, window, k)
    except FileNotFoundError as e:
        raise HTTPException(status_code=503, detail=str(e))


@app.get("/api/domains")
def get_domains():
    return service.domains()


@app.post("/api/rerun")
def post_rerun():
    return service.rerun()


# ============================================================ operations (cases, pipeline, agent, approval)

class PipelineIn(BaseModel):
    broken_tools: list[str] | None = None
    fail_stage: str | None = None


class AgentIn(BaseModel):
    case_ids: list[str] | None = None
    broken_tools: list[str] | None = None


class AskIn(BaseModel):
    question: str
    history: list[dict] | None = None


class ApproveIn(BaseModel):
    edited_action: str | None = None


class RejectIn(BaseModel):
    reason: str = ""


class DecideIn(BaseModel):
    approve: bool
    note: str = ""


def _guard(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except CaseError as e:
        raise HTTPException(status_code=409, detail=str(e))
    except KeyError as e:
        raise HTTPException(status_code=404, detail=f"یافت نشد: {e}")


@app.get("/api/ops/meta")
def ops_meta():
    return {"cutoff_hour": ops.cutoff(), "owners": ops.cases.OWNERS,
            "stages": [{"id": s, "fa": fa, "en": en} for s, fa, en in ops.pipeline.STAGES],
            "tools": ["read_latest_observation", "read_valid_policy", "read_category_performance",
                      "read_account_stock", "read_evidence", "read_media_report"]}


@app.get("/api/ops/dashboard")
def ops_dashboard():
    return ops.dashboard()


@app.get("/api/ops/overview")
def ops_overview(account: str | None = None, month: str | None = None):
    return ops.overview(account, month)


@app.post("/api/ops/pipeline/run")
def ops_pipeline_run(body: PipelineIn, request: Request):
    return ops.run_pipeline("manual", _actor(request), body.broken_tools, body.fail_stage)


@app.get("/api/ops/pipeline/runs")
def ops_pipeline_runs():
    return ops.pipeline_runs()


@app.get("/api/ops/agent/last")
def ops_agent_last():
    return ops.last_agent_run()


@app.post("/api/ops/agent")
def ops_agent(body: AgentIn):
    return ops.run_agent(body.case_ids, body.broken_tools)


@app.get("/api/ops/llm")
def ops_llm():
    return ops.llm_status()


@app.post("/api/ops/agent/ask")
def ops_agent_ask(body: AskIn):
    q = body.question.strip()
    if not q or len(q) > 1000:
        raise HTTPException(status_code=422, detail="سؤال باید بین ۱ تا ۱۰۰۰ نویسه باشد.")
    try:
        return ops.ask(q, body.history)
    except ops.LLMError as e:
        raise HTTPException(status_code=503, detail=str(e))


@app.get("/api/ops/counts")
def ops_counts():
    return ops.counts()


@app.get("/api/ops/approvals")
def ops_approvals():
    return ops.pending_drafts()


@app.get("/api/ops/cases")
def ops_cases(status: str | None = None, account: str | None = None, only_open: bool = False):
    return ops.list_cases(status, account, only_open)


@app.get("/api/ops/cases/{case_id}")
def ops_case(case_id: str):
    return _guard(ops.case_detail, case_id)


@app.get("/api/ops/referrals")
def ops_referrals():
    return ops.referrals()


@app.post("/api/ops/drafts/{draft_id}/approve")
def ops_approve(draft_id: str, body: ApproveIn, request: Request):
    return _guard(ops.approve, draft_id, _actor(request), body.edited_action)


@app.post("/api/ops/drafts/{draft_id}/reject")
def ops_reject(draft_id: str, body: RejectIn, request: Request):
    return _guard(ops.reject, draft_id, _actor(request), body.reason)


@app.post("/api/ops/cases/{case_id}/close")
def ops_close(case_id: str, request: Request):
    return _guard(ops.close, case_id, _actor(request))


@app.post("/api/ops/reset")
def ops_reset():
    return ops.reset()


@app.get("/api/ops/scenario/{name}")
def ops_scenario(name: str):
    return _guard(ops.scenario, name)


@app.get("/api/ops/compare")
def ops_compare():
    return ops.comparison()


@app.get("/api/ops/acceptance")
def ops_acceptance(rerun: bool = False):
    return ops.acceptance_results(rerun)


@app.get("/api/ops/budget")
def ops_budget():
    return ops.budget_view()


@app.post("/api/ops/budget/draft")
def ops_budget_draft():
    return _guard(ops.budget_draft)


@app.post("/api/ops/budget/{proposal_id}/decide")
def ops_budget_decide(proposal_id: str, body: DecideIn, request: Request):
    return _guard(ops.budget_decide, proposal_id, _actor(request), body.approve, body.note)


@app.get("/api/ops/matching")
def ops_matching(status: str | None = None):
    return ops.matching_view(status)


DIST = Path(__file__).resolve().parents[1] / "frontend" / "dist"
if DIST.exists():
    app.mount("/", StaticFiles(directory=DIST, html=True), name="ui")
