"""Copy every V2 table from one database to another, e.g. the local SQLite file into the Docker PostgreSQL.

    python -m app.db_copy SOURCE_URL [TARGET_URL]
    docker compose run --rm -v ./data/runtime:/import:ro collector python -m app.db_copy sqlite:////import/v2.db

TARGET_URL defaults to DATABASE_URL. The target schema is brought to the latest migration first. Rows whose key is
already in the target are skipped, so running it twice is harmless. On PostgreSQL the id counters are moved past
the copied rows.
"""

from __future__ import annotations

import sys

from sqlalchemy import Integer, func, select, text

from app.db import make_engine, metadata, migrate

CHUNK = 500


def copy(source, target) -> dict[str, int]:
    """{table: rows copied}. `source` and `target` are engines."""
    migrate(target)
    dialect = target.dialect.name
    if dialect == "postgresql":
        from sqlalchemy.dialects.postgresql import insert
    else:
        from sqlalchemy.dialects.sqlite import insert
    out = {}
    with source.connect() as src, target.begin() as dst:
        for t in metadata.sorted_tables:
            try:
                rows = [dict(r) for r in src.execute(select(t)).mappings()]
            except Exception:                           # noqa: BLE001 - a table the source does not have yet
                out[t.name] = 0
                continue
            before = dst.execute(select(func.count()).select_from(t)).scalar_one()
            for i in range(0, len(rows), CHUNK):
                dst.execute(insert(t).values(rows[i:i + CHUNK]).on_conflict_do_nothing())
            out[t.name] = dst.execute(select(func.count()).select_from(t)).scalar_one() - before
            if dialect == "postgresql":
                for c in t.primary_key.columns:
                    if isinstance(c.type, Integer) and c.autoincrement in (True, "auto"):
                        dst.execute(text(f"SELECT setval(pg_get_serial_sequence('{t.name}', '{c.name}'), "
                                         f"COALESCE((SELECT MAX({c.name}) FROM {t.name}), 0) + 1, false)"))
    return out


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0 if argv else 2
    from app.config import load_settings
    target_url = argv[1] if len(argv) > 1 else load_settings().database_url
    copied = copy(make_engine(argv[0]), make_engine(target_url))
    for name, n in copied.items():
        print(f"{name}: {n} rows copied")
    print(f"done: {sum(copied.values())} rows")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
