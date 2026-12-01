"""analytics/style_profile.py - How two fighters compare by style, within a weight class.

Each axis is a percentile (0-100) among the weight class's active fighters:
everyone with at least MIN_FIGHTS UFC fights at that weight whose most recent
UFC fight was at that weight and within ACTIVE_YEARS. Performance axes use
only fights at that weight, so a fighter's record elsewhere never stands in
for how they fight here.

A fighter with fewer than MIN_FIGHTS fights at the weight (a debut, or a move
up or down) gets no profile at all - "not enough fights at this weight" - not
a percentile built from one or two fights or borrowed from another division.

This is descriptive. It is not the model's input and must never be read by
features/ or ml/.
"""

from __future__ import annotations

import threading
import time
from datetime import date, timedelta

import numpy as np
import pandas as pd
from sqlalchemy import text
from sqlalchemy.engine import Connection

MIN_FIGHTS = 3
ACTIVE_YEARS = 3
MIN_POPULATION = 20       # below this a percentile says little; show nothing
CACHE_SECONDS = 6 * 3600  # results change once a week, after the Sunday scrape

# key, label, unit
AXES = [
    ("striking_offense", "Striking offense", "sig. strikes landed per min"),
    ("striking_defense", "Striking defense", "opponents' sig. strikes avoided"),
    ("grappling_offense", "Grappling offense", "takedowns per 15 min"),
    ("grappling_defense", "Grappling defense", "takedowns stopped"),
    ("finishing", "Finishing", "fights won by KO or submission"),
    ("reach", "Reach", "inches"),
    ("experience", "Experience", "UFC fights"),
]

_PER_FIGHT_SQL = """
WITH st AS (
    SELECT fight_id, fighter_id,
           SUM(sig_str_landed) AS sl, SUM(sig_str_attempted) AS sa,
           SUM(split_part("TD", ' of ', 1)::int) AS tdl,
           SUM(split_part("TD", ' of ', 2)::int) AS tda
    FROM fight_stats
    WHERE fighter_id IS NOT NULL AND "TD" ~ '^[0-9]+ of [0-9]+$'
    GROUP BY fight_id, fighter_id
),
sides AS (
    SELECT fr.fight_id, fr.weight_class, fr."METHOD" AS method, e.date_proper AS d,
           fr.total_fight_time_seconds AS t, fr.fighter_id AS f, fr.opponent_id AS o, TRUE AS win
    FROM fight_results fr JOIN event_details e ON e.id = fr.event_id
    WHERE fr.fighter_id IS NOT NULL AND fr.opponent_id IS NOT NULL
    UNION ALL
    SELECT fr.fight_id, fr.weight_class, fr."METHOD", e.date_proper,
           fr.total_fight_time_seconds, fr.opponent_id, fr.fighter_id, FALSE
    FROM fight_results fr JOIN event_details e ON e.id = fr.event_id
    WHERE fr.fighter_id IS NOT NULL AND fr.opponent_id IS NOT NULL
)
SELECT s.fight_id, s.f AS fighter_id, s.weight_class, s.d, s.t, s.win, s.method,
       me.sl, me.sa, me.tdl, me.tda, op.sl AS osl, op.sa AS osa, op.tdl AS otdl, op.tda AS otda
FROM sides s
LEFT JOIN st me ON me.fight_id = s.fight_id AND me.fighter_id = s.f
LEFT JOIN st op ON op.fight_id = s.fight_id AND op.fighter_id = s.o
"""
# fight_results has one row per fight (winner in fighter_id), so the UNION ALL
# gives every fighter both their wins and their losses. A draw or no contest
# also lands with one side marked the winner; METHOD decides whether it counts
# as a finish, and neither is a KO or submission.

_lock = threading.Lock()
_cache: dict = {"at": 0.0, "fights": None, "reach": None, "refreshing": False}


def _load(conn: Connection) -> tuple[pd.DataFrame, pd.Series]:
    """Cached per-fight rows. Building them takes a few seconds, so a stale
    cache is served while a background thread rebuilds it; only the very first
    request (before warm() finishes) waits."""
    with _lock:
        have = _cache["fights"] is not None
        if have and time.time() - _cache["at"] >= CACHE_SECONDS and not _cache["refreshing"]:
            _cache["refreshing"] = True
            threading.Thread(target=warm, daemon=True).start()
        if have:
            return _cache["fights"], _cache["reach"]
    return _rebuild(conn)


def warm() -> None:
    """Build the cache in the background (app startup, and when it goes stale)."""
    from db.database import read_engine
    try:
        with read_engine.connect() as conn:
            _rebuild(conn)
    except Exception:
        import logging
        logging.getLogger(__name__).exception("style profile cache rebuild failed")
    finally:
        with _lock:
            _cache["refreshing"] = False


def _rebuild(conn: Connection) -> tuple[pd.DataFrame, pd.Series]:
    fights = pd.read_sql(text(_PER_FIGHT_SQL), conn)
    reach = pd.read_sql(
        text("SELECT fighter_id, MAX(reach_inches) AS reach FROM fighter_tott "
             "WHERE fighter_id IS NOT NULL GROUP BY fighter_id"), conn,
    ).set_index("fighter_id")["reach"].astype(float)
    fights["finish"] = fights["win"] & fights["method"].fillna("").str.contains("KO|Submission", regex=True)
    with _lock:
        _cache.update(at=time.time(), fights=fights, reach=reach)
    return fights, reach


def _profiles(fights: pd.DataFrame, reach: pd.Series, weight_class: str) -> pd.DataFrame:
    """One row per fighter with fights at this weight: their axis values and count."""
    wc = fights[fights["weight_class"] == weight_class]
    timed = wc[(wc["t"] > 0) & wc["sl"].notna() & wc["osl"].notna()]
    g, gt = wc.groupby("fighter_id"), timed.groupby("fighter_id")
    minutes = gt["t"].sum() / 60
    prof = pd.DataFrame({
        "fights_at_weight": g.size(),
        "finishing": g["finish"].mean(),
        "striking_offense": gt["sl"].sum() / minutes,
        "striking_defense": 1 - gt["osl"].sum() / gt["osa"].sum().replace(0, np.nan),
        "grappling_offense": gt["tdl"].sum() / minutes * 15,
        "grappling_defense": 1 - gt["otdl"].sum() / gt["otda"].sum().replace(0, np.nan),
    })
    prof["experience"] = fights.groupby("fighter_id").size().reindex(prof.index)
    prof["reach"] = reach.reindex(prof.index)
    return prof.replace([np.inf, -np.inf], np.nan)


def _percentile(population: pd.Series, value: float) -> int:
    """Share of the population below the value, ties counted half, 0-100."""
    pop = population.dropna()
    return int(round(((pop < value).mean() + (pop == value).mean() / 2) * 100))


def _display(key: str, v: float) -> str:
    if key in ("striking_defense", "grappling_defense", "finishing"):
        return f"{v * 100:.0f}%"
    if key == "reach":
        return f"{v:.0f}"
    if key == "experience":
        return f"{v:.0f}"
    return f"{v:.2f}"


def style_profile(conn: Connection, weight_class: str | None,
                  fighter_ids: tuple[str | None, str | None], as_of: date | None = None) -> dict | None:
    """Both fighters' percentiles at this weight, or None when there is no usable population.

    Only fights strictly before as_of count, for the two fighters and for the
    population they are ranked against, and "active" is measured back from
    as_of. For a past bout pass its date: the bout itself and everything after
    it stay out, so the page shows what was known going in. Reach is the one
    exception; fighter_tott keeps a single current value per fighter.
    """
    if not weight_class:
        return None
    fights, reach = _load(conn)
    as_of = as_of or date.today()
    fights = fights[pd.to_datetime(fights["d"]) < pd.Timestamp(as_of)]
    prof = _profiles(fights, reach, weight_class)

    last = fights.sort_values("d").groupby("fighter_id").tail(1).set_index("fighter_id")
    recent_here = last[(last["weight_class"] == weight_class)
                       & (pd.to_datetime(last["d"]) >= pd.Timestamp(as_of - timedelta(days=365 * ACTIVE_YEARS)))]
    population = prof[(prof["fights_at_weight"] >= MIN_FIGHTS) & prof.index.isin(recent_here.index)]
    if len(population) < MIN_POPULATION:
        return None

    sides = []
    for fid in fighter_ids:
        n = int(prof.loc[fid, "fights_at_weight"]) if fid is not None and fid in prof.index else 0
        if fid is None:
            note = "Not in the fight database yet"
        elif n < MIN_FIGHTS:
            note = (f"UFC debut at {weight_class.lower()}" if n == 0
                    else f"Only {n} UFC {'fight' if n == 1 else 'fights'} at {weight_class.lower()}; "
                         f"needs {MIN_FIGHTS} to rank")
        else:
            note = None
        sides.append((fid, n, note))

    axes = []
    for key, label, unit in AXES:
        entry = {"key": key, "label": label, "unit": unit}
        for side, (fid, _, note) in zip(("a", "b"), sides):
            v = prof.loc[fid, key] if note is None else np.nan
            ok = v is not None and not pd.isna(v)
            entry[f"value_{side}"] = _display(key, float(v)) if ok else None
            entry[f"pct_{side}"] = _percentile(population[key], float(v)) if ok else None
        axes.append(entry)

    return {
        "weight_class": weight_class,
        "population": int(len(population)),
        "min_fights": MIN_FIGHTS,
        "active_years": ACTIVE_YEARS,
        "fights_at_weight_a": sides[0][1],
        "fights_at_weight_b": sides[1][1],
        "note_a": sides[0][2],
        "note_b": sides[1][2],
        "axes": axes,
    }
