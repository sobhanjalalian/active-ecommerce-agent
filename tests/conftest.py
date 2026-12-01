import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["LLM_PROVIDER"] = "off"      # tests never call a real model, even if .env configures one


@pytest.fixture()
def v2_engine(tmp_path):
    """A fresh V2 database built by the real Alembic migration (also tests the migration).

    SQLite by default. To run the same tests on PostgreSQL:
        $env:V2_TEST_DATABASE_URL = "postgresql+psycopg://postgres:test@localhost:55432/active"
    (the schema in that database is dropped and recreated for every test).
    """
    from sqlalchemy import text

    from app.db import make_engine, migrate
    url = os.environ.get("V2_TEST_DATABASE_URL")
    if url:
        eng = make_engine(url)
        with eng.begin() as c:
            c.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
    else:
        eng = make_engine(f"sqlite:///{(tmp_path / 'v2.db').as_posix()}")
    migrate(eng)
    yield eng
    eng.dispose()
