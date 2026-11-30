"""Manager login: email + password, or a Google account (Google Identity Services ID token).

The panel has ONE role: the e-commerce manager. Account specialists are only referral recipients and
do not log in. The agent never logs in; it can only write drafts.

Configuration (environment variables or a `.env` file in the project root, see .env.example):
  ACTIVE_ADMIN_EMAIL / ACTIVE_ADMIN_PASSWORD / ACTIVE_ADMIN_NAME   local manager account
  GOOGLE_CLIENT_ID          OAuth 2.0 Web client ID; empty = Google sign-in disabled
  ALLOWED_GOOGLE_EMAILS     comma-separated managers allowed via Google (default: ACTIVE_ADMIN_EMAIL)
  ALLOWED_GOOGLE_DOMAIN     optional, e.g. active.ir: any verified address of this domain is allowed
  SESSION_SECRET            HMAC key for session cookies (default: random, stored in data/runtime)
  SESSION_HOURS             session lifetime, default 12
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "data" / "runtime"
COOKIE = "active_session"
DEFAULT_EMAIL = "admin@active.local"
DEFAULT_PASSWORD = "Active@1405"
MANAGER_ROLE = "مدیر ایکامرس"


def _load_dotenv():
    p = ROOT / ".env"
    if not p.exists():
        return
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_dotenv()


def setting(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def _secret() -> bytes:
    s = setting("SESSION_SECRET")
    if s:
        return s.encode()
    RUNTIME.mkdir(parents=True, exist_ok=True)
    f = RUNTIME / "session_secret"
    if not f.exists():
        f.write_text(secrets.token_hex(32))
    return f.read_text().strip().encode()


# ------------------------------------------------------------------ local account

_SALT = b"active-ecommerce-panel"


def _hash(pw: str) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", pw.encode(), _SALT, 200_000)


_admin_hash = _hash(setting("ACTIVE_ADMIN_PASSWORD", DEFAULT_PASSWORD))


def admin_email() -> str:
    return setting("ACTIVE_ADMIN_EMAIL", DEFAULT_EMAIL).lower()


def admin_name() -> str:
    return setting("ACTIVE_ADMIN_NAME", MANAGER_ROLE)


def using_default_password() -> bool:
    return setting("ACTIVE_ADMIN_PASSWORD", DEFAULT_PASSWORD) == DEFAULT_PASSWORD


# brute-force guard: 5 failures per email -> locked for 60 s
_fail: dict[str, list[float]] = {}
_lock = threading.Lock()


class AuthError(Exception):
    def __init__(self, code: str, status: int = 401):
        super().__init__(code)
        self.code, self.status = code, status


def is_production() -> bool:
    return setting("APP_ENV", "development").lower() == "production"


def password_login(email: str, password: str) -> dict:
    if is_production() and using_default_password():
        # the demo password is public (README); never accept it on a production deployment
        raise AuthError("default_password_disabled", 403)
    email = (email or "").strip().lower()
    with _lock:
        recent = [t for t in _fail.get(email, []) if time.time() - t < 60]
        _fail[email] = recent
        if len(recent) >= 5:
            raise AuthError("too_many_attempts", 429)
    ok = hmac.compare_digest(email.encode(), admin_email().encode()) and \
        hmac.compare_digest(_hash(password or ""), _admin_hash)
    if not ok:
        with _lock:
            _fail.setdefault(email, []).append(time.time())
        raise AuthError("invalid_credentials")
    return {"email": email, "name": admin_name(), "picture": None, "method": "password"}


# ------------------------------------------------------------------ Google

def google_client_id() -> str:
    return setting("GOOGLE_CLIENT_ID")


def _google_verify(credential: str, client_id: str) -> dict:
    """Verify a Google ID token (signature, audience, expiry, issuer) with the official library."""
    from google.auth.transport import requests as g_requests
    from google.oauth2 import id_token
    return id_token.verify_oauth2_token(credential, g_requests.Request(), client_id)


verify_google_token = _google_verify      # replaced in tests


def google_allowed(email: str) -> bool:
    email = email.lower()
    allowed = {e.strip().lower() for e in setting("ALLOWED_GOOGLE_EMAILS", admin_email()).split(",") if e.strip()}
    domain = setting("ALLOWED_GOOGLE_DOMAIN").lower().lstrip("@")
    return email in allowed or (bool(domain) and email.endswith("@" + domain))


def google_login(credential: str) -> dict:
    cid = google_client_id()
    if not cid:
        raise AuthError("google_disabled", 400)
    try:
        info = verify_google_token(credential, cid)
    except ImportError:
        raise AuthError("google_library_missing", 500)
    except Exception:
        raise AuthError("google_invalid_token")
    if info.get("iss") not in ("accounts.google.com", "https://accounts.google.com"):
        raise AuthError("google_invalid_token")
    email = (info.get("email") or "").lower()
    if not email or not info.get("email_verified"):
        raise AuthError("google_unverified_email")
    if not google_allowed(email):
        raise AuthError("not_a_manager", 403)
    return {"email": email, "name": info.get("name") or email, "picture": info.get("picture"), "method": "google"}


# ------------------------------------------------------------------ session cookie

def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


REVOKED = RUNTIME / "revoked_sessions.json"
_revoked_lock = threading.Lock()


def _load_revoked() -> dict[str, float]:
    """sid -> exp of logged-out sessions; entries past their expiry are dropped."""
    try:
        data = json.loads(REVOKED.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return {}
    now = time.time()
    return {sid: exp for sid, exp in data.items() if exp > now}


def revoke(token: str | None) -> None:
    """Logout: the token stops working on the server, not only in this browser."""
    data = read_token(token)
    if not data or not data.get("sid"):
        return
    with _revoked_lock:
        revoked = _load_revoked()
        revoked[data["sid"]] = data["exp"]
        RUNTIME.mkdir(parents=True, exist_ok=True)
        tmp = REVOKED.with_name(REVOKED.name + ".tmp")
        tmp.write_text(json.dumps(revoked), encoding="utf-8")
        os.replace(tmp, REVOKED)


def make_token(user: dict) -> str:
    hours = float(setting("SESSION_HOURS", "12") or 12)
    payload = _b64(json.dumps({**user, "role": MANAGER_ROLE, "sid": secrets.token_hex(16),
                               "exp": time.time() + hours * 3600}, ensure_ascii=False).encode())
    sig = _b64(hmac.new(_secret(), payload.encode(), hashlib.sha256).digest())
    return f"{payload}.{sig}"


def read_token(token: str | None) -> dict | None:
    if not token or "." not in token:
        return None
    payload, sig = token.rsplit(".", 1)
    good = _b64(hmac.new(_secret(), payload.encode(), hashlib.sha256).digest())
    if not hmac.compare_digest(sig, good):
        return None
    try:
        data = json.loads(_unb64(payload))
    except Exception:
        return None
    if data.get("exp", 0) <= time.time():
        return None
    sid = data.get("sid")
    if not sid:            # tokens from before logout revocation existed: treat as expired
        return None
    if sid in _load_revoked():
        return None
    return data


def cookie_from_headers(headers) -> str | None:
    for k, v in headers:
        if k == b"cookie":
            for part in v.decode("latin-1").split(";"):
                name, _, val = part.strip().partition("=")
                if name == COOKIE:
                    return val
    return None


PUBLIC = ("/api/auth/", "/api/health")


class AuthGate:
    """ASGI middleware: every /api/* route except login/config/health needs a valid manager session."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["path"].startswith("/api/") and not scope["path"].startswith(PUBLIC):
            user = read_token(cookie_from_headers(scope.get("headers", [])))
            if user is None:
                body = json.dumps({"detail": "unauthenticated"}).encode()
                await send({"type": "http.response.start", "status": 401,
                            "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]})
                await send({"type": "http.response.body", "body": body})
                return
            scope.setdefault("state", {})["user"] = user
        await self.app(scope, receive, send)


def actor_label(user: dict) -> str:
    """How the manager appears in the case log."""
    return f"{MANAGER_ROLE} ({user.get('email')})"
