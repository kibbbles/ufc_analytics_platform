"""analytics/bout_traits.py - What a betting strategy knows about a bout before it starts.

Betting Insights strategies back the younger fighter, the longer reach, the
fighter coming off a layoff, the better striker, and so on. The same traits
decide a settled pick on the Betting Insights page (analytics/betting_picks.py)
and an upcoming bout on the Upcoming page (upcoming_traits below), so both are
built here, by one function, and the two can never disagree.

Every trait is one known before the bout:
- Height, reach and win streak: the values from before the fight
  (analytics/pre_fight_traits.py), never today's fighter table for a past bout.
  See _gap_before.
- Age: the model's own input, or dates of birth, which do not change.
- Layoff, a KO loss last time out, a move between weight classes, a UFC debut:
  the fighter's last UFC fight dated strictly before the event.
- Main event: the bout's place on the card.
- Style: both fighters' percentiles in their division from fights strictly
  before the event (analytics/style_profile.py).

The field names and meanings are those of the Betting Insights picks
(schemas.analytics.BettingPick), so the frontend's strategy code reads an
upcoming bout's traits the way it reads a settled pick's.
"""

from __future__ import annotations

import logging
from datetime import date

from sqlalchemy import text
from sqlalchemy.engine import Connection

from analytics import pre_fight_traits, style_profile
from core.warm_cache import WarmCache

logger = logging.getLogger(__name__)

# Men's and women's divisions, lightest first. Catch weight, open weight and
# super heavyweight have no place in the ladder, so a move to or from one is unknown.
_LADDER = ["Strawweight", "Flyweight", "Bantamweight", "Featherweight", "Lightweight",
           "Welterweight", "Middleweight", "Light Heavyweight", "Heavyweight"]

# Each fighter's date of birth and last UFC fight before the event, won or lost
# (fight_results has one row per fight: fighter_id won, opponent_id lost).
# `{bouts}` is a query with fighter_a_id, fighter_b_id and event_date columns;
# every column of it is kept. No height or reach: those come from before the
# fight (_gap_before), never from today's fighter table.
_CONTEXT_SQL = """
WITH b AS ({bouts})
SELECT b.*,
       ta.dob_date AS dob_a, tb.dob_date AS dob_b,
       la.d AS last_date_a, la.wc AS last_wc_a, la.ko_loss AS ko_loss_a,
       lb.d AS last_date_b, lb.wc AS last_wc_b, lb.ko_loss AS ko_loss_b
FROM b
LEFT JOIN fighter_tott ta ON ta.fighter_id = b.fighter_a_id
LEFT JOIN fighter_tott tb ON tb.fighter_id = b.fighter_b_id
LEFT JOIN LATERAL (
    SELECT e.date_proper AS d, r.weight_class AS wc,
           (r.opponent_id = b.fighter_a_id AND r."METHOD" LIKE 'KO/TKO%') AS ko_loss
    FROM fight_results r JOIN event_details e ON e.id = r.event_id
    WHERE (r.fighter_id = b.fighter_a_id OR r.opponent_id = b.fighter_a_id) AND e.date_proper < b.event_date
    ORDER BY e.date_proper DESC LIMIT 1
) la ON TRUE
LEFT JOIN LATERAL (
    SELECT e.date_proper AS d, r.weight_class AS wc,
           (r.opponent_id = b.fighter_b_id AND r."METHOD" LIKE 'KO/TKO%') AS ko_loss
    FROM fight_results r JOIN event_details e ON e.id = r.event_id
    WHERE (r.fighter_id = b.fighter_b_id OR r.opponent_id = b.fighter_b_id) AND e.date_proper < b.event_date
    ORDER BY e.date_proper DESC LIMIT 1
) lb ON TRUE
"""


def with_context(bouts_sql: str) -> str:
    """The bouts query with each fighter's birth date and last fight before the event."""
    return _CONTEXT_SQL.format(bouts=bouts_sql)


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
    - a prediction from 022 on, and every upcoming bout: the values taken before
      the fight (stored with the prediction, or for an upcoming bout without one,
      taken now, which is before it);
    - an older one: the gap in its model inputs (None there means the model saw
      it as unknown), else the values backfill_pre_fight_traits.py proved from
      a copy of the profiles dated before the fight. A model that did not use
      the gap and a fighter that copy cannot vouch for leave it unknown."""
    if r.get("traits_source") != "snapshot":
        key = f"{kind}_diff_inches"
        if key in f:
            return None if f[key] is None else round(float(f[key]), 1)
    return _gap(r.get(f"{kind}_a_inches"), r.get(f"{kind}_b_inches"))


def traits(r: dict, style: dict | None) -> dict:
    """Every trait a strategy reads, from one bout's row (with_context columns,
    the prediction's features_json and the pre-fight trait columns), fighter A
    minus fighter B where it is a gap."""
    f = r.get("features_json") or {}
    age_days = _num(f, "diff_age_at_fight")
    if age_days is None and r.get("dob_a") and r.get("dob_b"):
        age_days = float((r["dob_b"] - r["dob_a"]).days)   # A's age minus B's
    main = r.get("is_main_event")
    return {
        "is_main_event": None if main is None else bool(main),
        # Fighter A minus fighter B, as the model saw them before the fight.
        "age_diff_years": None if age_days is None else round(age_days / 365.25, 1),
        "reach_diff_inches": _gap_before(r, f, "reach"),
        "height_diff_inches": _gap_before(r, f, "height"),
        # Snapshotted or recomputed from results before the fight; the model
        # input only when neither exists.
        "win_streak_diff": (float(r["win_streak_a"] - r["win_streak_b"])
                            if r.get("win_streak_a") is not None and r.get("win_streak_b") is not None
                            else _num(f, "win_streak_diff")),
        **_situation(r, "a"),
        **_situation(r, "b"),
        "style": style,
    }


def style(conn: Connection, weight_class: str | None, a: str | None, b: str | None, as_of: date) -> dict | None:
    """Both fighters' percentile per axis, [a, b], from fights before as_of."""
    prof = style_profile.style_profile(conn, weight_class, (a, b), as_of=as_of)
    if not prof:
        return None
    return {ax["key"]: [ax["pct_a"], ax["pct_b"]] for ax in prof["axes"]}


# --- Upcoming bouts ------------------------------------------------------------

# Every listed bout on a current card with both fighters known. The pre-fight
# trait columns are the ones compute_predictions.py stores with the prediction;
# a bout predicted before 022, or not predicted, has them filled in below.
_UPCOMING_SQL = with_context("""
    SELECT uf.id AS fight_id, uf.event_id, ue.date_proper AS event_date,
           uf.weight_class, uf.weight_class AS division,
           uf.fighter_a_id, uf.fighter_b_id,
           CASE WHEN uf.position IS NULL THEN NULL ELSE uf.position = 0 END AS is_main_event,
           up.features_json,
           up.height_a_inches, up.height_b_inches, up.reach_a_inches, up.reach_b_inches,
           up.win_streak_a, up.win_streak_b
    FROM upcoming_fights uf
    JOIN upcoming_events ue ON ue.id = uf.event_id
    LEFT JOIN upcoming_predictions up ON up.fight_id = uf.id
    WHERE (uf.archived IS NULL OR uf.archived = FALSE)
      AND uf.fighter_a_id IS NOT NULL AND uf.fighter_b_id IS NOT NULL
      AND ue.date_proper IS NOT NULL
      AND {where}
""")

# A rebuild after the prediction job or the weekly ETL picks up their changes;
# a stale value is served while it runs.
CACHE_SECONDS = 30 * 60


def _upcoming_rows(conn: Connection, where: str, params: dict) -> list[dict]:
    rows = [dict(r) for r in conn.execute(text(_UPCOMING_SQL.format(where=where)), params).mappings()]
    return fill_before(conn, rows)


def fill_before(conn: Connection, rows: list[dict]) -> list[dict]:
    """Upcoming bouts' height, reach and win streak, as known before the fight.
    A bout predicted since 022 keeps the values stored with its prediction, as
    its archived row will. One predicted earlier, or not predicted, has them
    taken now, which for a bout still to come is before it."""
    missing = [r for r in rows if r["win_streak_a"] is None or r["win_streak_b"] is None]
    snaps = pre_fight_traits.snapshot(conn, [(r["fighter_a_id"], r["fighter_b_id"], r["event_date"]) for r in missing])
    for r, snap in zip(missing, snaps):
        r.update(snap)
    for r in rows:
        r["traits_source"] = "snapshot"
    return rows


def _build_upcoming(conn: Connection, where: str, params: dict) -> dict[str, dict]:
    return {
        r["fight_id"]: traits(r, style(conn, r["weight_class"], r["fighter_a_id"], r["fighter_b_id"], r["event_date"]))
        for r in _upcoming_rows(conn, where, params)
    }


def _build_all(conn: Connection) -> dict[str, dict]:
    return _build_upcoming(conn, "ue.date_proper >= CURRENT_DATE - INTERVAL '1 day'", {})


_cache: WarmCache[dict[str, dict]] = WarmCache("upcoming traits", CACHE_SECONDS, _build_all)


def warm() -> None:
    """Build every current card's traits (app startup, and when stale)."""
    _cache.warm()


def upcoming_traits(conn: Connection, fights: list[dict]) -> dict[str, dict | None]:
    """Traits by upcoming fight id, None for a bout without both fighters known.

    Served from the cache of every current card. A bout the cache has not seen
    yet (a card scraped since the last rebuild) is built on the spot, through
    this request's connection, and not cached until the next rebuild."""
    cached = _cache.get(lambda: conn)
    out: dict[str, dict | None] = {}
    new: list[str] = []
    for fight in fights:
        if not fight.get("fighter_a_id") or not fight.get("fighter_b_id"):
            out[fight["id"]] = None
        elif fight["id"] in cached:
            out[fight["id"]] = cached[fight["id"]]
        else:
            new.append(fight["id"])
    if new:
        built = _build_upcoming(conn, "uf.id = ANY(:ids)", {"ids": new})
        for fid in new:
            out[fid] = built.get(fid)
    return out


def clear_cache() -> None:
    """Forget the cached traits (tests)."""
    _cache.clear()
