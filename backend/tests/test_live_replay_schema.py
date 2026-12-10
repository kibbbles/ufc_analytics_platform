"""The replay database's upcoming_* tables must match production's, column for column.

live/replay/seed.py writes its own DDL so a replay needs nothing from
production. This keeps that DDL honest: every column it creates must exist in
production with the same type, and every production column must be in it.
Runs against the live database, read-only.
"""

import os
import re
import sys

from sqlalchemy import text

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from db.database import engine
from live.replay.seed import UPCOMING_DDL

_TYPES = {"TEXT": "text", "DATE": "date", "BOOLEAN": "boolean", "INTEGER": "integer", "TIMESTAMPTZ": "timestamp with time zone",
          "DOUBLE PRECISION": "double precision", "JSONB": "jsonb", "VARCHAR(6)": "character varying"}


def _seed_columns() -> dict[tuple[str, str], str]:
    out = {}
    for table, body in re.findall(r"CREATE TABLE (\w+) \((.*?)\n\);", UPCOMING_DDL, re.S):
        for line in body.strip().splitlines():
            m = re.match(r"\s*(\w+)\s+(DOUBLE PRECISION|VARCHAR\(6\)|\w+)", line)
            out[(table, m.group(1))] = _TYPES[m.group(2)]
    return out


def test_seed_schema_matches_production():
    seed = _seed_columns()
    with engine.connect() as c:
        prod = {(r[0], r[1]): r[2] for r in c.execute(text("""
            SELECT table_name, column_name, data_type FROM information_schema.columns
            WHERE table_schema = 'public' AND table_name IN ('upcoming_events', 'upcoming_fights', 'upcoming_predictions')
        """))}
    assert seed == prod
