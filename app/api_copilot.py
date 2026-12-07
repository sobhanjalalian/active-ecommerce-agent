"""POST /api/copilot/ask and GET /api/copilot/status: the manager copilot. Read-only; protected by api.auth.AuthGate like every /api/* route.

The user comes from the server-side session (`request.state.user`). Cookies are SameSite=Lax; the Origin check
below is a second line against cross-site POSTs. The copilot's own audit line goes through the application's
normal engine; its data reads go through a read-only connection.
"""

from __future__ import annotations

import logging
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.engine import Engine

from api import auth
from app.api_v2 import engine as audit_engine          # same callable as the V2 routes: one test override covers both
from app.copilot import service, status_tree
from app.copilot.backend import DbBackend
from app.copilot.normalize import MAX_QUESTION
from app.copilot.readonly_db import get_readonly_engine
from app.governance import audit

log = logging.getLogger("active.copilot")
router = APIRouter(prefix="/api/copilot", tags=["copilot"])
DEV_ORIGINS = {"localhost:5173", "127.0.0.1:5173"}


class Context(BaseModel):
    page: str | None = Field(None, max_length=40, pattern=r"^[A-Za-z0-9_-]*$")
    item_id: str | None = Field(None, max_length=80, pattern=r"^[A-Za-z0-9_.:\-]*$")


class AskIn(BaseModel):
    question: str = Field(..., min_length=1, max_length=MAX_QUESTION)
    context: Context | None = None


def backend_dep() -> DbBackend:           # overridden in tests
    return DbBackend(get_readonly_engine())


def _same_origin(request: Request) -> None:
    origin = request.headers.get("origin")
    if not origin:
        return
    netloc = urlparse(origin).netloc
    if netloc != request.headers.get("host", "") and netloc not in DEV_ORIGINS:
        raise HTTPException(403, "origin not allowed")


@router.get("/status")
def status(request: Request, be: DbBackend = Depends(backend_dep)):
    """The project-status tree for the assistant panel: area -> item, each line read by one of the copilot's read-only tools."""
    if not getattr(request.state, "user", None):
        raise HTTPException(401, "unauthenticated")
    return status_tree.build(be)


@router.post("/ask")
def ask(body: AskIn, request: Request, be: DbBackend = Depends(backend_dep), eng: Engine = Depends(audit_engine)):
    _same_origin(request)
    user = getattr(request.state, "user", None)
    if not user:
        raise HTTPException(401, "unauthenticated")
    who = auth.actor_label(user)

    def _audit(event: dict) -> None:
        with eng.begin() as c:
            audit(c, who, "copilot.ask", "copilot", event["request_id"], event)

    try:
        return service.ask(body.question, body.context.model_dump() if body.context else None, user.get("email", ""),
                           be, audit=_audit)
    except service.RateLimited:
        raise HTTPException(429, "تعداد سؤال‌ها زیاد است؛ کمی صبر کنید و دوباره بپرسید.")
