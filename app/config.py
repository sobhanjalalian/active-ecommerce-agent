"""V2 settings, read from environment variables and the project's `.env` (loaded here, so command-line
tools such as market_check read it too; a variable already set in the environment wins).

Nothing here has a secret default. Missing platform credentials are a normal state
(the connector reports NOT_CONFIGURED); they never stop the application.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "data" / "runtime"

PLATFORMS = ("digikala", "snappmarket", "okala")


def _load_dotenv(path: Path = ROOT / ".env") -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_dotenv()


class DataOrigin(str, Enum):
    """Where a record came from. Shown on every V2 response so simulated data is never taken for live."""
    LIVE = "LIVE"              # collected from a platform by a connector, at collection time
    IMPORTED = "IMPORTED"      # internal report uploaded by a person (real business data)
    SIMULATED = "SIMULATED"    # sample / fixture / bootcamp data


def env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def env_bool(name: str, default: bool = False) -> bool:
    v = env(name)
    return default if not v else v.lower() in ("1", "true", "yes", "on")


def env_float(name: str, default: float) -> float:
    try:
        return float(env(name) or default)
    except ValueError:
        return default


@dataclass(frozen=True)
class PlatformSettings:
    name: str
    api_base_url: str = ""
    api_token: str = ""
    public_collection_enabled: bool = False
    public_base_url: str = ""

    @property
    def api_configured(self) -> bool:
        return bool(self.api_base_url and self.api_token)


@dataclass(frozen=True)
class Settings:
    app_env: str = "development"
    database_url: str = ""
    upload_max_bytes: int = 10 * 1024 * 1024
    http_user_agent: str = "ActiveEcommerceAgent/2.0 (+contact: set HTTP_CONTACT)"
    http_timeout_s: float = 15.0
    http_min_interval_s: float = 5.0       # polite delay between requests to the same host
    http_max_retries: int = 3
    stale_after_hours: float = 48.0
    max_discount_sanity: float = 0.95      # a displayed discount above this is treated as invalid data
    platforms: dict[str, PlatformSettings] = field(default_factory=dict)

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"


def load_settings() -> Settings:
    db = env("DATABASE_URL") or f"sqlite:///{(RUNTIME / 'v2.db').as_posix()}"
    contact = env("HTTP_CONTACT")
    ua = f"ActiveEcommerceAgent/2.0 (+{contact})" if contact else Settings.http_user_agent
    platforms = {}
    for p in PLATFORMS:
        P = p.upper()
        platforms[p] = PlatformSettings(
            name=p,
            api_base_url=env(f"{P}_API_BASE_URL"),
            api_token=env(f"{P}_API_TOKEN"),
            public_collection_enabled=env_bool(f"{P}_PUBLIC_COLLECTION_ENABLED"),
            public_base_url=env(f"{P}_PUBLIC_BASE_URL"),
        )
    return Settings(
        app_env=env("APP_ENV", "development").lower(),
        database_url=db,
        upload_max_bytes=int(env_float("UPLOAD_MAX_MB", 10) * 1024 * 1024),
        http_user_agent=ua,
        http_timeout_s=env_float("HTTP_TIMEOUT_S", 15.0),
        http_min_interval_s=env_float("HTTP_MIN_INTERVAL_S", 5.0),
        http_max_retries=int(env_float("HTTP_MAX_RETRIES", 3)),
        stale_after_hours=env_float("STALE_AFTER_HOURS", 48.0),
        platforms=platforms,
    )
