"""
/health/ready holds Cloud Run traffic until the caches are warm.

Run from backend/:
    pytest tests/test_health_ready.py -v
"""

import os
import sys

from fastapi.testclient import TestClient

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from api.main import app
from core import readiness
from core.config import settings


def test_ready_answers_503_until_the_caches_are_warm():
    readiness.caches_warmed.clear()
    client = TestClient(app)  # no lifespan, so nothing warms in the background
    assert client.get("/health/ready").status_code == 503
    readiness.caches_warmed.set()
    assert client.get("/health/ready").status_code == 200


def test_startup_warms_the_caches_and_turns_ready(monkeypatch):
    # The other tests skip the warm-up (conftest.py); this one is about it.
    monkeypatch.setattr(settings, "skip_cache_warmup", False)
    readiness.caches_warmed.clear()
    with TestClient(app) as client:  # runs the lifespan, which starts the warm-up
        assert readiness.caches_warmed.wait(timeout=120)
        assert client.get("/health/ready").status_code == 200
