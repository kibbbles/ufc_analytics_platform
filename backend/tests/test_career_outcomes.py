"""#65: a draw or no contest is not a win for the first-listed fighter in the career features.

A win adds one to the win streak, a loss to the loss streak, a draw ends both,
a no contest is skipped. win_rate counts a draw as a fight but not a win and
leaves a no contest out. The betting page's pre_fight_traits uses the same rule.
"""

import pandas as pd
import pytest

from features.differentials import _career_stats, streaks_before
from features.opponent_quality import build_opponent_quality


def _long(outcomes, fighter="X", opponent="Y"):
    rows = []
    for i, o in enumerate(outcomes):
        mirror = {"win": "loss", "loss": "win"}.get(o, o)
        fid = f"F{i}"
        date = pd.Timestamp("2020-01-01") + pd.Timedelta(days=30 * i)
        rows.append({"fight_id": fid, "fighter_id": fighter, "opponent_id": opponent,
                     "is_winner": o == "win", "outcome": o, "date_proper": date})
        rows.append({"fight_id": fid, "fighter_id": opponent, "opponent_id": fighter,
                     "is_winner": mirror == "win", "outcome": mirror, "date_proper": date})
    return pd.DataFrame(rows)


@pytest.mark.parametrize("outcomes, expected", [
    (["win", "win", "nc", "win"], [(0, 0), (1, 0), (2, 0), (2, 0)]),   # Gane: the NC keeps the streak
    (["win", "draw", "win"], [(0, 0), (1, 0), (0, 0)]),                # a draw ends a win streak
    (["loss", "loss", "draw", "loss"], [(0, 0), (0, 1), (0, 2), (0, 0)]),
    (["loss", "win"], [(0, 0), (0, 1)]),
])
def test_streaks_before(outcomes, expected):
    assert streaks_before(outcomes) == expected


def test_career_stats_on_a_record_with_a_no_contest_and_a_draw():
    c = _career_stats(_long(["win", "win", "nc", "win", "draw"]))
    x = c[c.fighter_id == "X"].sort_values("fight_id")
    assert x.win_streak.tolist() == [0, 1, 2, 2, 3]
    assert x.loss_streak.tolist() == [0, 0, 0, 0, 0]
    assert x.total_fights_before.tolist() == [0, 1, 2, 3, 4]
    # Before the draw (F4): 3 wins from 3 decided fights; the NC is not counted.
    assert x.win_rate.tolist()[1:] == [1.0, 1.0, 1.0, 1.0]
    y = c[c.fighter_id == "Y"].sort_values("fight_id")
    assert y.loss_streak.tolist() == [0, 1, 2, 2, 3]
    assert y.win_streak.tolist() == [0, 0, 0, 0, 0]


def test_a_draw_is_neither_a_win_nor_a_loss_for_opponent_quality():
    long = pd.concat([_long(["draw", "loss"], "X", "Y"), _long(["win"], "Z", "X").assign(
        fight_id="F9", date_proper=pd.Timestamp("2021-01-01"))])
    oq = build_opponent_quality(long)
    # Before F9, X's two opponents were Y at F0 (no fights yet) and Y at F1 (one
    # draw, no loss). The old code counted the draw as a loss: 0.5.
    xz = oq[(oq.fighter_id == "X") & (oq.fight_id == "F9")]
    assert xz.avg_opponent_losses.iloc[0] == pytest.approx(0.0)


def test_the_model_and_the_betting_page_agree_on_every_streak_touched_by_a_draw_or_no_contest():
    """Step 5 of #65: one definition. Every fight of every fighter with a draw or no contest."""
    from analytics.pre_fight_traits import win_streaks
    from db.database import engine
    from features.extractors import get_fights_long_df

    long = get_fights_long_df()
    touched = set(long.loc[long.outcome.isin(["draw", "nc"]), "fighter_id"])
    sub = long[long.fighter_id.isin(touched)]
    career = _career_stats(sub).merge(sub[["fighter_id", "fight_id", "date_proper"]], on=["fighter_id", "fight_id"])
    # Two fights on one date (1990s tournaments) are ordered by fight_id in both, but
    # the traits query asks by date, so compare the first fight of each fighter-date only.
    career = career.sort_values(["fighter_id", "date_proper", "fight_id"]).drop_duplicates(["fighter_id", "date_proper"])
    asks = [(f, d) for f, d in zip(career.fighter_id, pd.to_datetime(career.date_proper).dt.date)]
    with engine.connect() as conn:
        site = win_streaks(conn, asks)
    model = dict(zip(asks, career.win_streak))
    mismatched = [(k, model[k], site[k]) for k in asks if model[k] != site[k]]
    assert len(touched) > 100 and not mismatched, mismatched[:10]
