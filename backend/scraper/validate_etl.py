"""
validate_etl.py — Post-ETL data quality validation (Task 3.10)

Runs a suite of checks against the Supabase database to verify that all
ETL phases completed correctly and data quality thresholds are met.

Outputs a timestamped JSON report to backend/scraper/reports/.
Exits with code 0 if all checks pass, 1 if any check fails.
INFO and WARN checks never contribute to a failure: a WARN is a data problem
that a person has to settle, so it is reported (see --round-labels) instead of
stopping feature engineering, retraining and deploys and leaving every
prediction a week stale.

Usage:
    python backend/scraper/validate_etl.py
    python backend/scraper/validate_etl.py --report-dir /custom/path
    python backend/scraper/validate_etl.py --round-labels   # pipeline-health: labels, missing stats and dob only
"""

import sys
import os
import csv
import json
import re
import logging
import argparse
from dataclasses import dataclass
from datetime import datetime, timezone

_HERE    = os.path.dirname(os.path.abspath(__file__))
_BACKEND = os.path.dirname(_HERE)
if _BACKEND not in sys.path:
    sys.path.insert(0, _BACKEND)

from sqlalchemy import text
from db.database import engine

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger("validate_etl")

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

CANONICAL_WEIGHT_CLASSES = {
    "Women's Strawweight", "Women's Flyweight", "Women's Bantamweight",
    "Women's Featherweight", "Light Heavyweight", "Super Heavyweight",
    "Heavyweight", "Middleweight", "Welterweight", "Lightweight",
    "Featherweight", "Bantamweight", "Flyweight", "Catch Weight", "Open Weight",
}

DASH_PLACEHOLDERS = ("'--'", "'---'", "''")

# Columns checked for '--' placeholder removal (Task 3.4 scope)
DASH_CHECK_COLS = {
    "fighter_tott": ["HEIGHT", "WEIGHT", "REACH", "STANCE", "DOB"],
    "fight_stats":  ["SIG.STR. %", "TD %", "CTRL"],
}

# Division ladder, low to high. Used by the identity-integrity oscillation
# check: a fighter moving up or down the ladder is normal, a fighter who drops
# several rungs and then climbs back is two people merged into one row.
DIVISION_LADDER = {
    "Strawweight": 0, "Flyweight": 1, "Bantamweight": 2, "Featherweight": 3,
    "Lightweight": 4, "Welterweight": 5, "Middleweight": 6,
    "Light Heavyweight": 7, "Heavyweight": 8,
    "Women's Strawweight": 0, "Women's Flyweight": 1,
    "Women's Bantamweight": 2, "Women's Featherweight": 3,
}

# A drop of this many divisions followed by a return upward is treated as a
# merged identity. Tuned against the real data: at 3 it isolates the known
# Bruno Silva merge with no false positives, while 2 also flags legitimate
# journeymen (Diego Sanchez, Jeff Monson, Kevin Jackson).
OSCILLATION_DIVISIONS = 3

# Whether the symptom-based identity checks fail the pipeline.
#
# These infer a merged identity from its consequences: a shared name, a fighter
# named in a bout who owns none, a career that drops three divisions and
# returns. Two of them cannot reach zero even when the data is perfect, because
# the UFC really does have two Jean Silvas and two Michael McDonalds, and the
# namesake who never fought really does own no bouts. Seven shared names and
# five such fighters remain today and all of them are legitimate.
#
# Making these blocking would fail post_scrape_clean.py every Sunday, which
# skips archive-predictions and stops feature-engineering, retrain and deploy
# from running at all. They stay informational, and the URL-based checks below
# are the ones that gate the pipeline.
IDENTITY_CHECKS_BLOCKING = False

# Whether the URL-based identity checks fail the pipeline.
#
# These compare two stored facts rather than reasoning from symptoms: a fight's
# fighter FK against the UFCStats URL stored beside it (migration 008), and a
# fighter's name against the names in their own bouts. A disagreement is a
# contradiction in the data, never a fact about the sport, so zero is a floor
# the data can actually sit on - and it does, since
# db/migrations/009_montanha_identity.sql repaired the last violation.
#
# They gate the pipeline, so a merge bug stops the Sunday run instead of
# quietly training a model on a fight filed under the wrong fighter.
URL_IDENTITY_CHECKS_BLOCKING = True


def _identity_threshold_type():
    return "max_count" if IDENTITY_CHECKS_BLOCKING else "info"


def _url_identity_threshold_type():
    return "max_count" if URL_IDENTITY_CHECKS_BLOCKING else "info"

# One-night tournaments ran through 1999, so a fighter legitimately appears
# twice on those cards. Anything after this date is a duplicate-identity bug.
TOURNAMENT_ERA_END = "2000-01-01"

# Minimum row counts — catching accidental truncation
MIN_ROW_COUNTS = {
    "event_details":   750,
    "fighter_details": 4_400,
    "fight_details":   8_400,
    "fight_results":   8_400,
    "fight_stats":     39_000,
    "fighter_tott":    4_400,
}


# ---------------------------------------------------------------------------
# Check helpers
# ---------------------------------------------------------------------------

def _pct(populated, total):
    return round(100.0 * populated / total, 2) if total else 0.0


class CheckResult:
    """Represents one validation check."""

    SYMBOLS = {"PASS": "✓", "FAIL": "✗", "WARN": "⚠", "INFO": "i"}

    def __init__(self, name, value, threshold, threshold_type, detail=""):
        """
        threshold_type:
            min_pct   — value (percentage) must be >= threshold to pass
            min_count — value (integer)    must be >= threshold to pass
            max_count — value (integer)    must be <= threshold to pass
            warn_max_count — value above threshold is WARN, never FAIL
            info      — informational only, never fails
        """
        self.name           = name
        self.value          = value
        self.threshold      = threshold
        self.threshold_type = threshold_type
        self.detail         = detail
        self.status         = self._evaluate()

    def _evaluate(self):
        if self.threshold_type == "info":
            return "INFO"
        if self.threshold_type in ("min_pct", "min_count"):
            return "PASS" if self.value >= self.threshold else "FAIL"
        if self.threshold_type == "max_count":
            return "PASS" if self.value <= self.threshold else "FAIL"
        if self.threshold_type == "warn_max_count":
            return "PASS" if self.value <= self.threshold else "WARN"
        return "UNKNOWN"

    def log(self):
        sym = self.SYMBOLS.get(self.status, "?")
        log.info(f"  {sym}  {self.name}: {self.value}  (threshold: {self.threshold}) → {self.status}")
        if self.detail:
            log.info(f"       {self.detail}")

    def to_dict(self):
        return {
            "name":           self.name,
            "value":          self.value,
            "threshold":      self.threshold,
            "threshold_type": self.threshold_type,
            "status":         self.status,
            "detail":         self.detail,
        }


# ---------------------------------------------------------------------------
# Individual check groups
# ---------------------------------------------------------------------------

def check_fk_completeness(conn):
    results = []
    log.info("\n  [FK Completeness]")

    # fight_details — fighter_a_id / fighter_b_id (exclude placeholder rows)
    for col in ("fighter_a_id", "fighter_b_id"):
        row = conn.execute(text(f"""
            SELECT COUNT(*) AS total, COUNT({col}) AS pop
            FROM fight_details
            WHERE "BOUT" NOT LIKE '%win vs.%'
              AND "BOUT" NOT LIKE '%draw vs.%'
        """)).fetchone()
        pct = _pct(row[1], row[0])
        r = CheckResult(
            f"fight_details.{col} completeness",
            pct, 99.5, "min_pct",
            f"{row[1]:,}/{row[0]:,} rows populated"
        )
        r.log(); results.append(r)

    # fight_results — fighter_id / opponent_id
    for col in ("fighter_id", "opponent_id"):
        row = conn.execute(text(f"""
            SELECT COUNT(*) AS total, COUNT({col}) AS pop FROM fight_results
        """)).fetchone()
        pct = _pct(row[1], row[0])
        r = CheckResult(
            f"fight_results.{col} completeness",
            pct, 99.5, "min_pct",
            f"{row[1]:,}/{row[0]:,} rows populated"
        )
        r.log(); results.append(r)

    # fight_stats — fighter_id / fight_id
    for col, threshold in [("fighter_id", 90.0), ("fight_id", 99.9)]:
        row = conn.execute(text(f"""
            SELECT COUNT(*) AS total, COUNT({col}) AS pop FROM fight_stats
        """)).fetchone()
        pct = _pct(row[1], row[0])
        r = CheckResult(
            f"fight_stats.{col} completeness",
            pct, threshold, "min_pct",
            f"{row[1]:,}/{row[0]:,} rows populated"
        )
        r.log(); results.append(r)

    # fighter_tott — fighter_id
    row = conn.execute(text("""
        SELECT COUNT(*) AS total, COUNT(fighter_id) AS pop FROM fighter_tott
    """)).fetchone()
    pct = _pct(row[1], row[0])
    r = CheckResult(
        "fighter_tott.fighter_id completeness",
        pct, 99.5, "min_pct",
        f"{row[1]:,}/{row[0]:,} rows populated"
    )
    r.log(); results.append(r)

    return results


def check_quality_cleanup(conn):
    results = []
    log.info("\n  [Quality Cleanup]")

    # '--' placeholders gone from fighter_tott and fight_stats
    for table, cols in DASH_CHECK_COLS.items():
        for col in cols:
            count = conn.execute(text(f"""
                SELECT COUNT(*) FROM {table}
                WHERE "{col}" IN ('--', '---', '')
            """)).scalar()
            r = CheckResult(
                f"{table}.{col} — zero dash placeholders",
                count, 0, "max_count",
                f"{count} rows still have '--' / '---' values"
            )
            r.log(); results.append(r)

    # No trailing spaces in METHOD
    trailing = conn.execute(text("""
        SELECT COUNT(*) FROM fight_results
        WHERE "METHOD" != TRIM("METHOD") AND "METHOD" IS NOT NULL
    """)).scalar()
    r = CheckResult(
        "fight_results.METHOD — no trailing spaces",
        trailing, 0, "max_count",
        f"{trailing} rows have untrimmed METHOD"
    )
    r.log(); results.append(r)

    # No embedded newlines in fight_stats stat columns — catches scraper merge bug
    newline_count = conn.execute(text(r"""
        SELECT COUNT(*) FROM fight_stats
        WHERE "KD" LIKE E'%\n%'
    """)).scalar()
    r = CheckResult(
        "fight_stats.KD — no embedded newlines (scraper merge check)",
        newline_count, 0, "max_count",
        f"{newline_count} rows have newline-merged values"
    )
    r.log(); results.append(r)

    return results


def check_derived_columns(conn):
    results = []
    log.info("\n  [Derived Columns]")

    # weight_class contains only canonical values
    rows = conn.execute(text("""
        SELECT DISTINCT weight_class FROM fight_results
        WHERE weight_class IS NOT NULL
    """)).fetchall()
    unknowns = {r[0] for r in rows} - CANONICAL_WEIGHT_CLASSES
    r = CheckResult(
        "weight_class — canonical values only",
        len(unknowns), 0, "max_count",
        f"Unknown values: {unknowns}" if unknowns else "All values canonical"
    )
    r.log(); results.append(r)

    # is_title_fight not NULL where WEIGHTCLASS is known
    null_tf = conn.execute(text("""
        SELECT COUNT(*) FROM fight_results
        WHERE is_title_fight IS NULL AND "WEIGHTCLASS" IS NOT NULL
    """)).scalar()
    r = CheckResult(
        "is_title_fight — no NULLs where WEIGHTCLASS known",
        null_tf, 0, "max_count",
        f"{null_tf} rows have NULL is_title_fight"
    )
    r.log(); results.append(r)

    # is_championship_rounds >= is_title_fight (5-round main events)
    row = conn.execute(text("""
        SELECT
            COUNT(*) FILTER (WHERE is_championship_rounds) AS champ,
            COUNT(*) FILTER (WHERE is_title_fight)         AS title
        FROM fight_results
    """)).fetchone()
    champ, title = row[0], row[1]
    r = CheckResult(
        "is_championship_rounds >= is_title_fight count",
        champ, title, "min_count",
        f"championship_rounds={champ:,}  title_fights={title:,}"
    )
    r.log(); results.append(r)

    # fight_bonus: informational (not tracked on UFCStats)
    has_bonus_col = conn.execute(text("""
        SELECT COUNT(*) FROM information_schema.columns
        WHERE table_name = 'fight_results' AND column_name = 'fight_bonus'
    """)).scalar()
    detail = (
        "fight_bonus column not present — bonuses not tracked on UFCStats.com"
        if not has_bonus_col else "fight_bonus column present (informational)"
    )
    r = CheckResult("fight_bonus distribution", 0, 0, "info", detail)
    r.log(); results.append(r)

    return results


def check_type_parsing(conn):
    results = []
    log.info("\n  [Type Parsing Coverage]")

    fs_total = conn.execute(text("SELECT COUNT(*) FROM fight_stats")).scalar()
    for col, threshold in [
        ("sig_str_landed", 80.0),
        ("ctrl_seconds",   40.0),   # CTRL absent in many older fights
        ("kd_int",         80.0),
        ("sig_str_pct",    80.0),
    ]:
        pop = conn.execute(text(f"SELECT COUNT({col}) FROM fight_stats")).scalar()
        pct = _pct(pop, fs_total)
        r = CheckResult(
            f"fight_stats.{col} parsed coverage",
            pct, threshold, "min_pct",
            f"{pop:,}/{fs_total:,} rows"
        )
        r.log(); results.append(r)

    fr_total = conn.execute(text("SELECT COUNT(*) FROM fight_results")).scalar()
    for col, threshold in [
        ("fight_time_seconds",       90.0),
        ("total_fight_time_seconds", 90.0),
    ]:
        pop = conn.execute(text(f"SELECT COUNT({col}) FROM fight_results")).scalar()
        pct = _pct(pop, fr_total)
        r = CheckResult(
            f"fight_results.{col} parsed coverage",
            pct, threshold, "min_pct",
            f"{pop:,}/{fr_total:,} rows"
        )
        r.log(); results.append(r)

    tott_total = conn.execute(text("SELECT COUNT(*) FROM fighter_tott")).scalar()
    for col, threshold in [
        ("height_inches", 80.0),
        ("weight_lbs",    80.0),
        ("reach_inches",  50.0),
        ("dob_date",      70.0),
    ]:
        pop = conn.execute(text(f"SELECT COUNT({col}) FROM fighter_tott")).scalar()
        pct = _pct(pop, tott_total)
        r = CheckResult(
            f"fighter_tott.{col} parsed coverage",
            pct, threshold, "min_pct",
            f"{pop:,}/{tott_total:,} rows"
        )
        r.log(); results.append(r)

    return results


def check_row_counts(conn):
    results = []
    log.info("\n  [Row Count Guards]")

    for table, minimum in MIN_ROW_COUNTS.items():
        count = conn.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar()
        r = CheckResult(
            f"{table} — minimum row count",
            count, minimum, "min_count",
            f"{count:,} rows  (minimum {minimum:,})"
        )
        r.log(); results.append(r)

    return results


def check_stat_ingestion(conn):
    """Did recent events actually get round-by-round stats?

    Every other stats check here measures the quality of fight_stats rows that
    exist. None of them can see rows that were never written. When UFCStats
    moved per-round data into extra tbody elements in May 2026, the parser
    silently returned nothing, and 13 consecutive events were ingested with
    zero round stats while every check passed and every workflow went green.

    MIN_ROW_COUNTS could not catch it either: fight_stats sat above its 39,000
    floor the whole time, because the floor tests the total, not the increment.

    This asks the only question that would have caught it: does a completed
    event that has fights also have stats for them?
    """
    results = []
    log.info("\n  [Stat Ingestion]")

    rows = conn.execute(text("""
        SELECT e.id, e."EVENT", e.date_proper,
               (SELECT COUNT(*) FROM fight_results fr WHERE fr.event_id = e.id) AS fights
        FROM event_details e
        WHERE e.date_proper >= CURRENT_DATE - INTERVAL '180 days'
          AND (SELECT COUNT(*) FROM fight_results fr WHERE fr.event_id = e.id) > 0
          AND (SELECT COUNT(*) FROM fight_stats  fs WHERE fs.event_id = e.id) = 0
        ORDER BY e.date_proper DESC
    """)).fetchall()
    detail = ", ".join(f"{d} {name[:28]}" for _, name, d, _ in rows[:4]) or \
             "every recent event has round stats"
    r = CheckResult(
        "fight_stats - recent events with fights but no stats",
        len(rows), 0, "max_count", detail
    )
    r.log(); results.append(r)

    # Round stats should keep arriving. A stall shows up here long before the
    # absolute row count drifts far enough to trip any floor.
    latest = conn.execute(text("""
        SELECT MAX(e.date_proper)
        FROM event_details e
        WHERE EXISTS (SELECT 1 FROM fight_stats fs WHERE fs.event_id = e.id)
    """)).scalar()
    stale_days = conn.execute(text("""
        SELECT COALESCE(CURRENT_DATE - MAX(e.date_proper), 9999)
        FROM event_details e
        WHERE EXISTS (SELECT 1 FROM fight_stats fs WHERE fs.event_id = e.id)
    """)).scalar()
    r = CheckResult(
        "fight_stats - days since the newest event with stats",
        int(stale_days), 45, "max_count",
        f"newest event carrying round stats: {latest}"
    )
    r.log(); results.append(r)

    return results


def check_identity_integrity(conn):
    """Correctness checks on fighter identity.

    Every other group in this file measures *coverage* - what fraction of rows
    got populated. Coverage cannot see the failure this group exists for: FK
    resolution keyed on fighter names, so when two fighters shared a name the
    lookup silently kept one and gave that id both careers. Coverage read 100%
    the whole time while 36 bouts sat under the wrong human being.

    So these are thresholded at zero, not at a percentage. A percentage gate is
    structurally blind here - 36 bad rows out of 8,847 passes any sane one.
    """
    results = []
    log.info("\n  [Identity Integrity]")

    # A name shared by two fighter rows is the precondition for the merge bug:
    # the resolver has to pick one, and it picks by heap order.
    rows = conn.execute(text("""
        SELECT lower(trim(coalesce("FIRST", '') || ' ' || coalesce("LAST", ''))) AS nm,
               COUNT(*) AS n
        FROM fighter_details
        WHERE trim(coalesce("FIRST", '') || ' ' || coalesce("LAST", '')) <> ''
        GROUP BY 1
        HAVING COUNT(*) > 1
        ORDER BY 2 DESC, 1
    """)).fetchall()
    r = CheckResult(
        "fighter_details - names shared by multiple fighters",
        len(rows), 0, _identity_threshold_type(),
        ", ".join(f"{nm} x{n}" for nm, n in rows[:6]) or "no shared names"
    )
    r.log(); results.append(r)

    # The UFCStats URL is the real identity. Two rows sharing one means a single
    # person's career is split in half.
    rows = conn.execute(text("""
        SELECT "URL", COUNT(*) AS n
        FROM fighter_details
        WHERE "URL" IS NOT NULL
        GROUP BY "URL"
        HAVING COUNT(*) > 1
        ORDER BY 2 DESC
    """)).fetchall()
    r = CheckResult(
        "fighter_details - duplicate UFCStats URLs",
        len(rows), 0, _identity_threshold_type(),
        f"{len(rows)} URL(s) claimed by more than one fighter row"
    )
    r.log(); results.append(r)

    # build_fighter_lookup() skips rows with an empty LAST, so these can never
    # receive an FK no matter how many times the ETL runs. Mononyms land here.
    rows = conn.execute(text("""
        SELECT id, "FIRST"
        FROM fighter_details
        WHERE coalesce("FIRST", '') <> '' AND coalesce("LAST", '') = ''
        ORDER BY "FIRST"
    """)).fetchall()
    r = CheckResult(
        "fighter_details - rows unreachable by name lookup",
        len(rows), 0, _identity_threshold_type(),
        ", ".join(f"{fid}:{nm}" for fid, nm in rows[:6]) or "all rows reachable"
    )
    r.log(); results.append(r)

    # Two tale-of-the-tape rows for one fighter means the tott linker collided
    # the same way the fight linker did.
    count = conn.execute(text("""
        SELECT COUNT(*) FROM (
            SELECT fighter_id FROM fighter_tott
            WHERE fighter_id IS NOT NULL
            GROUP BY fighter_id HAVING COUNT(*) > 1
        ) t
    """)).scalar()
    r = CheckResult(
        "fighter_tott - fighters with duplicate rows",
        count, 0, _identity_threshold_type(),
        f"{count} fighter(s) with more than one tott row"
    )
    r.log(); results.append(r)

    # The detector that found this whole class: a fighter whose name appears in
    # a BOUT string but who owns no bouts. Their fights went to someone else.
    rows = conn.execute(text("""
        WITH sides AS (
            SELECT lower(trim(split_part("BOUT", ' vs. ', 1))) AS nm
            FROM fight_results WHERE "BOUT" LIKE :sep
            UNION
            SELECT lower(trim(split_part("BOUT", ' vs. ', 2)))
            FROM fight_results WHERE "BOUT" LIKE :sep
        ),
        linked AS (
            SELECT fighter_id AS id FROM fight_results WHERE fighter_id IS NOT NULL
            UNION
            SELECT opponent_id FROM fight_results WHERE opponent_id IS NOT NULL
        ),
        named AS (
            SELECT id, lower(trim(coalesce("FIRST", '') || ' ' || coalesce("LAST", ''))) AS nm
            FROM fighter_details
            WHERE trim(coalesce("FIRST", '') || ' ' || coalesce("LAST", '')) <> ''
        )
        SELECT n.id, n.nm
        FROM named n
        JOIN sides s ON s.nm = n.nm
        WHERE n.id NOT IN (SELECT id FROM linked)
        ORDER BY n.nm
    """), {"sep": "% vs. %"}).fetchall()
    r = CheckResult(
        "fight_results - fighters named in a bout but owning none",
        len(rows), 0, _identity_threshold_type(),
        ", ".join(f"{fid}:{nm}" for fid, nm in rows[:6]) or "no orphaned fighters"
    )
    r.log(); results.append(r)

    # Nobody fights twice on one card outside the tournament era. Two bouts on
    # one event for one id means two people wearing that id.
    count = conn.execute(text("""
        SELECT COUNT(*) FROM (
            SELECT fr.event_id, x.fid
            FROM fight_results fr
            JOIN event_details e ON e.id = fr.event_id
            CROSS JOIN LATERAL (VALUES (fr.fighter_id), (fr.opponent_id)) AS x(fid)
            WHERE x.fid IS NOT NULL AND e.date_proper >= :cutoff
            GROUP BY 1, 2 HAVING COUNT(*) > 1
        ) t
    """), {"cutoff": TOURNAMENT_ERA_END}).scalar()
    r = CheckResult(
        "fight_results - fighter booked twice on one event",
        count, 0, _identity_threshold_type(),
        f"{count} fighter/event pair(s) after {TOURNAMENT_ERA_END}"
    )
    r.log(); results.append(r)

    # Weight-class oscillation. Measured in divisions, not pounds: a pound
    # threshold flags every legitimate 205/265 mover (Couture, Cormier, Pereira)
    # because heavyweight's 265 is a limit rather than a fighting weight.
    rows = conn.execute(text("""
        SELECT x.fid, fr.weight_class
        FROM fight_results fr
        JOIN event_details e ON e.id = fr.event_id
        CROSS JOIN LATERAL (VALUES (fr.fighter_id), (fr.opponent_id)) AS x(fid)
        WHERE x.fid IS NOT NULL AND fr.weight_class IS NOT NULL
        ORDER BY x.fid, e.date_proper
    """)).fetchall()

    career = {}
    for fid, wc in rows:
        if wc in DIVISION_LADDER:
            career.setdefault(fid, []).append(DIVISION_LADDER[wc])

    def _oscillates(divs):
        """True if the career drops OSCILLATION_DIVISIONS rungs, then returns."""
        for i in range(len(divs) - 1):
            for j in range(i + 1, len(divs)):
                if divs[i] - divs[j] < OSCILLATION_DIVISIONS:
                    continue
                if any(divs[k] >= divs[i] for k in range(j + 1, len(divs))):
                    return True
        return False

    offenders = [fid for fid, divs in career.items() if _oscillates(divs)]
    r = CheckResult(
        "fight_results - impossible weight-class oscillation",
        len(offenders), 0, _identity_threshold_type(),
        ", ".join(offenders[:6]) or
        f"no career drops {OSCILLATION_DIVISIONS}+ divisions and returns"
    )
    r.log(); results.append(r)

    # The direct test the checks above approximate. fight_details stores each
    # fighter's UFCStats URL (migration 008), which names exactly one person, so
    # a stored FK can be compared with the fighter that URL belongs to instead
    # of inferred from symptoms. A URL claimed by two fighter rows (a duplicate
    # counted above) accepts either id, so this check reports only disagreement.
    rows = conn.execute(text("""
        SELECT fd.id, x.side, x.fk, x.url,
               EXISTS (SELECT 1 FROM fighter_details f WHERE f."URL" = x.url) AS url_known
        FROM fight_details fd
        CROSS JOIN LATERAL (VALUES ('a', fd.fighter_a_id, fd.fighter_a_url),
                                   ('b', fd.fighter_b_id, fd.fighter_b_url)) AS x(side, fk, url)
        WHERE x.url IS NOT NULL
          AND x.fk IS NOT NULL
          AND NOT EXISTS (SELECT 1 FROM fighter_details f
                          WHERE f."URL" = x.url AND f.id = x.fk)
        ORDER BY fd.id, x.side
    """)).fetchall()
    r = CheckResult(
        "fight_details - fighter FK disagrees with stored UFCStats URL",
        len(rows), 0, _url_identity_threshold_type(),
        ", ".join(
            f"{fid}.{side}:{fk}->{url.rsplit('/', 1)[-1][:8] if known else 'unknown URL'}"
            for fid, side, fk, url, known in rows[:6]
        ) or "every stored URL agrees with its FK"
    )
    r.log(); results.append(r)

    # The check above cannot see a fighter row whose *name* is wrong, because
    # both the FK and the URL can agree while the name attached to them belongs
    # to someone else - the defect 009 repaired. BOUT names the two fighters in
    # order and fight_details stores a URL for each side, so a fighter's own
    # bouts are a reference for their name that needs no scraping.
    #
    # A fighter is reported only when *none* of their bouts carry their stored
    # name. One bout in a different spelling is a rename or a typo in the source
    # (UFCStats now calls Kai Kamaka "Kai Kamaka III"); no bout at all matching
    # means the row is named after a different person.
    rows = conn.execute(text("""
        WITH sides AS (
            SELECT x.url, trim(x.nm) AS bout_name
            FROM fight_details fd
            CROSS JOIN LATERAL (VALUES (fd.fighter_a_url, split_part(fd."BOUT", ' vs. ', 1)),
                                       (fd.fighter_b_url, split_part(fd."BOUT", ' vs. ', 2))) AS x(url, nm)
            WHERE x.url IS NOT NULL AND fd."BOUT" LIKE :sep
        ),
        named AS (
            SELECT f.id,
                   trim(coalesce(f."FIRST", '') || ' ' || coalesce(f."LAST", '')) AS db_name,
                   s.bout_name
            FROM sides s
            JOIN fighter_details f ON f."URL" = s.url
        )
        SELECT id, db_name, string_agg(DISTINCT bout_name, ' / ') AS bout_names
        FROM named
        GROUP BY id, db_name
        HAVING COUNT(*) FILTER (WHERE lower(db_name) = lower(bout_name)) = 0
        ORDER BY db_name
    """), {"sep": "% vs. %"}).fetchall()
    r = CheckResult(
        "fighter_details - name matches none of the fighter's own bouts",
        len(rows), 0, _url_identity_threshold_type(),
        ", ".join(f"{fid}:{db_name} fought as {bout_names}" for fid, db_name, bout_names in rows[:4])
        or "every fighter's name appears in at least one of their bouts"
    )
    r.log(); results.append(r)

    # past_predictions keeps its own copy of who fought and who won. An identity
    # repair that re-points fighter_a_id/fighter_b_id but not the winner columns
    # leaves a winner who is neither fighter in the row (migration 014 repaired
    # 21 such rows). Every consumer reads "A won" as actual_winner_id =
    # fighter_a_id, so a stale id is silently scored as a B win. Blocking, at
    # zero: one stale row changes Brier, ROC-AUC and the winner shown.
    for col, label in [("actual_winner_id", "stored winner"),
                       ("predicted_winner_id", "stored pick")]:
        rows = conn.execute(text(f"""
            SELECT fight_id, prediction_source, {col}
            FROM past_predictions
            WHERE {col} IS NOT NULL
              AND {col} NOT IN (fighter_a_id, fighter_b_id)
            ORDER BY fight_id
        """)).fetchall()
        r = CheckResult(
            f"past_predictions - {label} is neither fighter in the row",
            len(rows), 0, "max_count",
            ", ".join(f"{fid}({src}):{wid}" for fid, src, wid in rows[:6])
            or f"every {label} is one of the row's two fighters"
        )
        r.log(); results.append(r)

    # The winner can also be one of the two fighters and still be the wrong
    # one. fight_results is the record the scorecard is graded against.
    rows = conn.execute(text("""
        SELECT pp.fight_id, pp.prediction_source, pp.actual_winner_id, fr.fighter_id
        FROM past_predictions pp
        JOIN fight_results fr ON fr.fight_id = pp.fight_id
        WHERE pp.actual_winner_id IS NOT NULL
          AND pp.actual_winner_id IS DISTINCT FROM fr.fighter_id
        ORDER BY pp.fight_id
    """)).fetchall()
    r = CheckResult(
        "past_predictions - stored winner disagrees with fight_results",
        len(rows), 0, "max_count",
        ", ".join(f"{fid}({src}):{pw}!={fw}" for fid, src, pw, fw in rows[:6])
        or "every stored winner matches fight_results"
    )
    r.log(); results.append(r)

    # A stored fighter name that holds a whole bout ("Rongzhu vs. Kody Steele").
    # An old backfill split the bout string and mishandled single-name fighters;
    # migration 026 repaired the five it left. The ids were right, so scoring
    # is unaffected and this warns rather than blocks, but every page that
    # prints the stored name shows the wrong text, sometimes the opponent's.
    rows = conn.execute(text("""
        SELECT 'past_predictions' AS tbl, fight_id FROM past_predictions
        WHERE fighter_a_name LIKE '% vs. %' OR fighter_b_name LIKE '% vs. %'
        UNION ALL
        SELECT 'upcoming_fights', id FROM upcoming_fights
        WHERE fighter_a_name LIKE '% vs. %' OR fighter_b_name LIKE '% vs. %'
        ORDER BY 1, 2
    """)).fetchall()
    r = CheckResult(
        "stored fighter names - name holds a whole bout",
        len(rows), 0, "warn_max_count",
        ", ".join(f"{tbl}:{fid}" for tbl, fid in rows[:6])
        or "no stored fighter name contains ' vs. '"
    )
    r.log(); results.append(r)

    # A tale-of-the-tape row carrying another fighter's URL means a profile
    # scrape matched a namesake by name and overwrote the row (issue #51).
    rows = conn.execute(text("""
        SELECT t.id
        FROM fighter_tott t
        JOIN fighter_details f ON f.id = t.fighter_id
        WHERE t."URL" IS DISTINCT FROM f."URL"
        ORDER BY 1
    """)).fetchall()
    r = CheckResult(
        "fighter_tott - URL is not its own fighter's",
        len(rows), 0, "warn_max_count",
        ", ".join(tid for (tid,) in rows[:6])
        or "every tale-of-the-tape row carries its own fighter's URL"
    )
    r.log(); results.append(r)

    # Fights with no stored URL can only be checked by name, which is the
    # method the check above exists to replace. Tracked so the gap stays visible.
    total, with_urls = conn.execute(text("""
        SELECT COUNT(*),
               COUNT(*) FILTER (WHERE fighter_a_url IS NOT NULL AND fighter_b_url IS NOT NULL)
        FROM fight_details
    """)).one()
    r = CheckResult(
        "fight_details - fights with both fighter URLs stored (%)",
        _pct(with_urls, total), 0, "info",
        f"{with_urls:,} / {total:,} fights verifiable by URL"
    )
    r.log(); results.append(r)

    return results


# ---------------------------------------------------------------------------
# Round labels
# ---------------------------------------------------------------------------
#
# Three data checks, all WARN, never FAIL:
#
#   round labels   each fighter's ROUND labels are exactly 1 to the fight's
#                  recorded finish round, once each. The parser broke this twice:
#                  it dropped round 1 and relabelled the rest on every card from
#                  Dec 2025 to May 2026, and after UFCStats changed its page shape
#                  in Nov 2026 it stored UFC 1's rounds as '2'.
#   missing stats  every fight with a result has at least one fight_stats row.
#                  13 events went in with none in May 2026 while every workflow
#                  was green. check_stat_ingestion still FAILs a recent event with
#                  no stats at all; this catches single fights, at any date.
#   dob            fighter_tott.dob_date equals its parsed "DOB" text. Phase 3
#                  parses the text only into a NULL date, while the scraper
#                  rewrites the text on every profile scrape, so a date UFCStats
#                  corrects never reaches dob_date. Kopylov and Nicoll sat a year
#                  or more off that way until Dec 2026, and age is the model's
#                  top feature. The text is not always the right side, so a
#                  mismatch is for a person to settle against other sources.
#
# Failing the run would only stop retraining and deploys and leave predictions a
# week stale. pipeline-health runs all three daily (--round-labels) and opens
# its own "Round labels need attention" issue instead.
#
# Known gaps are excused by STATS_EXCEPTIONS: one row per id and check, with a
# reason. The id is a fight id for the fight checks and a fighter id for dob. An
# exception that no longer applies is listed so it can be removed.

STATS_EXCEPTIONS = os.path.join(_HERE, "stats_exceptions.csv")
EXCEPTION_CHECKS = ("round-labels", "missing-stats", "dob")
_ROUND_RE = re.compile(r"^(?:Round\s+)?(\d+)$")


@dataclass
class LabelMismatch:
    fight_id: str
    finish_round: object          # int, or the raw value when it is not a number
    labels: dict                  # fighter name (or "(no fighter)") -> sorted labels as text
    bout: str = ""
    event_date: object = None

    def line(self):
        who = "; ".join(f"{name}: {', '.join(lbls) or '-'}" for name, lbls in sorted(self.labels.items()))
        where = " ".join(str(x) for x in (self.event_date, self.bout) if x)
        finish = "no recorded result" if self.finish_round in (None, "") else f"finish round {self.finish_round}"
        return f"`{self.fight_id}`{' ' + where if where else ''} - {finish}; {who}"


def _label_key(raw):
    """Sort key and display text for one stored ROUND value, NULL included."""
    if raw is None:
        return (2, 0, "NULL")
    m = _ROUND_RE.match(str(raw).strip())
    return (0, int(m.group(1)), m.group(1)) if m else (1, 0, str(raw))


def round_label_mismatches(stat_rows, finish_rounds):
    """
    stat_rows:     iterable of (fight_id, fighter, round) - fighter and round may be None.
    finish_rounds: {fight_id: recorded finish round, as stored}.
    Returns a LabelMismatch for every fight with rows whose labels are not
    exactly 1..finish round, once each, for exactly two fighters.
    """
    by_fight = {}
    for fight_id, fighter, rnd in stat_rows:
        if fight_id is None:
            continue
        name = fighter if fighter else "(no fighter)"
        by_fight.setdefault(fight_id, {}).setdefault(name, []).append(_label_key(rnd))

    out = []
    for fight_id, fighters in by_fight.items():
        raw_finish = finish_rounds.get(fight_id)
        try:
            finish = int(str(raw_finish).strip())
        except (TypeError, ValueError):
            finish = None
        want = [(0, n, str(n)) for n in range(1, finish + 1)] if finish else None
        ok = (want is not None and len(fighters) == 2 and "(no fighter)" not in fighters
              and all(sorted(keys) == want for keys in fighters.values()))
        if not ok:
            out.append(LabelMismatch(
                fight_id, finish if finish else raw_finish,
                {name: [k[2] for k in sorted(keys)] for name, keys in fighters.items()}))
    return sorted(out, key=lambda m: m.fight_id)


def load_stats_exceptions(path=STATS_EXCEPTIONS):
    """{check: {id: reason}} for each of EXCEPTION_CHECKS.

    Raises ValueError on a missing field, an unknown check or a duplicate row.
    """
    out = {c: {} for c in EXCEPTION_CHECKS}
    name = os.path.basename(path)
    with open(path, newline="", encoding="utf-8") as f:
        for i, row in enumerate(csv.DictReader(f), start=2):
            fid, check, reason = ((row.get(k) or "").strip() for k in ("id", "check", "reason"))
            if not fid or not check or not reason:
                raise ValueError(f"{name} line {i}: id, check and reason are required")
            if check not in out:
                raise ValueError(f"{name} line {i}: unknown check {check!r}, expected one of {EXCEPTION_CHECKS}")
            if fid in out[check]:
                raise ValueError(f"{name} line {i}: {fid} is listed twice for {check}")
            out[check][fid] = reason
    return out


@dataclass
class MissingStats:
    fight_id: str
    bout: str = ""
    event_date: object = None

    def line(self):
        where = " ".join(str(x) for x in (self.event_date, self.bout) if x)
        return f"`{self.fight_id}`{' ' + where if where else ''} - a result but no fight_stats rows"


def parse_dob_text(raw):
    """The date phase 3 parses from a "DOB" value ("Apr 01, 1988"); None when blank or '--'.

    Raises ValueError when the text is present but not a date.
    """
    if raw is None or not raw.strip() or raw.strip() == "--":
        return None
    return datetime.strptime(" ".join(raw.split()), "%b %d, %Y").date()


@dataclass
class DobMismatch:
    fighter_id: str
    fighter: str
    dob_text: object
    dob_date: object
    problem: str

    @property
    def fight_id(self):           # the id the exceptions file and _section key on
        return self.fighter_id

    def line(self):
        return (f"`{self.fighter_id}` {self.fighter or '(no name)'} - DOB text {self.dob_text!r}, "
                f"dob_date {self.dob_date or 'NULL'}: {self.problem}")


def dob_mismatches(tott_rows):
    """tott_rows: (fighter_id, fighter, DOB text, dob_date). A DobMismatch per row whose
    dob_date is not exactly the date its text parses to, NULL with no text included."""
    out = []
    for fighter_id, fighter, raw, stored in tott_rows:
        try:
            parsed = parse_dob_text(raw)
        except ValueError:
            out.append(DobMismatch(fighter_id, fighter, raw, stored, "the text is not a date"))
            continue
        if parsed == stored:
            continue
        if parsed is None:
            problem = "a date with no DOB text"
        elif stored is None:
            problem = f"the text parses to {parsed} but dob_date is NULL"
        else:
            problem = f"the text parses to {parsed}"
        out.append(DobMismatch(fighter_id, fighter, raw, stored, problem))
    return sorted(out, key=lambda m: m.fighter_id)


@dataclass
class StatsStatus:
    labels_unexpected: list      # LabelMismatch not excused
    labels_excused: list
    labels_now_ok: list          # excepted fight ids whose labels now match
    missing_unexpected: list     # MissingStats not excused
    missing_excused: list
    missing_now_ok: list         # excepted fight ids that now have stats
    dob_unexpected: list = None  # DobMismatch not excused
    dob_excused: list = None
    dob_now_ok: list = None      # excepted fighter ids whose date now matches
    error: object = None         # why the exceptions file could not be read

    def __post_init__(self):
        for f in ("dob_unexpected", "dob_excused", "dob_now_ok"):
            if getattr(self, f) is None:
                setattr(self, f, [])

    @property
    def clean(self):
        return not (self.labels_unexpected or self.missing_unexpected or self.dob_unexpected or self.error)


def stats_status(conn, exceptions_path=STATS_EXCEPTIONS):
    """The shared check behind validate_etl and pipeline-health. Reads only."""
    rows = conn.execute(text(
        'SELECT fight_id, "FIGHTER", "ROUND" FROM fight_stats')).fetchall()
    # From fight_details, so a fight with stats but no result row still shows its bout.
    meta = {r.fight_id: r for r in conn.execute(text("""
        SELECT fd.id AS fight_id, fr."ROUND" AS finish_round, fd."BOUT" AS bout, e.date_proper,
               (fr.fight_id IS NOT NULL) AS has_result
        FROM fight_details fd
        LEFT JOIN fight_results fr ON fr.fight_id = fd.id
        LEFT JOIN event_details e  ON e.id = fd.event_id
    """)).fetchall()}

    mismatches = round_label_mismatches(
        rows, {fid: m.finish_round for fid, m in meta.items()})
    for m in mismatches:
        if m.fight_id in meta:
            m.bout, m.event_date = meta[m.fight_id].bout, meta[m.fight_id].date_proper
    with_stats = {r[0] for r in rows}
    missing = [MissingStats(fid, m.bout, m.date_proper) for fid, m in sorted(meta.items())
               if m.has_result and fid not in with_stats]
    # Keyed by fighter_id, the id the features join on; a row with none keeps its own id.
    dobs = dob_mismatches(conn.execute(text(
        'SELECT COALESCE(fighter_id, id), "FIGHTER", "DOB", dob_date FROM fighter_tott')).fetchall())

    try:
        exc, error = load_stats_exceptions(exceptions_path), None
    except (OSError, ValueError) as e:
        exc, error = {c: {} for c in EXCEPTION_CHECKS}, str(e)
    lab, mis, dob = exc["round-labels"], exc["missing-stats"], exc["dob"]
    bad = {m.fight_id for m in mismatches}
    bad_dob = {m.fighter_id for m in dobs}
    return StatsStatus(
        labels_unexpected=[m for m in mismatches if m.fight_id not in lab],
        labels_excused=[m for m in mismatches if m.fight_id in lab],
        labels_now_ok=sorted(f for f in lab if f in with_stats and f not in bad),
        missing_unexpected=[m for m in missing if m.fight_id not in mis],
        missing_excused=[m for m in missing if m.fight_id in mis],
        missing_now_ok=sorted(f for f in mis if f in with_stats),
        dob_unexpected=[m for m in dobs if m.fighter_id not in dob],
        dob_excused=[m for m in dobs if m.fighter_id in dob],
        dob_now_ok=sorted(f for f in dob if f not in bad_dob),
        error=error,
    )


def _ids(ids, n=20):
    return ", ".join(ids[:n]) + (" ..." if len(ids) > n else "")


def check_round_labels(conn):
    results = []
    log.info("\n  [Round Labels, Missing Stats and Dates of Birth]")
    st = stats_status(conn)

    def add(name, value, ttype, detail):
        r = CheckResult(name, value, 0 if ttype == "warn_max_count" else None, ttype, detail)
        r.log(); results.append(r)

    if st.error:
        add("stats exceptions: file unreadable", 1, "warn_max_count",
            f"{st.error}; nothing is excused until it is fixed")
    add("round labels: fights not 1 to finish round (not in exceptions file)",
        len(st.labels_unexpected), "warn_max_count",
        "; ".join(m.line() for m in st.labels_unexpected[:5])
        + (" ..." if len(st.labels_unexpected) > 5 else "")
        or "every fight with stats is labelled 1 to its finish round")
    add("round labels: mismatches excused by exceptions file", len(st.labels_excused), "info",
        os.path.basename(STATS_EXCEPTIONS))
    add("round labels: exceptions that now match (remove them)", len(st.labels_now_ok), "info",
        _ids(st.labels_now_ok))
    add("missing stats: fights with a result and no stats (not in exceptions file)",
        len(st.missing_unexpected), "warn_max_count",
        "; ".join(m.line() for m in st.missing_unexpected[:5])
        + (" ..." if len(st.missing_unexpected) > 5 else "")
        or "every fight with a result has round stats")
    add("missing stats: fights excused by exceptions file", len(st.missing_excused), "info",
        os.path.basename(STATS_EXCEPTIONS))
    add("missing stats: exceptions that now have stats (remove them)", len(st.missing_now_ok), "info",
        _ids(st.missing_now_ok))
    add("dob: dob_date not the parsed DOB text (not in exceptions file)",
        len(st.dob_unexpected), "warn_max_count",
        "; ".join(m.line() for m in st.dob_unexpected[:5])
        + (" ..." if len(st.dob_unexpected) > 5 else "")
        or "every dob_date is its parsed DOB text")
    add("dob: mismatches excused by exceptions file", len(st.dob_excused), "info",
        os.path.basename(STATS_EXCEPTIONS))
    add("dob: exceptions that now match (remove them)", len(st.dob_now_ok), "info",
        _ids(st.dob_now_ok))
    return results


ISSUE_LINE_LIMIT = 300  # per section; a GitHub comment holds 65,536 characters


def _section(title, problems, excused, now_ok, ok_text, now_ok_text, noun="fight(s)"):
    print(f"### {title}\n")
    if problems:
        print(f"**{len(problems)} {noun}** not in `{os.path.basename(STATS_EXCEPTIONS)}`:\n")
        for m in problems[:ISSUE_LINE_LIMIT]:
            print(f"- {m.line()}")
        if len(problems) > ISSUE_LINE_LIMIT:
            print(f"- ... and {len(problems) - ISSUE_LINE_LIMIT} more")
        print()
    else:
        print(f"{ok_text}\n")
    print(f"{len(excused)} excused by the exceptions file.")
    if now_ok:
        print(f"{len(now_ok)} exception(s) {now_ok_text} and can be removed: "
              + ", ".join(f"`{f}`" for f in now_ok[:50]) + (" ..." if len(now_ok) > 50 else ""))
    print()


def round_labels_report(exceptions_path=STATS_EXCEPTIONS):
    """--round-labels: Markdown for the pipeline-health issue. Exit 0 clean, 1 problems."""
    with engine.connect() as conn:
        st = stats_status(conn, exceptions_path)
    if st.error:
        print(f"**Exceptions file unreadable:** {st.error}. Nothing is excused until it is fixed.\n")
    _section("Round labels not exactly 1 to the finish round",
             st.labels_unexpected, st.labels_excused, st.labels_now_ok,
             "Every fight with stats is labelled 1 to its finish round.", "now match")
    _section("Fights with a result but no stats",
             st.missing_unexpected, st.missing_excused, st.missing_now_ok,
             "Every fight with a result has round stats.", "now have stats")
    _section("Dates of birth that don't match the DOB text",
             st.dob_unexpected, st.dob_excused, st.dob_now_ok,
             "Every dob_date is its parsed DOB text.", "now match", noun="fighter(s)")
    return 0 if st.clean else 1

# ---------------------------------------------------------------------------
# Main validation runner
# ---------------------------------------------------------------------------

def run_validation():
    log.info("")
    log.info("=" * 70)
    log.info("  validate_etl.py — ETL Data Quality Validation")
    log.info("=" * 70)

    all_results = []

    with engine.connect() as conn:
        all_results += check_fk_completeness(conn)
        all_results += check_quality_cleanup(conn)
        all_results += check_derived_columns(conn)
        all_results += check_type_parsing(conn)
        all_results += check_row_counts(conn)
        all_results += check_identity_integrity(conn)
        all_results += check_stat_ingestion(conn)
        all_results += check_round_labels(conn)

    passed  = sum(1 for r in all_results if r.status == "PASS")
    failed  = sum(1 for r in all_results if r.status == "FAIL")
    warned  = sum(1 for r in all_results if r.status == "WARN")
    info    = sum(1 for r in all_results if r.status == "INFO")
    overall = "PASS" if failed == 0 else "FAIL"

    log.info("")
    log.info("=" * 70)
    log.info("  SUMMARY")
    log.info("=" * 70)
    log.info(f"  Passed:       {passed}")
    log.info(f"  Failed:       {failed}")
    log.info(f"  Warnings:     {warned}  (never fail the run; pipeline-health opens an issue)")
    log.info(f"  Informational:{info}")
    log.info(f"  Overall:      {overall}")

    identity = [r for r in all_results if r.status == "INFO"
                and r.threshold_type == "info" and isinstance(r.value, int)
                and r.value > 0 and " - " in r.name]
    if identity and not IDENTITY_CHECKS_BLOCKING:
        log.warning("")
        log.warning("  Identity symptoms (non-blocking - each needs a human to say "
                    "whether it is two people or one):")
        for r in identity:
            log.warning(f"    !  {r.name}: {r.value}")

    for r in all_results:
        if r.status == "WARN":
            log.warning(f"    ⚠  {r.name}: {r.value}  - {r.detail}")

    if failed:
        log.error("\n  FAILED checks:")
        for r in all_results:
            if r.status == "FAIL":
                log.error(f"    ✗  {r.name}: {r.value} (threshold: {r.threshold})")

    return all_results, overall


def write_report(all_results, overall, report_dir):
    os.makedirs(report_dir, exist_ok=True)
    ts       = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    filename = f"etl_validation_{ts}.json"
    path     = os.path.join(report_dir, filename)

    report = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "overall":   overall,
        "passed":    sum(1 for r in all_results if r.status == "PASS"),
        "failed":    sum(1 for r in all_results if r.status == "FAIL"),
        "warned":    sum(1 for r in all_results if r.status == "WARN"),
        "info":      sum(1 for r in all_results if r.status == "INFO"),
        "checks":    [r.to_dict() for r in all_results],
    }

    with open(path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)

    log.info(f"\n  Report written to: {path}")
    return path


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def parse_args():
    parser = argparse.ArgumentParser(
        description="Validate ETL data quality after post_scrape_clean.py."
    )
    parser.add_argument(
        "--report-dir",
        default=os.path.join(_HERE, "reports"),
        help="Directory to write JSON report (default: backend/scraper/reports/)",
    )
    parser.add_argument(
        "--round-labels",
        action="store_true",
        help="Run only the round-label, missing-stats and dob checks and print them as "
             "Markdown for the pipeline-health issue. Exit 0 clean, 1 problems, 2 the check broke.",
    )
    parser.add_argument(
        "--exceptions",
        default=STATS_EXCEPTIONS,
        help="With --round-labels: the exceptions file to use (default: stats_exceptions.csv)",
    )
    return parser.parse_args()


def main():
    args = parse_args()
    if args.round_labels:
        # 2, not 1, when the check itself breaks: pipeline-health opens the
        # labels issue on 1 and must not file a database outage as bad labels.
        try:
            code = round_labels_report(args.exceptions)
        except Exception:
            log.exception("round-label check could not run")
            code = 2
        sys.exit(code)
    all_results, overall = run_validation()
    write_report(all_results, overall, args.report_dir)
    sys.exit(0 if overall == "PASS" else 1)


if __name__ == "__main__":
    main()
