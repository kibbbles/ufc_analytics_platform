"""
Every analytics endpoint answers, checked against the live database.

A NameError or a dropped view only shows up when a route runs, so each
route is called once here.

Run from backend/:
    pytest tests/test_analytics_endpoints.py -v
"""

import os
import sys

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from api.main import app
from db.database import engine


def _any_fighter_id():
    with engine.connect() as c:
        return c.execute(text("SELECT fighter_id FROM fight_stats WHERE fighter_id IS NOT NULL LIMIT 1")).scalar()


@pytest.mark.parametrize("path", [
    "/api/v1/analytics/style-evolution",
    "/api/v1/analytics/style-evolution?weight_class=Lightweight",
    "/api/v1/analytics/betting-insights/picks",
])
def test_analytics_route_answers(path):
    assert TestClient(app).get(path).status_code == 200


def test_fighter_endurance_answers():
    r = TestClient(app).get(f"/api/v1/analytics/fighter-endurance/{_any_fighter_id()}")
    assert r.status_code == 200
