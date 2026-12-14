"""
The scorecard modal's numbers come from one query plus Python
(api/v1/scorecard_stats.py), where they used to come from 16 SQL queries.

The live tests recount a section with the SQL it replaced, so a mistake in the
merged query or in the Python shows up as a mismatch. The row tests pin the
NULL handling that SQL gave and Python has to copy on purpose.

Run from backend/:
    pytest tests/test_scorecard_stats.py -v
"""

import os
import sys
import threading
import time

from sqlalchemy import text

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from api.v1.endpoints.past_predictions import _test_date_from  # noqa: E402
from api.v1.scorecard_stats import build_stats, stats_from_rows  # noqa: E402
from core.warm_cache import WarmCache  # noqa: E402
from db.database import read_engine  # noqa: E402

# The "all" section's buckets as SQL computed them before the merge.
_OLD_ALL_BUCKETS = """
    WITH best AS (
        SELECT DISTINCT ON (fight_id) confidence, is_correct
        FROM scored_predictions
        WHERE (:test_from = '' OR event_date >= CAST(:test_from AS date))
        ORDER BY fight_id,
                 CASE WHEN prediction_source = 'pre_fight_archive' THEN 0 ELSE 1 END
    )
    SELECT CASE WHEN confidence >= 0.30 THEN '30%+'
                WHEN confidence >= 0.20 THEN '20-30%'
                WHEN confidence >= 0.10 THEN '10-20%'
                ELSE 'Under 10%' END AS bucket,
           COUNT(*) AS fights,
           SUM(CASE WHEN is_correct THEN 1 ELSE 0 END)::int AS correct
    FROM best
    WHERE confidence IS NOT NULL AND is_correct IS NOT NULL
    GROUP BY bucket
    ORDER BY MIN(confidence) DESC
"""

# The live vs-Vegas totals as SQL computes them: every date, no test window.
# Settled fights include draws and no contests (migration 024): no winner, so
# both comparisons are NULL and neither side counts as right.
_OLD_VEGAS_PRE_FIGHT = """
    SELECT COUNT(*) AS n,
           SUM(CASE WHEN (implied_prob_a > 0.5 AND actual_winner_id = fighter_a_id)
                      OR (implied_prob_a <= 0.5 AND actual_winner_id != fighter_a_id)
                    THEN 1 ELSE 0 END) AS vegas_correct,
           SUM(CASE WHEN (win_prob_a >= 0.5 AND actual_winner_id = fighter_a_id)
                      OR (win_prob_a < 0.5 AND actual_winner_id != fighter_a_id)
                    THEN 1 ELSE 0 END) AS model_correct
    FROM scored_predictions
    WHERE prediction_source = 'pre_fight_archive'
      AND implied_prob_a IS NOT NULL AND is_correct IS NOT NULL
      AND win_prob_a IS NOT NULL
"""


def test_all_section_buckets_match_the_sql_they_replaced():
    with read_engine.connect() as conn:
        test_from = _test_date_from()
        old = conn.execute(text(_OLD_ALL_BUCKETS), {"test_from": test_from}).mappings().all()
        new = build_stats(conn, test_from).all.conf_buckets
    assert [(r["bucket"], r["fights"], r["correct"]) for r in old] == [
        (b.label, b.fights, b.correct) for b in new
    ]
    assert sum(b.fights for b in new) > 0


def test_live_vs_vegas_totals_match_the_sql_they_replaced():
    with read_engine.connect() as conn:
        old = conn.execute(text(_OLD_VEGAS_PRE_FIGHT)).mappings().one()
        new = build_stats(conn, _test_date_from()).vegas_pre_fight
    assert new is not None and new.sample_size == old["n"] > 0
    assert round(new.vegas_accuracy * new.sample_size) == old["vegas_correct"]
    assert round(new.model_accuracy * new.sample_size) == old["model_correct"]


def _row(**over):
    r = {
        "prediction_source": "pre_fight_archive", "confidence": 0.25, "is_correct": True,
        "weight_class": "Lightweight", "win_prob_a": 0.6, "win_prob_b": 0.4,
        "implied_prob_a": 0.55, "actual_winner_id": "A", "fighter_a_id": "A",
        "in_test": True, "is_best": True, "is_best_test": True,
    }
    r.update(over)
    return r


def test_vegas_buckets_put_a_missing_confidence_under_10_and_first():
    # SQL's CASE sent NULL to its ELSE branch, and ORDER BY MIN(confidence) DESC
    # puts a bucket with no confidence first.
    stats = stats_from_rows([_row(confidence=None), _row(confidence=0.35)])
    labels = [b.label for b in stats.vegas_pre_fight.by_conviction]
    assert labels == ["Under 10%", "30%+"]


def test_a_missing_fighter_a_counts_toward_neither_side_being_right():
    stats = stats_from_rows([_row(fighter_a_id=None)])
    v = stats.vegas_pre_fight
    assert v.sample_size == 1
    assert v.vegas_accuracy == 0.0 and v.model_accuracy == 0.0


def test_sections_use_their_own_windows_and_dedup():
    rows = [
        _row(),                                                        # live, in the window
        _row(prediction_source="backfill", is_best=False, is_best_test=False),  # same fight
        _row(in_test=False, is_best_test=False, confidence=0.05),      # live, before the window
    ]
    stats = stats_from_rows(rows)
    assert sum(b.fights for b in stats.all.conf_buckets) == 1          # deduped, windowed
    assert sum(b.fights for b in stats.pre_fight.conf_buckets) == 1    # windowed
    assert stats.vegas_pre_fight.sample_size == 2                      # every date
    assert stats.vegas.sample_size == 2                                # deduped, every date


def test_cache_serves_the_old_value_while_one_rebuild_runs():
    calls = []
    release = threading.Event()

    def build(conn):
        calls.append(time.time())
        if len(calls) > 1:
            release.wait(5)
        return len(calls)

    cache = WarmCache("test", seconds=0.01, build=build)
    assert cache.get(lambda: None) == 1  # first request builds
    time.sleep(0.02)
    # Stale now: every request gets the old value at once, and one rebuild starts.
    assert [cache.get(lambda: None) for _ in range(5)] == [1] * 5
    release.set()
    for _ in range(100):
        if cache.get(lambda: None) == 2:
            break
        time.sleep(0.02)
    assert len(calls) == 2
