"""Polite HTTP client for permitted public collection.

* honours robots.txt (a disallowed URL is never fetched),
* identifies itself with a configurable User-Agent (set HTTP_CONTACT),
* keeps a minimum interval between requests to the same host,
* retries timeouts / 429 / 5xx with exponential backoff, and gives up with a classified error,
* never tries to pass a login wall, CAPTCHA or other access control: 401/403 are reported, not retried.
"""

from __future__ import annotations

import time
import urllib.robotparser
from dataclasses import dataclass
from typing import Callable
from urllib.parse import urlsplit

import httpx

from app.config import Settings


class CollectionError(Exception):
    """A classified failure. `status` is an AccessStatus value name."""

    def __init__(self, status: str, reason: str):
        super().__init__(reason)
        self.status, self.reason = status, reason


@dataclass
class HttpResponse:
    url: str
    status_code: int
    text: str
    attempts: int


class PoliteHttpClient:
    def __init__(self, settings: Settings, client: httpx.Client | None = None,
                 sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.monotonic):
        self.s = settings
        self.client = client or httpx.Client(timeout=settings.http_timeout_s, follow_redirects=True)
        self.sleep, self.clock = sleep, clock
        self._robots: dict[str, urllib.robotparser.RobotFileParser | None] = {}
        self._last: dict[str, float] = {}
        self._robots_note: dict[str, str] = {}

    @property
    def headers(self) -> dict:
        return {"User-Agent": self.s.http_user_agent, "Accept-Language": "fa,en;q=0.5"}

    # ---------------------------------------------------------------- robots.txt
    def allowed(self, url: str) -> bool:
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        if origin not in self._robots:
            rp = urllib.robotparser.RobotFileParser()
            try:
                r = self.client.get(origin + "/robots.txt", headers=self.headers)
            except httpx.HTTPError as e:
                self._robots[origin] = None        # unknown policy: do not collect
                self._robots_note[origin] = f"robots.txt of {origin} could not be read ({type(e).__name__}); not collecting"
            else:
                if r.status_code == 200:
                    rp.parse(r.text.splitlines())
                    self._robots[origin] = rp
                elif r.status_code in (401, 403):
                    self._robots[origin] = None    # access restricted: treat as disallowed
                    self._robots_note[origin] = f"robots.txt of {origin} answered HTTP {r.status_code}; treated as disallowed"
                else:                              # 404 etc.: no robots.txt, standard meaning is "allowed"
                    rp.parse([])
                    self._robots[origin] = rp
        rp = self._robots[origin]
        return rp is not None and rp.can_fetch(self.s.http_user_agent, url)

    # ---------------------------------------------------------------- fetching
    def _throttle(self, host: str):
        last = self._last.get(host)
        if last is not None:
            wait = self.s.http_min_interval_s - (self.clock() - last)
            if wait > 0:
                self.sleep(wait)
        self._last[host] = self.clock()

    def get(self, url: str) -> HttpResponse:
        if not self.allowed(url):
            parts = urlsplit(url)
            note = self._robots_note.get(f"{parts.scheme}://{parts.netloc}")
            if note and "could not be read" in note:
                raise CollectionError("TEMPORARILY_UNAVAILABLE", note)
            raise CollectionError("UNSUPPORTED", note or f"robots.txt does not allow automated access to {url}")
        host = urlsplit(url).netloc
        last_error = ""
        for attempt in range(1, self.s.http_max_retries + 1):
            self._throttle(host)
            try:
                r = self.client.get(url, headers=self.headers)
            except httpx.TimeoutException:
                last_error, status = "timeout", "TEMPORARILY_UNAVAILABLE"
            except httpx.HTTPError as e:
                last_error, status = f"{type(e).__name__}", "TEMPORARILY_UNAVAILABLE"
            else:
                if r.status_code in (401, 403):
                    raise CollectionError("AUTH_REQUIRED", f"HTTP {r.status_code}: access requires authorisation")
                if r.status_code == 429:
                    last_error, status = "HTTP 429", "RATE_LIMITED"
                elif r.status_code >= 500:
                    last_error, status = f"HTTP {r.status_code}", "TEMPORARILY_UNAVAILABLE"
                elif r.status_code >= 400:
                    raise CollectionError("ERROR", f"HTTP {r.status_code} for {url}: {r.text[:200]!r}")
                else:
                    return HttpResponse(str(r.url), r.status_code, r.text, attempt)
            if attempt < self.s.http_max_retries:
                self.sleep(min(60.0, 2.0 ** attempt))      # exponential backoff
        raise CollectionError(status, f"gave up after {self.s.http_max_retries} attempts ({last_error})")
