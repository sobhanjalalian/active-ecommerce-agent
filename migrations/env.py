"""Alembic environment. Uses the connection passed by app.db.migrate(), or DATABASE_URL for the CLI:

    alembic upgrade head
    alembic revision --autogenerate -m "describe change"
"""

import sys
from pathlib import Path

from alembic import context

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from api import auth  # noqa: E402,F401  (loads .env)
from app.config import load_settings  # noqa: E402
from app.db import make_engine, metadata  # noqa: E402

config = context.config
target_metadata = metadata


def run_offline():
    context.configure(url=load_settings().database_url, target_metadata=target_metadata,
                      literal_binds=True, render_as_batch=True)
    with context.begin_transaction():
        context.run_migrations()


def run_online():
    conn = config.attributes.get("connection")
    if conn is not None:
        context.configure(connection=conn, target_metadata=target_metadata, render_as_batch=True)
        with context.begin_transaction():
            context.run_migrations()
        return
    engine = make_engine(load_settings().database_url)
    with engine.connect() as c:
        context.configure(connection=c, target_metadata=target_metadata, render_as_batch=True)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_offline()
else:
    run_online()
