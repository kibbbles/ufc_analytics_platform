"""analytics/betting_picks.py - The live picks the Betting Insights page bets on.

One row per fight the model picked before it started, with the Vegas line
captured before the fight's section began and a settled result: the
pre_fight_archive rows of scored_predictions that have odds and a winner.
Backfilled predictions never appear here; they were written after the fact.

The page runs every strategy in the browser over these rows, so this module
only gathers them. Each row carries what a strategy can filter on: the model's
numbers, the odds, the physical gaps the model saw, and both fighters' style
percentiles in their division as of the day before the bout.

Style percentiles take ~15 s for every fight, so the result is cached, built
at startup, and rebuilt in the background when stale, like style_profile's.
"""

from __future__ import annotations

import logging
import threading
import time
from sqlalchemy import text
from sqlalchemy.engine import Connection

from analytics import style_profile

logger = logging.getLogger(__name__)

CACHE_SECONDS = 6 * 3600  # new picks settle once a week, after the Sunday scrape

_PICKS_SQL = """
SELECT DISTINCT ON (s.fight_id)
       s.fight_id, s.event_name, s.event_date, s.weight_class,
       COALESCE(fr.is_title_fight, FALSE) AS is_title_fight,
       s.fighter_a_id, s.fighter_a_name, s.fighter_b_id, s.fighter_b_name,
       s.actual_winner_id, s.actual_method, s.predicted_winner_id,
       s.win_prob_a, s.confidence, s.odds_a, s.odds_b, s.implied_prob_a, s.implied_prob_b,
       s.features_json
FROM scored_predictions s
LEFT JOIN fight_results fr ON fr.fight_id = s.fight_id
WHERE s.prediction_source = 'pre_fight_archive'
  AND s.actual_winner_id IS NOT NULL
  AND s.odds_a IS NOT NULL AND s.odds_b IS NOT NULL
  AND s.implied_prob_a IS NOT NULL AND s.implied_prob_b IS NOT NULL
ORDER BY s.fight_id
"""

_lock = threading.Lock()   # guards _cache
_build = threading.Lock()  # one build at a time; a cold request waits for the startup build
_cache: dict = {"at": 0.0, "picks": None, "refreshing": False}


def _num(features: dict, key: str) -> float | None:
    v = features.get(key)
    return None if v is None else float(v)


def to_pick(r: dict, style: dict | None) -> dict | None:
    """One settled pick, or None when the result names neither fighter (a bet
    on either side cannot be settled)."""
    a, b, winner = r["fighter_a_id"], r["fighter_b_id"], r["actual_winner_id"]
    if winner not in (a, b):
        return None
    f = r["features_json"] or {}
    age_days = _num(f, "diff_age_at_fight")
    pred = r["predicted_winner_id"]
    return {
        "fight_id": r["fight_id"],
        "event_name": r["event_name"],
        "event_date": r["event_date"],
        "weight_class": r["weight_class"],
        "is_title_fight": bool(r["is_title_fight"]),
        "fighter_a_id": a,
        "fighter_a_name": r["fighter_a_name"],
        "fighter_b_id": b,
        "fighter_b_name": r["fighter_b_name"],
        "a_won": winner == a,
        "actual_method": r["actual_method"],
        "model_picked_a": None if pred not in (a, b) else pred == a,
        "win_prob_a": None if r["win_prob_a"] is None else float(r["win_prob_a"]),
        "conviction": None if r["confidence"] is None else float(r["confidence"]),
        "odds_a": int(r["odds_a"]),
        "odds_b": int(r["odds_b"]),
        "implied_prob_a": float(r["implied_prob_a"]),
        "implied_prob_b": float(r["implied_prob_b"]),
        # Fighter A minus fighter B, as the model saw them before the fight.
        "age_diff_years": None if age_days is None else round(age_days / 365.25, 1),
        "reach_diff_inches": _num(f, "reach_diff_inches"),
        "height_diff_inches": _num(f, "height_diff_inches"),
        "win_streak_diff": _num(f, "win_streak_diff"),
        "style": style,
    }


def _style(conn: Connection, r: dict) -> dict | None:
    """Both fighters' percentile per axis, [a, b], as of the day before the bout."""
    prof = style_profile.style_profile(
        conn, r["weight_class"], (r["fighter_a_id"], r["fighter_b_id"]), as_of=r["event_date"],
    )
    if not prof:
        return None
    return {ax["key"]: [ax["pct_a"], ax["pct_b"]] for ax in prof["axes"]}


def _rebuild(conn: Connection, started: float) -> list[dict]:
    with _build:
        with _lock:
            if _cache["picks"] is not None and _cache["at"] >= started:
                return _cache["picks"]  # another thread built it while this one waited
        return _build_now(conn)


def _build_now(conn: Connection) -> list[dict]:
    rows = conn.execute(text(_PICKS_SQL)).mappings().all()
    picks = [p for r in rows if (p := to_pick(dict(r), _style(conn, r))) is not None]
    picks.sort(key=lambda p: (p["event_date"], p["fight_id"]))
    with _lock:
        _cache.update(at=time.time(), picks=picks)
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

