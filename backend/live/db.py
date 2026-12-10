"""live/db.py - the poller's database engine.

Normally the app's own engine (db.database), on the public schema. With
settings.live_db_schema set, a separate small engine whose every connection
has search_path set to that one schema and nothing else, so an end-to-end test
reads and writes only its own copies of the tables. A table missing from that
schema is an error, never a silent read of production's.
"""

from __future__ import annotations

import re

from sqlalchemy import create_engine, event

from core.config import settings
from db import database

SCHEMA_RE = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")


def schema_engine(schema: str):
    if not SCHEMA_RE.match(schema) or schema == "public":
        raise ValueError(f"LIVE_DB_SCHEMA must be a lower-case schema name other than public, got {schema!r}")
    eng = create_engine(database.engine.url, pool_pre_ping=True, pool_size=2, max_overflow=0,
                        connect_args={"connect_timeout": 10, "options": "-c client_encoding=utf8"})

    @event.listens_for(eng, "connect")
    def _set_path(dbapi_conn, _record):
        cur = dbapi_conn.cursor()
        cur.execute(f"SET search_path TO {schema}")
        cur.close()
        dbapi_conn.commit()

    return eng


engine = schema_engine(settings.live_db_schema) if settings.live_db_schema else database.engine
