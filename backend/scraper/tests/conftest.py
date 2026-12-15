"""
conftest.py for backend/scraper/tests/

These are unit tests: none may reach the real database. Each test that needs
one swaps a fake engine (a MagicMock, an in-memory SQLite engine) onto the
module under test.

The guard below makes that a rule: during a test in this directory, opening a
PostgreSQL connection fails the test. It is an autouse fixture, so it applies
only to tests under this directory. It used to be a MagicMock installed in
sys.modules["db.database"] at import, which also replaced the database for
backend/tests whenever both suites ran in one pytest command (issue #13).
"""

import os
import sys

import pytest
from sqlalchemy.engine import Engine

# Add backend/ to sys.path (same as the scraper scripts do themselves).
_backend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _backend_dir not in sys.path:
    sys.path.insert(0, _backend_dir)


def _guarded(method):
    def guard(self, *args, **kwargs):
        if self.url.get_backend_name() == "postgresql":
            raise RuntimeError(
                "a scraper unit test tried to connect to PostgreSQL; "
                "patch a fake engine onto the module under test"
            )
        return method(self, *args, **kwargs)
    return guard


@pytest.fixture(autouse=True)
def no_real_database(monkeypatch):
    monkeypatch.setattr(Engine, "connect", _guarded(Engine.connect))
    monkeypatch.setattr(Engine, "raw_connection", _guarded(Engine.raw_connection))
