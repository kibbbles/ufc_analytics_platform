"""
Round stats on the fight detail endpoint, checked against the live database.

fight_stats stores ROUND as "Round 1" for most fights and as a bare "1" for
some. The endpoint returns both, numbered, one row per fighter per round.

Run from backend/:
    pytest tests/test_fight_detail_stats.py -v
"""

import os
import sys

from fastapi.testclient import TestClient
from sqlalchemy import text

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from api.main import app
from db.database import engine

client = TestClient(app)


def _fight_with_label(pattern: str) -> tuple[str, int]:
    """A fight whose every round label matches pattern, and its row count."""
    with engine.connect() as c:
        return c.execute(text("""
            SELECT fight_id, COUNT(*)
            FROM fight_stats
            WHERE fight_id IS NOT NULL
            GROUP BY fight_id
            HAVING bool_and("ROUND" ~ :pattern)
            ORDER BY fight_id
            LIMIT 1
        """), {"pattern": pattern}).one()


def test_worded_round_labels_are_returned():
    fight_id, n = _fight_with_label('^Round [0-9]+$')
    stats = client.get(f"/api/v1/fights/{fight_id}").json()["stats"]
    assert len(stats) == n
    assert all(isinstance(s["round"], int) and s["round"] >= 1 for s in stats)


def test_bare_round_labels_are_returned():
    fight_id, n = _fight_with_label('^[0-9]+$')
    stats = client.get(f"/api/v1/fights/{fight_id}").json()["stats"]
    assert len(stats) == n


def test_rounds_are_in_order_per_fighter():
    fight_id, _ = _fight_with_label('^Round [0-9]+$')
    stats = client.get(f"/api/v1/fights/{fight_id}").json()["stats"]
    keys = [(s["fighter_id"] or "", s["round"]) for s in stats]
    assert keys == sorted(keys)


def test_sakuraba_silveira_bouts_each_have_their_own_round():
    """Issue #50: each bout of the 1997 rematch holds its own round 1."""
    for fight_id, sig_landed in (("2750ac58", {0, 4}), ("ec1bda9a", {1})):
        stats = client.get(f"/api/v1/fights/{fight_id}").json()["stats"]
        assert len(stats) == 2
        assert {s["round"] for s in stats} == {1}
        assert {s["sig_str_landed"] for s in stats} == sig_landed
