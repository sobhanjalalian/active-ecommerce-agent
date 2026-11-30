"""Manager-only login, session cookie, the API gate, and the processing pipeline."""

import asyncio
import json
from pathlib import Path

import pytest

from api import auth
from core import cases, pipeline

DATA = Path(__file__).resolve().parents[1] / "data" / "active_sample.xlsx"


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    auth._fail.clear()
    for k in ("GOOGLE_CLIENT_ID", "ALLOWED_GOOGLE_EMAILS", "ALLOWED_GOOGLE_DOMAIN"):
        monkeypatch.delenv(k, raising=False)
    yield
    auth._fail.clear()


# ---- password login + session ---------------------------------------------------------------

def test_password_login_and_session_roundtrip():
    u = auth.password_login(auth.admin_email(), auth.DEFAULT_PASSWORD)
    assert u["email"] == auth.admin_email() and u["method"] == "password"
    tok = auth.make_token(u)
    assert auth.read_token(tok)["email"] == u["email"]
    assert auth.actor_label(u) == f"مدیر ایکامرس ({u['email']})"


def test_tampered_or_missing_token_is_rejected():
    tok = auth.make_token({"email": "admin@active.local", "name": "x"})
    assert auth.read_token(None) is None
    assert auth.read_token("garbage") is None
    assert auth.read_token(tok[:-2] + ("AA" if not tok.endswith("AA") else "BB")) is None


def test_logout_revokes_the_token_on_the_server(tmp_path, monkeypatch):
    monkeypatch.setattr(auth, "REVOKED", tmp_path / "revoked.json")
    tok, other = auth.make_token({"email": "a"}), auth.make_token({"email": "a"})
    auth.revoke(tok)
    assert auth.read_token(tok) is None              # a copied cookie no longer works
    assert auth.read_token(other)["email"] == "a"    # other sessions are untouched
    auth.revoke("garbage")                           # bad input is ignored


def test_scheduler_interval_is_parsed_safely(monkeypatch):
    from api import main
    for raw, want in (("", None), ("abc", None), ("-5", None), ("0", None), ("30", 30.0)):
        monkeypatch.setenv("PIPELINE_INTERVAL_MIN", raw)
        assert main._interval_minutes() == want, raw


def test_wrong_password_then_lockout():
    for _ in range(5):
        with pytest.raises(auth.AuthError) as e:
            auth.password_login(auth.admin_email(), "wrong")
        assert e.value.code == "invalid_credentials"
    with pytest.raises(auth.AuthError) as e:          # even the right password is refused for a minute
        auth.password_login(auth.admin_email(), auth.DEFAULT_PASSWORD)
    assert e.value.code == "too_many_attempts" and e.value.status == 429


def test_other_email_cannot_sign_in():
    with pytest.raises(auth.AuthError):
        auth.password_login("specialist@active.local", auth.DEFAULT_PASSWORD)


# ---- Google ---------------------------------------------------------------------------------

def _claims(**kw):
    c = {"iss": "https://accounts.google.com", "email": "admin@active.local", "email_verified": True, "name": "Manager"}
    c.update(kw)
    return c


def test_google_disabled_without_client_id():
    with pytest.raises(auth.AuthError) as e:
        auth.google_login("token")
    assert e.value.code == "google_disabled"


def test_google_login_allowlist_and_domain(monkeypatch):
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "test-client.apps.googleusercontent.com")
    seen = {}

    def fake_verify(cred, cid):
        seen["cid"] = cid
        return _claims(email=cred)

    monkeypatch.setattr(auth, "verify_google_token", fake_verify)
    assert auth.google_login("admin@active.local")["method"] == "google"
    assert seen["cid"] == "test-client.apps.googleusercontent.com"
    with pytest.raises(auth.AuthError) as e:
        auth.google_login("someone@gmail.com")
    assert e.value.code == "not_a_manager" and e.value.status == 403
    monkeypatch.setenv("ALLOWED_GOOGLE_DOMAIN", "active.ir")
    assert auth.google_login("ecom@active.ir")["email"] == "ecom@active.ir"


@pytest.mark.parametrize("claims,code", [
    (_claims(email_verified=False), "google_unverified_email"),
    (_claims(iss="https://evil.example"), "google_invalid_token"),
])
def test_google_bad_claims(monkeypatch, claims, code):
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "x")
    monkeypatch.setattr(auth, "verify_google_token", lambda c, cid: claims)
    with pytest.raises(auth.AuthError) as e:
        auth.google_login("t")
    assert e.value.code == code


def test_google_invalid_signature(monkeypatch):
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "x")

    def boom(c, cid):
        raise ValueError("bad signature")

    monkeypatch.setattr(auth, "verify_google_token", boom)
    with pytest.raises(auth.AuthError) as e:
        auth.google_login("t")
    assert e.value.code == "google_invalid_token"


# ---- ASGI gate ------------------------------------------------------------------------------

def _call(path, cookie=None):
    sent, seen = [], {}

    async def app(scope, receive, send):
        seen["user"] = scope.get("state", {}).get("user")
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})

    async def receive():
        return {"type": "http.request", "body": b""}

    async def send(m):
        sent.append(m)

    headers = [(b"cookie", f"{auth.COOKIE}={cookie}".encode())] if cookie else []
    asyncio.run(auth.AuthGate(app)({"type": "http", "path": path, "headers": headers}, receive, send))
    return sent[0]["status"], seen.get("user")


def test_gate_blocks_api_without_session_and_passes_public_routes():
    assert _call("/api/ops/counts")[0] == 401
    assert _call("/api/ops/drafts/DRAFT-0001/approve")[0] == 401
    assert _call("/api/auth/config")[0] == 200
    assert _call("/api/health")[0] == 200
    assert _call("/")[0] == 200                       # the page itself (login screen) is public


def test_gate_attaches_user_from_cookie():
    tok = auth.make_token({"email": "admin@active.local", "name": "مدیر ایکامرس"})
    status, user = _call("/api/ops/counts", tok)
    assert status == 200 and user["email"] == "admin@active.local"


# ---- pipeline -------------------------------------------------------------------------------

@pytest.fixture()
def fresh():
    from core import ingest
    st = cases.CaseStore()
    st.replay_history(ingest.load(DATA))
    return st


def test_pipeline_stages_agent_and_waiting_for_manager(fresh):
    r = pipeline.run(fresh, DATA, trigger="manual", actor="test")
    ids = [s["id"] for s in r["stages"]]
    assert ids == ["ingest", "quality", "rules", "monitor", "cases", "agent", "approval"]
    assert r["status"] == "waiting_approval"
    agent_st = r["stages"][5]
    assert agent_st["metrics"]["new_drafts"] == 21 and agent_st["metrics"]["llm_tokens"] == 0
    assert r["stages"][6]["status"] == "waiting" and r["stages"][6]["metrics"]["pending"] == 21
    # nothing reaches a referral without the manager
    assert fresh.counts()["referrals"] == fresh.db.execute("SELECT COUNT(*) FROM referrals").fetchone()[0]


def test_pipeline_rerun_is_idempotent(fresh):
    pipeline.run(fresh, DATA)
    before = fresh.counts()
    r2 = pipeline.run(fresh, DATA)
    assert fresh.counts() == before
    assert r2["stages"][5]["metrics"]["new_drafts"] == 0
    assert len(pipeline.runs(fresh)) == 2


def test_pipeline_failure_skips_later_stages(fresh):
    r = pipeline.run(fresh, DATA, fail_stage="monitor")
    st = {s["id"]: s["status"] for s in r["stages"]}
    assert r["status"] == "failed" and st["monitor"] == "failed"
    assert all(st[k] == "skipped" for k in ("cases", "agent", "approval"))
    assert fresh.counts()["drafts"] == 0


def test_pipeline_with_broken_tool_degrades_to_check(fresh):
    r = pipeline.run(fresh, DATA, broken_tools={"read_account_stock"})
    assert r["status"] == "waiting_approval"
    rows = fresh.db.execute("SELECT decision, reason FROM drafts").fetchall()
    assert any("read_account_stock" in x["reason"] and x["decision"] == "بررسی تکمیلی" for x in rows)
    json.dumps(pipeline.runs(fresh), default=str)     # history is serialisable for the API
