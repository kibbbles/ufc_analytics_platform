"""
Betting picks, checked against the live database.

The betting page computes every strategy from these rows, so they must be
exactly the settled live picks with pre-fight odds and a prediction: no backfill, no fight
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
              AND win_prob_a IS NOT NULL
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


def test_height_reach_and_age_cover_every_pick():
    """These come from the fighter table, so they never depend on which
    features an archived model version happened to keep."""
    picks = _picks()
    with engine.connect() as c:
        tott = {fid: (h, r) for fid, h, r in c.execute(text(
            "SELECT fighter_id, height_inches, reach_inches FROM fighter_tott"))}
    for p in picks:
        a, b = tott.get(p["fighter_a_id"]), tott.get(p["fighter_b_id"])
        if a and b and a[0] is not None and b[0] is not None:
            assert p["height_diff_inches"] == round(float(a[0]) - float(b[0]), 1)
        if a and b and a[1] is not None and b[1] is not None:
            assert p["reach_diff_inches"] == round(float(a[1]) - float(b[1]), 1)
    assert sum(p["height_diff_inches"] is not None for p in picks) > 0.9 * len(picks)
    assert sum(p["reach_diff_inches"] is not None for p in picks) > 0.9 * len(picks)
    assert sum(p["age_diff_years"] is not None for p in picks) > 0.9 * len(picks)


def test_each_fighters_situation_matches_their_previous_fight():
    """Layoff, KO loss and debut agree with the fighter's last UFC fight before
    the bout, found with the wins-and-losses OR pattern."""
    picks = _picks()
    last_fight = text("""
        SELECT e.date_proper, fr."METHOD", (fr.fighter_id = :f) AS won
        FROM fight_results fr JOIN event_details e ON e.id = fr.event_id
        WHERE (fr.fighter_id = :f OR fr.opponent_id = :f) AND e.date_proper < :d
        ORDER BY e.date_proper DESC LIMIT 1
    """)
    with engine.connect() as c:
        for p in picks[::15]:
            for side in "ab":
                row = c.execute(last_fight, {"f": p[f"fighter_{side}_id"], "d": p["event_date"]}).first()
                if row is None:
                    assert p[f"ufc_debut_{side}"] and p[f"layoff_days_{side}"] is None
                    continue
                assert not p[f"ufc_debut_{side}"]
                assert p[f"layoff_days_{side}"] == (date.fromisoformat(p["event_date"]) - row[0]).days
                assert p[f"ko_loss_last_{side}"] == (not row[2] and (row[1] or "").startswith("KO/TKO"))
    assert any(p["is_main_event"] for p in picks) and not all(p["is_main_event"] for p in picks)


def test_weight_moves_compare_divisions_on_one_ladder():
    move = betting_picks.weight_move
    assert move("Welterweight", "Lightweight") == 1
    assert move("Lightweight", "Welterweight") == -1
    assert move("Lightweight", "Lightweight") == 0
    assert move("Women's Bantamweight", "Women's Flyweight") == 1
    # Off the ladder, or across men's and women's divisions: unknown, never a guess.
    assert move("Catch Weight", "Lightweight") is None
    assert move("Lightweight", "Open Weight") is None
    assert move("Women's Flyweight", "Flyweight") is None
    assert move(None, "Lightweight") is None


def test_picks_count_the_same_fights_as_the_home_page_baseline():
    """The home page compares the model with Vegas on "N live fights with odds"; the betting page must use the same N."""
    summary = TestClient(app).get("/api/v1/past-predictions").json()["summary"]
    picks = _picks()
    assert len(picks) == summary["baseline_sample"]
    assert all(p["win_prob_a"] is not None and p["model_picked_a"] is not None for p in picks)
