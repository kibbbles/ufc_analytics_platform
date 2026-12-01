"""
The API reads through its own engine: autocommit, so a request sends no BEGIN
or ROLLBACK, and read-only at the server, so a write through it fails instead
of landing. The scrapers keep the writable engine.

Every write probe creates a TEMP table, which never touches shared data even if
the guard were gone - the test fails instead.

Run from backend/:
    pytest tests/test_read_only_engine.py -v
"""

import os
import sys

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from api.dependencies import get_db  # noqa: E402
from db.database import ReadSessionLocal, SessionLocal  # noqa: E402

WRITE = "CREATE TEMP TABLE read_only_probe (x int)"


def test_api_sessions_send_no_begin():
    db = next(get_db())
    try:
        db.execute(text("SELECT 1"))
        assert db.connection().connection.dbapi_connection.autocommit is True
    finally:
        db.close()


def test_api_session_refuses_a_write():
    db = ReadSessionLocal()
    try:
        with pytest.raises(DBAPIError, match="read-only transaction"):
            db.execute(text(WRITE))
    finally:
        db.close()


def test_explicit_transaction_on_the_api_engine_is_read_only_too():
    # The chatbot runs its query in a real transaction to carry a timeout.
    db = ReadSessionLocal()
    try:
        conn = db.connection(execution_options={"isolation_level": "READ COMMITTED"})
        assert conn.execute(text("SHOW transaction_read_only")).scalar() == "on"
        with pytest.raises(DBAPIError, match="read-only transaction"):
            conn.execute(text(WRITE))
    finally:
        db.rollback()
        db.close()


def test_scraper_engine_still_writes():
    db = SessionLocal()
    try:
        db.execute(text(WRITE))  # temp table, rolled back below
    finally:
        db.rollback()
        db.close()
