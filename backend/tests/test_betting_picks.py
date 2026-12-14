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
import re
import sys
from datetime import date

from fastapi.testclient import TestClient
from sqlalchemy import text

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from analytics import betting_picks, bout_traits, style_profile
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


def test_height_and_reach_are_from_before_the_fight():
    """Each gap is one known before the bout: never one the model saw as
    unknown, and never a value from a profile it cannot vouch for. Most picks
    still have one, and every pick has an age gap."""
    picks = {p["fight_id"]: p for p in _picks()}
    with engine.connect() as c:
        rows = c.execute(text("""
            SELECT DISTINCT ON (fight_id) fight_id, features_json, traits_source,
                   height_a_inches, height_b_inches, reach_a_inches, reach_b_inches
            FROM scored_predictions WHERE prediction_source = 'pre_fight_archive'
            ORDER BY fight_id
        """)).mappings().all()
    checked = 0
    for r in rows:
        p = picks.get(r["fight_id"])
        if p is None:
            continue
        f = r["features_json"] or {}
        for kind in ("height", "reach"):
            gap = p[f"{kind}_diff_inches"]
            stored = (r[f"{kind}_a_inches"], r[f"{kind}_b_inches"])
            if r["traits_source"] != "snapshot" and f"{kind}_diff_inches" in f:
                if f[f"{kind}_diff_inches"] is None:
                    assert gap is None, (r["fight_id"], kind)
                checked += 1
            elif None in stored:
                assert gap is None, (r["fight_id"], kind)
    assert checked
    picks = list(picks.values())
    assert sum(p["height_diff_inches"] is not None for p in picks) > 0.85 * len(picks)
    assert sum(p["reach_diff_inches"] is not None for p in picks) > 0.85 * len(picks)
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
    move = bout_traits.weight_move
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
    """The home page compares the model with Vegas on "N live fights with odds"; the betting page
    covers the same N: its picks plus the draws and no contests it reports as refunded."""
    client = TestClient(app)
    summary = client.get("/api/v1/past-predictions").json()["summary"]
    body = client.get("/api/v1/analytics/betting-insights/picks").json()
    picks = _picks()
    assert len(body["picks"]) == len(picks)
    assert len(picks) + body["refunded"] == summary["baseline_sample"]
    assert body["refunded"] > 0
    assert all(p["win_prob_a"] is not None and p["model_picked_a"] is not None for p in picks)


# --- Traits as they stood before the fight (migration 022) ---------------------

def _row(**kw):
    return {"traits_source": "streak_recomputed", "height_a_inches": None, "height_b_inches": None,
            "reach_a_inches": None, "reach_b_inches": None, **kw}


def test_a_snapshot_decides_height_and_reach():
    r = _row(traits_source="snapshot", height_a_inches=73.0, height_b_inches=71.0,
             reach_a_inches=None, reach_b_inches=70.0)
    f = {"height_diff_inches": -9.0, "reach_diff_inches": 9.0}
    assert bout_traits._gap_before(r, f, "height") == 2.0
    # Unknown before the fight stays unknown, whatever the fighter table says now.
    assert bout_traits._gap_before(r, f, "reach") is None


def test_without_a_snapshot_the_model_inputs_decide_even_when_unknown():
    r = _row()
    assert bout_traits._gap_before(r, {"reach_diff_inches": 1.25}, "reach") == 1.2
    assert bout_traits._gap_before(r, {"height_diff_inches": None}, "height") is None


def test_an_older_row_uses_values_proven_before_the_fight_or_none():
    proven = _row(height_a_inches=70.0, height_b_inches=72.0)
    assert bout_traits._gap_before(proven, {}, "height") == -2.0
    # Not in the model inputs and not proven: unknown, so no strategy bets on it.
    assert bout_traits._gap_before(proven, {}, "reach") is None


def test_picks_never_read_height_or_reach_from_todays_fighter_table():
    # fighter_tott's columns, not the stored height_a_inches and the like.
    assert not re.search(r"(height|reach)_inches", betting_picks._PICKS_SQL)


def test_the_stored_streaks_replace_the_model_input():
    base = {"fighter_a_id": "A", "fighter_b_id": "B", "actual_winner_id": "A",
            "fighter_a_name": "a", "fighter_b_name": "b", "fight_id": "F", "event_name": "E",
            "event_date": date(2026, 5, 1), "weight_class": "Lightweight",
            "is_title_fight": False, "actual_method": "KO/TKO", "predicted_winner_id": "A",
            "win_prob_a": 0.6, "confidence": 0.2, "odds_a": -150, "odds_b": 130,
            "implied_prob_a": 0.6, "implied_prob_b": 0.4,
            "features_json": {"win_streak_diff": 3.0}}
    assert betting_picks.to_pick(base, None)["win_streak_diff"] == 3.0
    stored = {**base, "win_streak_a": 1, "win_streak_b": 2}
    assert betting_picks.to_pick(stored, None)["win_streak_diff"] == -1.0


def test_win_streaks_count_results_before_the_date():
    """Fixed results from the live database: a no contest is skipped, a draw
    ends the streak, the day of the fight itself does not count."""
    from analytics.pre_fight_traits import win_streaks
    with engine.connect() as c:
        ids = dict(c.execute(text("""
            SELECT "FIRST" || ' ' || "LAST", id FROM fighter_details
            WHERE "URL" IN ('http://ufcstats.com/fighter-details/787bb1f087ccff8a',
                            'http://ufcstats.com/fighter-details/06626b6287e1ae1e')
        """)).all())
        got = win_streaks(c, [
            (ids["Ciryl Gane"], date(2026, 11, 14)),     # W, NC, W, W, then L
            (ids["Ciryl Gane"], date(2026, 6, 14)),      # before the Pereira win
            (ids["Chris Padilla"], date(2026, 8, 22)),   # last fight a draw
            ("nobody", date(2026, 1, 1)),
        ])
    assert got[(ids["Ciryl Gane"], date(2026, 11, 14))] == 3
    assert got[(ids["Ciryl Gane"], date(2026, 6, 14))] == 2
    assert got[(ids["Chris Padilla"], date(2026, 8, 22))] == 0
    assert got[("nobody", date(2026, 1, 1))] == 0


def test_every_settled_pick_has_its_streaks_from_before_the_fight():
    """After the 022 backfill every archived pick carries stored streaks, so no
    win_streak_diff comes from a model input computed before the e2e9787 fix."""
    with engine.connect() as c:
        missing = c.execute(text("""
            SELECT COUNT(*) FROM scored_predictions
            WHERE prediction_source = 'pre_fight_archive'
              AND (win_streak_a IS NULL OR win_streak_b IS NULL)
        """)).scalar()
    assert missing == 0
