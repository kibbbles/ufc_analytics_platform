"""scripts/backfill_pre_fight_traits.py - Height, reach and win streak for
predictions archived before 022.

From migration 022 on, every prediction is written with both fighters' height,
reach and win streak as they stood before the fight. For the rows archived
before that:

- Win streak: recomputed from the results of fights dated before each event
  (analytics/pre_fight_traits.py, the same function the snapshot uses). The row
  is marked traits_source = 'streak_recomputed'.
- Height and reach (only with --tott-csv): no profile was stored before those
  fights, so a value is filled in only where a dated earlier copy of the
  profiles proves it: the fighter_tott CSV of the Greko scrape written on
  2025-12-07 (newest event 2025-12-06), before every archived prediction, and
  only where it equals today's value. Anything else stays NULL, so the betting
  strategies treat it as unknown rather than use a value that may postdate the
  fight. Rows dated before the CSV are skipped.

features_json is not touched; it keeps what the model saw.

Run from backend/:
    python scripts/backfill_pre_fight_traits.py                       # dry run
    python scripts/backfill_pre_fight_traits.py --write
    python scripts/backfill_pre_fight_traits.py --tott-csv ../scrape_ufc_stats/ufc_fighter_tott.csv --write

Safe to rerun: streaks fill only rows whose traits_source is NULL, height and
reach only recomputed rows whose four values are all NULL.
"""

from __future__ import annotations

import argparse
import csv
import logging
import os
import re
import sys
from collections import Counter
from datetime import date

from sqlalchemy import text

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from analytics.pre_fight_traits import win_streaks
from db.database import engine

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

# Commit e2e9787 fixed inference's win streak; predictions before it carry the bug.
STREAK_FIX = date(2026, 7, 13)
# The Greko fighter_tott CSV: written 2025-12-07, newest event 2025-12-06.
CSV_AS_OF = date(2025, 12, 7)


def _sign(x) -> int:
    return 0 if not x else (1 if x > 0 else -1)


def _inches(text_: str, pattern: str) -> float | None:
    m = re.match(pattern, (text_ or "").strip())
    if not m:
        return None
    return float(m[1]) * 12 + float(m[2]) if m.lastindex == 2 else float(m[1])


def read_tott_csv(path: str) -> dict[str, tuple[float | None, float | None]]:
    """UFCStats profile URL -> (height, reach) in inches; '--' is None."""
    with open(path, encoding="utf-8", newline="") as fh:
        return {
            r["URL"].strip(): (_inches(r["HEIGHT"], r"(\d+)' (\d+)\""), _inches(r["REACH"], r'(\d+(?:\.\d+)?)"'))
            for r in csv.DictReader(fh)
        }


def proven(old: float | None, now) -> float | None:
    """The value before the fight, when the earlier copy shows today's value."""
    if old is None or now is None or abs(old - float(now)) > 0.01:
        return None
    return old


def run_physicals(conn, path: str, write: bool) -> None:
    before = read_tott_csv(path)
    rows = conn.execute(text("""
        SELECT p.id, p.event_date, p.prediction_source,
               da."URL" AS url_a, ta.height_inches AS h_a, ta.reach_inches AS r_a,
               db."URL" AS url_b, tb.height_inches AS h_b, tb.reach_inches AS r_b
        FROM past_predictions p
        LEFT JOIN fighter_details da ON da.id = p.fighter_a_id
        LEFT JOIN fighter_details db ON db.id = p.fighter_b_id
        LEFT JOIN fighter_tott ta ON ta.fighter_id = p.fighter_a_id
        LEFT JOIN fighter_tott tb ON tb.fighter_id = p.fighter_b_id
        WHERE p.traits_source = 'streak_recomputed'
          AND p.height_a_inches IS NULL AND p.height_b_inches IS NULL
          AND p.reach_a_inches IS NULL AND p.reach_b_inches IS NULL
          AND p.event_date > :as_of
    """), {"as_of": CSV_AS_OF}).mappings().all()

    counts: Counter = Counter()
    updates = []
    for r in rows:
        old_a = before.get((r["url_a"] or "").strip(), (None, None))
        old_b = before.get((r["url_b"] or "").strip(), (None, None))
        u = {"id": r["id"],
             "ha": proven(old_a[0], r["h_a"]), "hb": proven(old_b[0], r["h_b"]),
             "ra": proven(old_a[1], r["r_a"]), "rb": proven(old_b[1], r["r_b"])}
        updates.append(u)
        if r["prediction_source"] == "pre_fight_archive":
            counts["rows"] += 1
            counts["height known for both"] += u["ha"] is not None and u["hb"] is not None
            counts["reach known for both"] += u["ra"] is not None and u["rb"] is not None
    logger.info("Height and reach: %d rows; archived pre-fight rows %d, height proven for both "
                "fighters on %d, reach on %d", len(updates), counts["rows"],
                counts["height known for both"], counts["reach known for both"])
    if not write:
        return
    conn.execute(text("""
        UPDATE past_predictions
        SET height_a_inches = :ha, height_b_inches = :hb, reach_a_inches = :ra, reach_b_inches = :rb
        WHERE id = :id AND traits_source = 'streak_recomputed'
    """), updates)
    conn.commit()
    logger.info("Stored height and reach on %d rows.", len(updates))


def run(write: bool, tott_csv: str | None = None) -> None:
    with engine.connect() as conn:
        rows = conn.execute(text("""
            SELECT id, fight_id, event_date, fighter_a_id, fighter_b_id,
                   prediction_source, (features_json->>'win_streak_diff')::float AS archived
            FROM past_predictions
            WHERE traits_source IS NULL
              AND fighter_a_id IS NOT NULL AND fighter_b_id IS NOT NULL
              AND event_date IS NOT NULL
        """)).mappings().all()
        streaks = win_streaks(conn, [(r[s], r["event_date"]) for r in rows
                                     for s in ("fighter_a_id", "fighter_b_id")])

        counts: Counter = Counter()
        updates = []
        for r in rows:
            a = streaks[(r["fighter_a_id"], r["event_date"])]
            b = streaks[(r["fighter_b_id"], r["event_date"])]
            updates.append({"id": r["id"], "a": a, "b": b})
            if r["prediction_source"] != "pre_fight_archive" or r["archived"] is None:
                continue
            era = "before the fix" if r["event_date"] < STREAK_FIX else "after the fix"
            counts[era, "rows"] += 1
            if a - b != r["archived"]:
                counts[era, "gap differs"] += 1
            if _sign(a - b) != _sign(r["archived"]):
                counts[era, "hotter fighter differs"] += 1

        logger.info("%d rows to fill", len(updates))
        for era in ("before the fix", "after the fix"):
            logger.info("Archived pre-fight rows %s (%s): %d, streak gap differs from the "
                        "model input on %d, names a different hotter fighter on %d",
                        era, STREAK_FIX, counts[era, "rows"], counts[era, "gap differs"],
                        counts[era, "hotter fighter differs"])

        if write and updates:
            conn.execute(text("""
            UPDATE past_predictions
            SET win_streak_a = :a, win_streak_b = :b, traits_source = 'streak_recomputed'
            WHERE id = :id AND traits_source IS NULL
            """), updates)
            conn.commit()
            logger.info("Stored streaks on %d rows.", len(updates))

        if tott_csv:
            run_physicals(conn, tott_csv, write)
        if not write:
            logger.info("Dry run: nothing written. Rerun with --write to store them.")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--write", action="store_true", help="store the values (default: dry run)")
    p.add_argument("--tott-csv", help="the Greko ufc_fighter_tott.csv written on 2025-12-07")
    a = p.parse_args()
    run(a.write, a.tott_csv)


if __name__ == "__main__":
    main()
