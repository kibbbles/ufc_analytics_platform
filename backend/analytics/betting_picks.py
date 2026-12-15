"""analytics/betting_picks.py - The live picks the Betting Insights page bets on.

One row per fight the model picked before it started, with the Vegas line
captured before the fight's section began and a settled result: the
pre_fight_archive rows of scored_predictions that have a prediction, odds and
a winner. The home page's model-vs-Vegas baseline counts the same fights.
Backfilled predictions never appear here; they were written after the fact.

The page runs every strategy in the browser over these rows, so this module
only gathers them. Each row carries what a strategy can filter on: the model's
numbers, the odds, the physical gaps, each fighter's situation coming in (layoff,
a KO loss last time out, a move between weight classes, a UFC debut), whether
it was the main event, and both fighters' style percentiles in their division
as of the day before the bout.

Height, reach and win streak are the values from before the fight
(analytics/pre_fight_traits.py), never today's fighter table, which the weekly
scrape refreshes after each fight: the ones stored with the prediction when it
froze, or for older rows the streak recomputed from earlier results and the
height and reach the model inputs kept or a dated earlier copy proves (see
_gap_before). A gap that cannot be shown to predate the fight is unknown, so no
strategy bets on it. Age comes from the model inputs, or from dates of birth,
which do not change.

Every trait is built by analytics/bout_traits.py, which also builds an upcoming
bout's, so a strategy reads the two the same way.

Style percentiles take ~15 s for every fight, so the result is cached, built
at startup, and rebuilt in the background when stale, like style_profile's.
"""

from __future__ import annotations

import logging
import threading
import time
from sqlalchemy import text
from sqlalchemy.engine import Connection

from analytics.bout_traits import style, traits, with_context

logger = logging.getLogger(__name__)

CACHE_SECONDS = 6 * 3600  # new picks settle once a week, after the Sunday scrape

# The settled picks; each fighter's birth date and last fight before the bout
# come from bout_traits.with_context, the query the Upcoming page's traits use.
_PICKS_SQL = with_context("""
    SELECT DISTINCT ON (s.fight_id)
           s.fight_id, s.event_name, s.event_date, s.weight_class,
           COALESCE(fr.is_title_fight, FALSE) AS is_title_fight,
           COALESCE(fr.is_interim_title, FALSE) AS is_interim_title,
           COALESCE(fr.is_bmf, FALSE) AS is_bmf,
           fr.weight_class AS division,
           COALESCE(fd.position = 0, FALSE) AS is_main_event,
           s.fighter_a_id, s.fighter_a_name, s.fighter_b_id, s.fighter_b_name,
           NULLIF(TRIM(fa."LAST"), '') AS fighter_a_last,
           NULLIF(TRIM(fb."LAST"), '') AS fighter_b_last,
           s.actual_winner_id, s.actual_method, s.predicted_winner_id,
           s.win_prob_a, s.confidence, s.odds_a, s.odds_b, s.implied_prob_a, s.implied_prob_b,
           s.features_json,
           s.height_a_inches, s.height_b_inches, s.reach_a_inches, s.reach_b_inches,
           s.win_streak_a, s.win_streak_b, s.traits_source
    FROM scored_predictions s
    LEFT JOIN fight_results fr ON fr.fight_id = s.fight_id
    LEFT JOIN fight_details fd ON fd.id = s.fight_id
    LEFT JOIN fighter_details fa ON fa.id = s.fighter_a_id
    LEFT JOIN fighter_details fb ON fb.id = s.fighter_b_id
    WHERE s.prediction_source = 'pre_fight_archive'
      AND s.is_correct IS NOT NULL
      AND s.odds_a IS NOT NULL AND s.odds_b IS NOT NULL
      AND s.implied_prob_a IS NOT NULL AND s.implied_prob_b IS NOT NULL
      AND s.win_prob_a IS NOT NULL
    ORDER BY s.fight_id
""")

_lock = threading.Lock()   # guards _cache
_build = threading.Lock()  # one build at a time; a cold request waits for the startup build
_cache: dict = {"at": 0.0, "picks": None, "refunded": 0, "refreshing": False}


def to_pick(r: dict, style: dict | None) -> dict | None:
    """One settled pick, or None when the result names neither fighter (a bet
    on either side cannot be settled)."""
    a, b, winner = r["fighter_a_id"], r["fighter_b_id"], r["actual_winner_id"]
    if winner not in (a, b):
        return None
    pred = r["predicted_winner_id"]
    t = traits(r, style)
    return {
        "fight_id": r["fight_id"],
        "event_name": r["event_name"],
        "event_date": r["event_date"],
        "weight_class": r["weight_class"],
        "is_title_fight": bool(r["is_title_fight"]),
        "is_interim_title": bool(r.get("is_interim_title")),
        "is_bmf": bool(r.get("is_bmf")),
        "fighter_a_id": a,
        "fighter_a_name": r["fighter_a_name"],
        "fighter_b_id": b,
        "fighter_b_name": r["fighter_b_name"],
        "fighter_a_last": r.get("fighter_a_last"),
        "fighter_b_last": r.get("fighter_b_last"),
        "a_won": winner == a,
        "actual_method": r["actual_method"],
        "model_picked_a": None if pred not in (a, b) else pred == a,
        "win_prob_a": None if r["win_prob_a"] is None else float(r["win_prob_a"]),
        "conviction": None if r["confidence"] is None else float(r["confidence"]),
        "odds_a": int(r["odds_a"]),
        "odds_b": int(r["odds_b"]),
        "implied_prob_a": float(r["implied_prob_a"]),
        "implied_prob_b": float(r["implied_prob_b"]),
        **t,
        # A settled bout always has a place on the card; one fight_details lacks is not the main event.
        "is_main_event": bool(t["is_main_event"]),
    }


def _style(conn: Connection, r: dict) -> dict | None:
    """Both fighters' percentile per axis, [a, b], as of the day before the bout."""
    return style(conn, r["weight_class"], r["fighter_a_id"], r["fighter_b_id"], r["event_date"])


def _rebuild(conn: Connection, started: float) -> list[dict]:
    with _build:
        with _lock:
            if _cache["picks"] is not None and _cache["at"] >= started:
                return _cache["picks"]  # another thread built it while this one waited
        return _build_now(conn)


def _build_now(conn: Connection) -> list[dict]:
    rows = conn.execute(text(_PICKS_SQL)).mappings().all()
    # A draw or no contest has no winner. A sportsbook refunds a moneyline bet
    # on it, so it is no bet here: counted as refunded, never settled as a win.
    refunded = sum(1 for r in rows if r["actual_winner_id"] is None)
    picks = [p for r in rows if r["actual_winner_id"] is not None
             and (p := to_pick(dict(r), _style(conn, r))) is not None]
    picks.sort(key=lambda p: (p["event_date"], p["fight_id"]))
    with _lock:
        _cache.update(at=time.time(), picks=picks, refunded=refunded)
    return picks


def warm() -> None:
    """Build the cache in the background (app startup, and when it goes stale)."""
    from db.database import read_engine
    try:
        with read_engine.connect() as conn:
            _rebuild(conn, time.time())
    except Exception:
        logger.exception("betting picks cache rebuild failed")
    finally:
        with _lock:
            _cache["refreshing"] = False


def refunded() -> int:
    """Draws and no contests among the live picks with odds, as of the last build."""
    with _lock:
        return _cache["refunded"]


def picks(conn: Connection) -> list[dict]:
    """Every settled live pick with odds, oldest first. A stale cache is served
    while a background thread rebuilds it; only a request that arrives before
    the first build has finished waits for one."""
    with _lock:
        have = _cache["picks"] is not None
        if have and time.time() - _cache["at"] >= CACHE_SECONDS and not _cache["refreshing"]:
            _cache["refreshing"] = True
            threading.Thread(target=warm, daemon=True).start()
        if have:
            return _cache["picks"]
    return _rebuild(conn, 0.0)

