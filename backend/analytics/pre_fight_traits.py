"""analytics/pre_fight_traits.py - Each fighter's height, reach and win streak
as they stood before a fight.

Betting Insights strategies bet on the taller fighter, the one with the longer
reach, or the one on the hotter streak. A strategy's record is only honest if
every one of those values was known before the bout. Two things broke that:

- Height and reach came from today's fighter_tott row. The weekly scrape
  refreshes a fighter's profile after every fight, so a reach first published
  after a debut, or a corrected height, would decide bets placed before it.
- The win streak came from the archived model inputs, and before 2026-07-13
  (commit e2e9787) inference computed it wrong for 99 of the 131 picks it made.

So the values are now taken when the prediction is written: it freezes when the
fight's section starts (migration 011), and the archive copies it. Archived rows
predating the snapshot get their streak recomputed from earlier results by the
same function; their height and reach cannot be recovered beyond what the model
inputs kept.

A win streak here counts only results: a win adds one, a loss or a draw ends
it, and a no contest is skipped, as on a fight record. This differs from the
model's own win_streak feature, which counts a draw or no contest as a win for
the fighter listed first; features_json keeps what the model saw.
"""

from __future__ import annotations

from datetime import date
from typing import Iterable

from sqlalchemy import bindparam, text
from sqlalchemy.engine import Connection
from sqlalchemy.types import ARRAY, Date, String

COLUMNS = ("height_a_inches", "height_b_inches", "reach_a_inches", "reach_b_inches",
           "win_streak_a", "win_streak_b")

_STREAK_SQL = text("""
WITH q AS (
    SELECT DISTINCT fighter_id, before
    FROM unnest(:fighters, :befores) AS q(fighter_id, before)
),
-- Every result of the fighters asked about, one row per fighter per fight.
-- fight_results.fighter_id is the winner, except in a draw.
results AS (
    SELECT r.fighter_id, r.fight_id, e.date_proper, r."OUTCOME" NOT LIKE 'D%' AS won
    FROM fight_results r JOIN event_details e ON e.id = r.event_id
    WHERE r."OUTCOME" NOT LIKE 'NC%' AND r.fighter_id IN (SELECT fighter_id FROM q)
    UNION ALL
    SELECT r.opponent_id, r.fight_id, e.date_proper, FALSE
    FROM fight_results r JOIN event_details e ON e.id = r.event_id
    WHERE r."OUTCOME" NOT LIKE 'NC%' AND r.opponent_id IN (SELECT fighter_id FROM q)
),
-- Newest first, with the number of non-wins so far: the streak is the wins
-- before the first one.
o AS (
    SELECT q.fighter_id, q.before, x.won,
           COUNT(*) FILTER (WHERE NOT x.won) OVER (
               PARTITION BY q.fighter_id, q.before
               ORDER BY x.date_proper DESC, x.fight_id DESC
           ) AS breaks
    FROM q JOIN results x ON x.fighter_id = q.fighter_id AND x.date_proper < q.before
),
s AS (
    SELECT fighter_id, before, COUNT(*) FILTER (WHERE won AND breaks = 0) AS n
    FROM o GROUP BY fighter_id, before
)
SELECT q.fighter_id, q.before, COALESCE(s.n, 0) AS win_streak
FROM q LEFT JOIN s USING (fighter_id, before)
""").bindparams(
    bindparam("fighters", type_=ARRAY(String)),
    bindparam("befores", type_=ARRAY(Date)),
)

_TOTT_SQL = text("""
SELECT fighter_id, height_inches, reach_inches
FROM fighter_tott
WHERE fighter_id = ANY(:ids)
""").bindparams(bindparam("ids", type_=ARRAY(String)))


def win_streaks(conn: Connection, asks: Iterable[tuple[str, date]]) -> dict[tuple[str, date], int]:
    """Win streak of each fighter coming into a fight on each date, from the
    results of fights dated strictly before it. A fighter with no earlier
    result has a streak of 0."""
    asks = list(dict.fromkeys(asks))
    if not asks:
        return {}
    rows = conn.execute(_STREAK_SQL, {
        "fighters": [f for f, _ in asks],
        "befores": [d for _, d in asks],
    })
    return {(f, d): int(n) for f, d, n in rows}


def snapshot(conn: Connection, bouts: Iterable[tuple[str, str, date]]) -> list[dict]:
    """Height, reach and win streak of both fighters for each (a, b, event date),
    as stored now. Taken when a prediction is written, before the fight."""
    bouts = list(bouts)
    ids = sorted({f for a, b, _ in bouts for f in (a, b)})
    num = lambda v: None if v is None else float(v)  # noqa: E731
    tott = {} if not ids else {
        fid: (num(h), num(r)) for fid, h, r in conn.execute(_TOTT_SQL, {"ids": ids})
    }
    streaks = win_streaks(conn, [(f, d) for a, b, d in bouts for f in (a, b)])
    out = []
    for a, b, d in bouts:
        ha, ra = tott.get(a, (None, None))
        hb, rb = tott.get(b, (None, None))
        out.append({
            "height_a_inches": ha, "height_b_inches": hb,
            "reach_a_inches": ra, "reach_b_inches": rb,
            "win_streak_a": streaks[(a, d)], "win_streak_b": streaks[(b, d)],
        })
    return out
