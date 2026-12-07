"""A read-only database connection for the copilot. The tools can read; any write fails at the database.

SQLite: opened with mode=ro and PRAGMA query_only=ON (falls back to query_only alone if the file cannot be opened
read-only, for example a WAL database on a read-only folder). PostgreSQL: default_transaction_read_only=on.
The copilot's audit line is written separately, through the application's normal engine (see api_copilot.py).
"""

from __future__ import annotations

import sqlite3
from functools import lru_cache
from pathlib import Path


def make_readonly_engine(url: str):
    from sqlalchemy import create_engine, event
    from sqlalchemy.engine import make_url
    if url.startswith("sqlite"):
        db = make_url(url).database                  # parses Windows paths such as sqlite:///D:/x/app.db correctly
        if not db or db == ":memory:" or "mode=memory" in db:
            raise ValueError("an in-memory database cannot be opened read-only from a second connection")
        path = Path(db).resolve()
        ro_uri = path.as_uri() + "?mode=ro"

        def creator():
            try:
                return sqlite3.connect(ro_uri, uri=True, check_same_thread=False)
            except sqlite3.OperationalError:
                return sqlite3.connect(str(path), check_same_thread=False)

        eng = create_engine("sqlite://", creator=creator, future=True)
        event.listen(eng, "connect", lambda c, _r: c.execute("PRAGMA query_only=ON"))
        return eng
    return create_engine(url, pool_pre_ping=True, future=True,
                         connect_args={"options": "-c default_transaction_read_only=on"})


@lru_cache(maxsize=1)
def get_readonly_engine():
    from app.config import load_settings
    from app.db import get_engine
    get_engine()                              # make sure the schema exists (migrations) before opening read-only
    return make_readonly_engine(load_settings().database_url)
