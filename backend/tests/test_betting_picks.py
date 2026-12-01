"""
Betting picks, checked against the live database.

The betting page computes every strategy from these rows, so they must be
exactly the settled live picks with pre-fight odds: no backfill, no fight
twice, nothing missing, and the style percentiles must use only fights before
the bout.

Run from backend/:
    pytest tests/test_betting_picks.py -v
"""

import os
import sys
from datetime import date

from fastapi.testclient import TestClient
from sqlalchemy import text

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from analytics import betting_picks, style_profile
from api.main import app
from db.database import engine


def _picks():
    r = TestClient(app).get("/api/v1/analytics/betting-insights/picks")
    assert r.status_code == 200
    return r.json()["picks"]


def test_picks_are_exactly_the_settled_live_picks_with_odds():
    with engine.connect() as c:
        live = {fid for (fid,) in c.execute(text("""
            SELECT fight_id FROM scored_predictions
            WHERE prediction_source = 'pre_fight_archive'
              AND actual_winner_id IN (fighter_a_id, fighter_b_id)
              AND odds_a IS NOT NULL AND odds_b IS NOT NULL
              AND implied_prob_a IS NOT NULL AND implied_prob_b IS NOT NULL
        """))}
        backfill_only = {fid for (fid,) in c.execute(text("""
            SELECT fight_id FROM scored_predictions GROUP BY fight_id
            HAVING bool_and(prediction_source = 'backfill')
        """))}
    picks = _picks()
    ids = [p["fight_id"] for p in picks]
    assert len(ids) == len(set(ids)), "a fight appears twice"
    assert set(ids) == live
    assert not set(ids) & backfill_only


def test_picks_are_oldest_first_and_settle_one_side():
    picks = _picks()
    dates = [p["event_date"] for p in picks]
    assert dates == sorted(dates)
    for p in picks:
        assert isinstance(p["a_won"], bool)
        assert p["odds_a"] != 0 and p["odds_b"] != 0


def test_style_percentiles_match_the_fight_page_as_of_the_day_before():
    """A sample of picks: the percentiles equal what the fight page's style
    comparison computes for the same fighters and date."""
    picks = [p for p in _picks() if p["style"]][:5]
    assert picks
    with engine.connect() as c:
        for p in picks:
            prof = style_profile.style_profile(
                c, p["weight_class"], (p["fighter_a_id"], p["fighter_b_id"]),
                as_of=date.fromisoformat(p["event_date"]),
            )
            assert p["style"] == {ax["key"]: [ax["pct_a"], ax["pct_b"]] for ax in prof["axes"]}


def test_a_result_naming_neither_fighter_is_left_out():
    row = {"fighter_a_id": "A", "fighter_b_id": "B", "actual_winner_id": "C"}
    assert betting_picks.to_pick(row, None) is None
