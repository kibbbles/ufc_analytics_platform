"""Database connection and session management.

Provides engine, SessionLocal, and Base for use across the application
and scraper scripts. Configuration is read from core.config.settings
(which loads DATABASE_URL from .env).

The canonical FastAPI request-scoped get_db() dependency lives in
api/dependencies.py. This module exposes get_db_engine() for scripts
that need the engine directly.
"""

import logging

from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

from core.config import settings

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# URL normalisation — SQLAlchemy requires "postgresql://", not "postgres://"
# ---------------------------------------------------------------------------

_db_url = settings.database_url
if _db_url and _db_url.startswith("postgres://"):
    _db_url = _db_url.replace("postgres://", "postgresql://", 1)

if not _db_url:
    logger.warning("DATABASE_URL is not set — engine will not be usable")
else:
    logger.debug("DATABASE_URL loaded")

# ---------------------------------------------------------------------------
# Engine
# Note: pool_pre_ping re-validates connections before use, which avoids
# stale-connection errors after Supabase's idle timeout.
# ---------------------------------------------------------------------------

engine = create_engine(
    _db_url or "postgresql://",   # placeholder keeps create_engine from raising at import
    pool_pre_ping=True,
    pool_size=10,
    max_overflow=20,
    connect_args={
        "connect_timeout": 10,
        "options": "-c client_encoding=utf8",
    },
)

# ---------------------------------------------------------------------------
# Session factory and ORM base
# ---------------------------------------------------------------------------

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


# Read-only engine for the API. The scrapers write, so they keep `engine`.
#
# AUTOCOMMIT drops the BEGIN before a request's first statement and the
# ROLLBACK when its session closes: a one-query request went from 4 round
# trips to 2 (pre-ping and the query), measured 2026-12-01. Postgres's default
# READ COMMITTED already gives every statement its own snapshot, so endpoints
# that run several queries lose no consistency.
#
# default_transaction_read_only is set when the connection opens, so the
# server refuses a write through this engine, including one in an explicit
# transaction. A session can still SET it off, so this guards the API's own
# code. It is no defense against SQL the API did not write (the chatbot's).
read_engine = create_engine(
    _db_url or "postgresql://",
    isolation_level="AUTOCOMMIT",
    pool_pre_ping=True,
    pool_size=10,
    max_overflow=20,
    connect_args={
        "connect_timeout": 10,
        "options": "-c client_encoding=utf8 -c default_transaction_read_only=on",
    },
)

ReadSessionLocal = sessionmaker(autoflush=False, bind=read_engine)

Base = declarative_base()


def get_db_engine():
    """Return the shared engine (used by scraper scripts)."""
    return engine