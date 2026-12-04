"""Shared setup for the live-database tests.

Each pipeline-check run shares the Supabase pooler's 15-client session limit
with other runs and with production, so a test run holds at most one
connection per engine. Both settings are read when the app and db.database are
first imported, so they are set here at import, not in a fixture; an explicit
value in the environment wins.

- DB_MINIMAL_POOL: one connection per engine and no overflow (core/config.py).
- SKIP_CACHE_WARMUP: tests that start the app do not warm its caches in a
  background thread, whose queries would run beside the tests'. Each cache is
  built on its first request instead, through that request's connection.
"""

import os

os.environ.setdefault("DB_MINIMAL_POOL", "1")
os.environ.setdefault("SKIP_CACHE_WARMUP", "1")

import pytest  # noqa: E402


@pytest.fixture
def close_idle():
    """Close both engines' idle pooled connections. Call it just before the test
    opens a connection outside the pool (the chatbot's own, or a subprocess's),
    so the pool's idle ones do not count on top of it."""
    from db.database import engine, read_engine

    def close() -> None:
        engine.dispose()
        read_engine.dispose()

    return close
