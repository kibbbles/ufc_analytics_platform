"""
Pre-fight traits of a bout: the shared builder, and the traits on each
upcoming bout in GET /upcoming/events/{id}.

A Betting Insights strategy reads these to decide its bets. The Upcoming page
and the Betting Insights page must read the same thing for the same bout, so
one function builds both, and an upcoming bout's traits must be the ones its
settled pick will have once it is archived.

The tests marked live read the production database, like test_betting_picks.py.

Run from backend/:
    pytest tests/test_bout_traits.py -v
"""

import os
import re
import sys
from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from analytics import betting_picks, bout_traits, style_profile
from analytics.pre_fight_traits import win_streaks
from api.main import app
from db.database import engine

TRAIT_KEYS = {
    "is_main_event", "age_diff_years", "reach_diff_inches", "height_diff_inches", "win_streak_diff",
    "ufc_debut_a", "ufc_debut_b", "layoff_days_a", "layoff_days_b", "ko_loss_last_a", "ko_loss_last_b",
    "weight_move_a", "weight_move_b", "style",
}


def _bout(**kw):
    """One upcoming bout's row as the query and fill_before leave it."""
    return {
        "fight_id": "U1", "event_date": date(2026, 12, 12), "weight_class": "Lightweight", "division": "Lightweight",
        "fighter_a_id": "A", "fighter_b_id": "B", "is_main_event": True,
        "features_json": {"diff_age_at_fight": 1900.0},
        "height_a_inches": 70.0, "height_b_inches": 71.0, "reach_a_inches": 74.0, "reach_b_inches": None,
        "win_streak_a": 3, "win_streak_b": 1, "traits_source": "snapshot",
        "dob_a": None, "dob_b": None,
        "last_date_a": date(2026, 6, 1), "last_wc_a": "Featherweight", "ko_loss_a": False,
        "last_date_b": None, "last_wc_b": None, "ko_loss_b": None,
        **kw,
    }


# --- The shared builder ---------------------------------------------------------

def test_traits_are_the_settled_pick_fields():
    assert set(bout_traits.traits(_bout(), None)) == TRAIT_KEYS
    assert TRAIT_KEYS < set(betting_picks.to_pick({
        **_bout(), "fight_id": "F", "event_name": "E", "fighter_a_name": "a", "fighter_b_name": "b",
        "actual_winner_id": "A", "actual_method": "KO/TKO", "predicted_winner_id": "A",
        "is_title_fight": False, "win_prob_a": 0.6, "confidence": 0.2,
        "odds_a": -150, "odds_b": 130, "implied_prob_a": 0.6, "implied_prob_b": 0.4,
    }, None))


def test_traits_of_an_upcoming_bout():
    t = bout_traits.traits(_bout(), {"striking_offense": [80, 20]})
    assert t["is_main_event"] is True
    assert t["age_diff_years"] == 5.2                       # the model's own age input
    assert t["height_diff_inches"] == -1.0
    assert t["reach_diff_inches"] is None                   # B's reach unknown: no gap
    assert t["win_streak_diff"] == 2.0
    assert (t["ufc_debut_a"], t["layoff_days_a"], t["weight_move_a"]) == (False, 194, 1)
    assert (t["ufc_debut_b"], t["layoff_days_b"], t["weight_move_b"]) == (True, None, None)
    assert t["style"] == {"striking_offense": [80, 20]}


def test_age_falls_back_to_dates_of_birth_and_card_order_can_be_unknown():
    t = bout_traits.traits(_bout(features_json=None, dob_a=date(1990, 1, 1), dob_b=date(1992, 1, 1),
                                 is_main_event=None), None)
    assert t["age_diff_years"] == 2.0
    assert t["is_main_event"] is None


def test_an_archived_bout_keeps_the_traits_it_had_while_upcoming():
    """The archive copies the stored values with traits_source 'snapshot', so the
    settled pick reads the same traits the Upcoming page showed."""
    upcoming = bout_traits.traits(_bout(), {"finishing": [60, 40]})
    settled = betting_picks.to_pick({
        **_bout(), "fight_id": "F", "event_name": "E", "fighter_a_name": "a", "fighter_b_name": "b",
        "actual_winner_id": "B", "actual_method": "Decision", "predicted_winner_id": "A",
        "is_title_fight": False, "win_prob_a": 0.6, "confidence": 0.2,
        "odds_a": -150, "odds_b": 130, "implied_prob_a": 0.6, "implied_prob_b": 0.4,
    }, {"finishing": [60, 40]})
    assert {k: settled[k] for k in TRAIT_KEYS} == upcoming


def test_no_bout_query_reads_height_or_reach_from_todays_fighter_table():
    # fighter_tott's columns, not the stored height_a_inches and the like.
    for sql in (bout_traits.with_context("SELECT 1"), betting_picks._PICKS_SQL):
        assert not re.search(r"(height|reach)_inches", sql)


# --- Upcoming bouts, against the live database ----------------------------------

def _card():
    with engine.connect() as c:
        event = c.execute(text("""
            SELECT ue.id FROM upcoming_events ue
            JOIN upcoming_fights uf ON uf.event_id = ue.id AND NOT COALESCE(uf.archived, FALSE)
            WHERE ue.date_proper >= CURRENT_DATE
              AND uf.fighter_a_id IS NOT NULL AND uf.fighter_b_id IS NOT NULL
            GROUP BY ue.id, ue.date_proper ORDER BY ue.date_proper LIMIT 1
        """)).scalar()
    if event is None:
        pytest.skip("no upcoming card with known fighters")
    r = TestClient(app).get(f"/api/v1/upcoming/events/{event}")
    assert r.status_code == 200
    return r.json()


def test_every_bout_with_both_fighters_known_has_traits():
    card = _card()
    for f in card["fights"]:
        known = f["fighter_a_id"] is not None and f["fighter_b_id"] is not None
        assert (f["traits"] is not None) == known, f["id"]
        if known:
            assert set(f["traits"]) == TRAIT_KEYS
    mains = [f for f in card["fights"] if f["traits"] and f["traits"]["is_main_event"]]
    assert len(mains) <= 1
    if mains:
        assert mains[0]["id"] == card["fights"][0]["id"]   # the card lists the main event first


def test_upcoming_traits_match_the_fighters_records_before_the_event():
    """Layoff, KO loss, debut and win streak from results before the event,
    style from fights before it, as the settled picks compute them."""
    card = _card()
    d = date.fromisoformat(card["event_date"])
    last_fight = text("""
        SELECT e.date_proper, fr."METHOD", (fr.fighter_id = :f) AS won
        FROM fight_results fr JOIN event_details e ON e.id = fr.event_id
        WHERE (fr.fighter_id = :f OR fr.opponent_id = :f) AND e.date_proper < :d
        ORDER BY e.date_proper DESC LIMIT 1
    """)
    with engine.connect() as c:
        for f in card["fights"]:
            t = f["traits"]
            if t is None:
                continue
            for side in "ab":
                row = c.execute(last_fight, {"f": f[f"fighter_{side}_id"], "d": d}).first()
                if row is None:
                    assert t[f"ufc_debut_{side}"] and t[f"layoff_days_{side}"] is None
                    continue
                assert not t[f"ufc_debut_{side}"]
                assert t[f"layoff_days_{side}"] == (d - row[0]).days
                assert t[f"ko_loss_last_{side}"] == (not row[2] and (row[1] or "").startswith("KO/TKO"))
            streaks = win_streaks(c, [(f["fighter_a_id"], d), (f["fighter_b_id"], d)])
            assert t["win_streak_diff"] == streaks[(f["fighter_a_id"], d)] - streaks[(f["fighter_b_id"], d)]
            prof = style_profile.style_profile(c, f["weight_class"], (f["fighter_a_id"], f["fighter_b_id"]), as_of=d)
            assert t["style"] == (None if not prof else {ax["key"]: [ax["pct_a"], ax["pct_b"]] for ax in prof["axes"]})


def test_ufc_335_main_event_traits():
    """Oliveira vs. Lopes: the main event, Lopes up from featherweight."""
    r = TestClient(app).get("/api/v1/upcoming/events/PV7G94")
    if r.status_code == 404:
        pytest.skip("UFC 335 is no longer listed")
    bout = next((f for f in r.json()["fights"] if f["fighter_b_name"] == "Diego Lopes"), None)
    if bout is None or bout["traits"] is None:
        pytest.skip("Oliveira vs. Lopes is no longer on the card")
    t = bout["traits"]
    assert t["is_main_event"] is True
    assert t["weight_move_b"] == 1
    assert t["age_diff_years"] > 0             # Oliveira is the older
    assert not t["ufc_debut_a"] and not t["ufc_debut_b"]


def test_a_bout_without_both_fighters_known_has_no_traits_and_a_new_bout_is_built_on_the_spot():
    with engine.connect() as c:
        bout = c.execute(text("""
            SELECT uf.id, uf.fighter_a_id, uf.fighter_b_id FROM upcoming_fights uf
            JOIN upcoming_events ue ON ue.id = uf.event_id
            WHERE NOT COALESCE(uf.archived, FALSE) AND ue.date_proper >= CURRENT_DATE
              AND uf.fighter_a_id IS NOT NULL AND uf.fighter_b_id IS NOT NULL
            LIMIT 1
        """)).mappings().first()
        if bout is None:
            pytest.skip("no upcoming bout with known fighters")
        bout_traits.clear_cache()
        got = bout_traits.upcoming_traits(c, [dict(bout), {"id": "X", "fighter_a_id": None, "fighter_b_id": "B"}])
        assert got["X"] is None
        assert set(got[bout["id"]]) == TRAIT_KEYS
        # A bout the cache has not seen (a card scraped since the last rebuild).
        cached = bout_traits._cache.get(lambda: c)
        del cached[bout["id"]]
        assert bout_traits.upcoming_traits(c, [dict(bout)])[bout["id"]] == got[bout["id"]]
        bout_traits.clear_cache()


def test_the_card_is_served_from_the_cache_without_rebuilding():
    _card()   # builds the cache
    calls = []
    original = bout_traits._cache._build_fn
    bout_traits._cache._build_fn = lambda conn: calls.append(1) or original(conn)
    try:
        _card()
    finally:
        bout_traits._cache._build_fn = original
    assert calls == []
