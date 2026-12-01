"""A value built from the database, served from memory, rebuilt in the background.

The first build runs at startup (api/main.py warm_caches, which the Cloud Run
startup probe waits on). After that a request never waits: once the value is
older than its time limit, the request gets the old value and starts one
background rebuild. Only a request that arrives before the first build has
finished builds it, and a second such request waits for that build.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Callable, Generic, TypeVar

from sqlalchemy.engine import Connection

T = TypeVar("T")
logger = logging.getLogger(__name__)


class WarmCache(Generic[T]):
    def __init__(self, name: str, seconds: float, build: Callable[[Connection], T]):
        self.name = name
        self.seconds = seconds
        self._build_fn = build
        self._lock = threading.Lock()   # guards the fields below
        self._build = threading.Lock()  # one build at a time
        self._value: T | None = None
        self._at = 0.0
        self._refreshing = False

    def _rebuild(self, conn: Connection, started: float) -> T:
        with self._build:
            with self._lock:
                if self._value is not None and self._at >= started:
                    return self._value  # another thread built it while this one waited
            value = self._build_fn(conn)
            with self._lock:
                self._value, self._at = value, time.time()
            return value

    def warm(self) -> None:
        """Build now, in the calling thread (startup, and background refreshes)."""
        from db.database import read_engine
        try:
            with read_engine.connect() as conn:
                self._rebuild(conn, time.time())
        except Exception:
            logger.exception("%s cache rebuild failed", self.name)
        finally:
            with self._lock:
                self._refreshing = False

    def get(self, connect: Callable[[], Connection]) -> T:
        """The value. `connect` is called only when this request has to build it,
        so a request the cache answers checks out no database connection."""
        with self._lock:
            have = self._value is not None
            if have and time.time() - self._at >= self.seconds and not self._refreshing:
                self._refreshing = True
                threading.Thread(target=self.warm, daemon=True).start()
            if have:
                return self._value  # type: ignore[return-value]
        return self._rebuild(connect(), 0.0)

    def clear(self) -> None:
        """Forget the value (tests)."""
        with self._lock:
            self._value, self._at = None, 0.0
