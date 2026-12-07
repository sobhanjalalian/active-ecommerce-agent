"""Fixtures for the copilot tests. The fake backend lives in fakes.py (the repo's tests/ folder is not a package)."""

import pytest
from fakes import FakeBackend

from app.copilot.ratelimit import RateLimiter


@pytest.fixture()
def be():
    return FakeBackend()


@pytest.fixture()
def limiter():
    return RateLimiter(max_calls=1000, window_s=60)
