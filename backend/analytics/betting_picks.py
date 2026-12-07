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
WITH p AS (
    SELECT DISTINCT ON (s.fight_id)
           s.fight_id, s.event_name, s.event_date, s.weight_class,
           COALESCE(fr.is_title_fight, FALSE) AS is_title_fight,
           COALESCE(fr.is_interim_title, FALSE) AS is_interim_title,
           fr.weight_class AS division,
           s.fighter_a_id, s.fighter_a_name, s.fighter_b_id, s.fighter_b_name,
           s.actual_winner_id, s.actual_method, s.predicted_winner_id,
           s.win_prob_a, s.confidence, s.odds_a, s.odds_b, s.implied_prob_a, s.implied_prob_b,
           s.features_json,
           s.height_a_inches, s.height_b_inches, s.reach_a_inches, s.reach_b_inches,
           s.win_streak_a, s.win_streak_b, s.traits_source
    FROM scored_predictions s
    LEFT JOIN fight_results fr ON fr.fight_id = s.fight_id
    WHERE s.prediction_source = 'pre_fight_archive'
      AND s.actual_winner_id IS NOT NULL
      AND s.odds_a IS NOT NULL AND s.odds_b IS NOT NULL
      AND s.implied_prob_a IS NOT NULL AND s.implied_prob_b IS NOT NULL
      AND s.win_prob_a IS NOT NULL
    ORDER BY s.fight_id
)
SELECT p.*,
       fd.position = 0 AS is_main_event,
       ta.dob_date AS dob_a, tb.dob_date AS dob_b,
       la.d AS last_date_a, la.wc AS last_wc_a, la.ko_loss AS ko_loss_a,
       lb.d AS last_date_b, lb.wc AS last_wc_b, lb.ko_loss AS ko_loss_b
FROM p
LEFT JOIN fight_details fd ON fd.id = p.fight_id
LEFT JOIN fighter_tott ta ON ta.fighter_id = p.fighter_a_id
LEFT JOIN fighter_tott tb ON tb.fighter_id = p.fighter_b_id
-- Each fighter's last UFC fight before this one, won or lost (fight_results
-- has one row per fight: fighter_id won, opponent_id lost).
LEFT JOIN LATERAL (
    SELECT e.date_proper AS d, r.weight_class AS wc,
           (r.opponent_id = p.fighter_a_id AND r."METHOD" LIKE 'KO/TKO%') AS ko_loss
    FROM fight_results r JOIN event_details e ON e.id = r.event_id
    WHERE (r.fighter_id = p.fighter_a_id OR r.opponent_id = p.fighter_a_id) AND e.date_proper < p.event_date
    ORDER BY e.date_proper DESC LIMIT 1
) la ON TRUE
LEFT JOIN LATERAL (
    SELECT e.date_proper AS d, r.weight_class AS wc,
           (r.opponent_id = p.fighter_b_id AND r."METHOD" LIKE 'KO/TKO%') AS ko_loss
    FROM fight_results r JOIN event_details e ON e.id = r.event_id
    WHERE (r.fighter_id = p.fighter_b_id OR r.opponent_id = p.fighter_b_id) AND e.date_proper < p.event_date
    ORDER BY e.date_proper DESC LIMIT 1
) lb ON TRUE
"""

# Men's and women's divisions, lightest first. Catch weight, open weight and
# super heavyweight have no place in the ladder, so a move to or from one is unknown.
_LADDER = ["Strawweight", "Flyweight", "Bantamweight", "Featherweight", "Lightweight",
           "Welterweight", "Middleweight", "Light Heavyweight", "Heavyweight"]

_lock = threading.Lock()   # guards _cache
_build = threading.Lock()  # one build at a time; a cold request waits for the startup build
_cache: dict = {"at": 0.0, "picks": None, "refreshing": False}


def _num(features: dict, key: str) -> float | None:
    v = features.get(key)
    return None if v is None else float(v)


def _gap(a, b) -> float | None:
    return None if a is None or b is None else round(float(a) - float(b), 1)


def _rung(division: str | None) -> tuple[bool, int] | None:
    """(women's, place in the ladder), or None for a division off the ladder."""
    if not division:
        return None
    women = division.startswith("Women's ")
    base = division.removeprefix("Women's ")
    return (women, _LADDER.index(base)) if base in _LADDER else None


def weight_move(now: str | None, before: str | None) -> int | None:
    """1 moving up, -1 moving down, 0 the same division, None when unknown."""
    a, b = _rung(now), _rung(before)
    if a is None or b is None or a[0] != b[0]:
        return None
    return (a[1] > b[1]) - (a[1] < b[1])


def _situation(r: dict, side: str) -> dict:
    """One fighter's situation coming in, from their UFC record before the bout."""
    last = r.get(f"last_date_{side}")
    debut = last is None
    return {
        f"ufc_debut_{side}": debut,
        f"layoff_days_{side}": None if debut else (r["event_date"] - last).days,
        f"ko_loss_last_{side}": bool(r.get(f"ko_loss_{side}")),
        f"weight_move_{side}": None if debut else weight_move(r.get("division"), r.get(f"last_wc_{side}")),
    }


def _gap_before(r: dict, f: dict, kind: str) -> float | None:
    """Fighter A minus fighter B in height or reach, as known before the fight,
    or None when that is unknown:
    - a prediction from 022 on: the values stored with it when it froze;
    - an older one: the gap in its model inputs (None there means the model saw
      it as unknown), else the values backfill_pre_fight_traits.py proved from
      a copy of the profiles dated before the fight. A model that did not use
      the gap and a fighter that copy cannot vouch for leave it unknown."""
    if r.get("traits_source") != "snapshot":
        key = f"{kind}_diff_inches"
        if key in f:
            return None if f[key] is None else round(float(f[key]), 1)
    return _gap(r.get(f"{kind}_a_inches"), r.get(f"{kind}_b_inches"))


def to_pick(r: dict, style: dict | None) -> dict | None:
    """One settled pick, or None when the result names neither fighter (a bet
    on either side cannot be settled)."""
    a, b, winner = r["fighter_a_id"], r["fighter_b_id"], r["actual_winner_id"]
    if winner not in (a, b):
        return None
    f = r["features_json"] or {}
    age_days = _num(f, "diff_age_at_fight")
    if age_days is None and r.get("dob_a") and r.get("dob_b"):
        age_days = float((r["dob_b"] - r["dob_a"]).days)   # A's age minus B's
    pred = r["predicted_winner_id"]
    return {
        "fight_id": r["fight_id"],
        "event_name": r["event_name"],
        "event_date": r["event_date"],
        "weight_class": r["weight_class"],
        "is_title_fight": bool(r["is_title_fight"]),
        "is_interim_title": bool(r.get("is_interim_title")),
        "is_main_event": bool(r.get("is_main_event")),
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
        "reach_diff_inches": _gap_before(r, f, "reach"),
        "height_diff_inches": _gap_before(r, f, "height"),
        # Recomputed or snapshotted from results before the fight; the model
        # input only until the backfill has run.
        "win_streak_diff": (float(r["win_streak_a"] - r["win_streak_b"])
                            if r.get("win_streak_a") is not None and r.get("win_streak_b") is not None
                            else _num(f, "win_streak_diff")),
        **_situation(r, "a"),
        **_situation(r, "b"),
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

