"""A draw or no contest has no winner, and a pick on one is wrong, for the model and for Vegas."""

from api.v1.scorecard_stats import _vegas_counts
from scraper.archive_completed_predictions import score_pick


def test_a_draw_or_no_contest_is_a_wrong_pick():
    # fight_results.fighter_id is the first fighter in a draw; the pick on them must not score as right.
    assert score_pick("A", None, "D/D") is False
    assert score_pick("A", None, "NC/NC") is False


def test_a_win_scores_on_the_winner_and_a_missing_result_stays_pending():
    assert score_pick("A", "A", "W/L") is True
    assert score_pick("A", "B", "L/W") is False
    assert score_pick("A", None, None) is None


def test_vegas_and_the_model_are_both_wrong_on_a_draw():
    draw = {"implied_prob_a": 0.7, "win_prob_a": 0.6, "fighter_a_id": "A", "actual_winner_id": None}
    b_upset = {"implied_prob_a": 0.7, "win_prob_a": 0.3, "fighter_a_id": "A", "actual_winner_id": "B"}
    assert _vegas_counts([draw]) == {"n": 1, "vc": 0, "mc": 0, "dc": 0, "dcc": 0}
    assert _vegas_counts([b_upset]) == {"n": 1, "vc": 0, "mc": 1, "dc": 1, "dcc": 1}
