"""archive_completed_predictions.py — Freeze pre-fight predictions before retrain.

Copies upcoming_predictions rows into past_predictions (prediction_source =
'pre_fight_archive') for any upcoming_fight whose event has already occurred
AND whose fighters now appear in a completed fight_details row.

Run this AFTER the weekly scraper ingests new completed fight data but BEFORE
the feature-engineering pipeline rebuilds training_data.parquet.  That ordering
guarantees the archived features_json snapshot is free of look-ahead bias.

Usage:
    cd backend && python scraper/archive_completed_predictions.py
    cd backend && python scraper/archive_completed_predictions.py --dry-run
"""

from __future__ import annotations

import argparse
import json
import logging
import random
import string
import sys
import os

backend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, backend_dir)

from sqlalchemy import text

from analytics import pre_fight_traits
from db.database import engine

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)
logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# ID generation (same pattern as compute_past_predictions.py)
# ---------------------------------------------------------------------------


NO_WINNER_OUTCOMES = ("D/D", "NC/NC")


def score_pick(predicted_winner_id, actual_winner_id, outcome):
    """True or False once the result is in; None while it is not.

    A draw or no contest scores as wrong: the model always picks a winner, and
    neither fighter won.
    """
    if outcome in NO_WINNER_OUTCOMES:
        return False
    if not actual_winner_id:
        return None
    return predicted_winner_id == actual_winner_id

def _load_existing_ids() -> set:
    existing: set = set()
    tables = [
        "event_details", "fighter_details", "fight_details",
        "fight_results", "fight_stats", "fighter_tott",
        "upcoming_events", "upcoming_fights", "upcoming_predictions",
        "past_predictions",
    ]
    with engine.connect() as conn:
        for table in tables:
            try:
                for row in conn.execute(text(f"SELECT id FROM {table}")):
                    existing.add(row[0])
            except Exception:
                continue
    return existing


def _new_id(existing_ids: set) -> str:
    chars = string.ascii_uppercase + string.digits
    while True:
        candidate = "".join(random.choices(chars, k=8))
        if candidate not in existing_ids:
            existing_ids.add(candidate)
            return candidate


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def integrity_flags(r) -> dict:
    """Columns that record whether this row was written before its fight started.

    freeze_at is prediction_freeze_at(): the card section's start, or the
    fallback before the event day. compute_predictions.py and fetch_odds.py
    no longer write after it, so both flags should come out FALSE. They are
    computed here anyway so a row that slipped through is excluded from
    scored_predictions rather than counted.
    """
    freeze = r["freeze_at"]
    predicted = r.get("pre_fight_predicted_at")
    odds_at = r.get("odds_scraped_at")
    return {
        "section_start_at":       r.get("section_start_at"),
        "prediction_after_start": bool(predicted is not None and predicted >= freeze),
        # Unknown (NULL) unless the odds have a capture time; only FALSE is scored.
        "odds_after_start":       None if r.get("odds_a") is None or odds_at is None else odds_at >= freeze,
        "odds_scraped_at":        odds_at,
    }


def run(dry_run: bool = False) -> None:
    # ------------------------------------------------------------------
    # 1. Find upcoming fights whose event has passed and that have a
    #    prediction, matched bidirectionally against completed fight_details.
    # ------------------------------------------------------------------
    logger.info("Querying completed upcoming fights with predictions...")

    with engine.connect() as conn:
        rows = conn.execute(text("""
            SELECT
                uf.id                AS upcoming_fight_id,
                uf.fighter_a_id,
                uf.fighter_b_id,
                uf.fighter_a_name,
                uf.fighter_b_name,
                uf.weight_class      AS uf_weight_class,
                uf.odds_a,
                uf.odds_b,
                uf.implied_prob_a,
                uf.implied_prob_b,
                uf.odds_scraped_at,
                uf.section_start_at,
                prediction_freeze_at(uf.section_start_at, ue.date_proper) AS freeze_at,
                up.win_prob_a,
                up.win_prob_b,
                up.method_ko_tko     AS pred_method_ko_tko,
                up.method_sub        AS pred_method_sub,
                up.method_dec        AS pred_method_dec,
                up.model_version,
                up.features_json,
                up.explanation_json,
                up.explanation_status,
                up.pipeline_version,
                up.predicted_at      AS pre_fight_predicted_at,
                up.height_a_inches, up.height_b_inches,
                up.reach_a_inches, up.reach_b_inches,
                up.win_streak_a, up.win_streak_b,
                fd.id                AS fight_id,
                fd.event_id,
                e."EVENT"            AS event_name,
                e.date_proper        AS event_date,
                fr."METHOD"          AS actual_method,
                -- A draw or no contest has no winner. fight_results.fighter_id
                -- is then just the first fighter in the bout.
                CASE WHEN fr."OUTCOME" IN ('D/D', 'NC/NC') THEN NULL
                     ELSE fr.fighter_id END AS actual_winner_id,
                fr."OUTCOME"         AS actual_outcome,
                fr.weight_class      AS fr_weight_class
            FROM upcoming_fights uf
            JOIN upcoming_events ue ON ue.id = uf.event_id
            JOIN upcoming_predictions up ON up.fight_id = uf.id
            -- Match against completed fights, either fighter order.
            -- Constrain to within 14 days of the upcoming event date to prevent
            -- rematches (same fighter pair, older fight_details row) from matching.
            JOIN fight_details fd ON (
                (fd.fighter_a_id = uf.fighter_a_id AND fd.fighter_b_id = uf.fighter_b_id)
                OR
                (fd.fighter_a_id = uf.fighter_b_id AND fd.fighter_b_id = uf.fighter_a_id)
            )
            JOIN event_details e ON e.id = fd.event_id
                AND ABS(e.date_proper - ue.date_proper) <= 14
            LEFT JOIN fight_results fr ON fr.fight_id = fd.id
            WHERE ue.date_proper < CURRENT_DATE
              AND uf.fighter_a_id IS NOT NULL
              AND uf.fighter_b_id IS NOT NULL
              AND (uf.archived IS NULL OR uf.archived = FALSE)
              -- A pre-fight snapshot must have been computed on or before the
              -- event. A prediction dated after the event is a post-event
              -- recompute, not a genuine pre-fight prediction, and must never be
              -- frozen as one (this is what would have fabricated a UFC 329
              -- pre-fight record from a 2026-07-13 recompute of a 2026-07-11 event).
              AND up.predicted_at::date <= ue.date_proper
        """)).mappings().all()

        # Surface, rather than silently skip, any prediction refused above for
        # being computed after its event date.
        post_event = conn.execute(text("""
            SELECT COUNT(*)
            FROM upcoming_fights uf
            JOIN upcoming_events ue ON ue.id = uf.event_id
            JOIN upcoming_predictions up ON up.fight_id = uf.id
            WHERE ue.date_proper < CURRENT_DATE
              AND (uf.archived IS NULL OR uf.archived = FALSE)
              AND up.predicted_at::date > ue.date_proper
        """)).scalar() or 0

    if post_event:
        logger.warning(
            "Refused to archive %d prediction(s) computed AFTER the event date — "
            "these are post-event recomputes, not pre-fight snapshots.",
            post_event,
        )
    logger.info("Found %d predicted fight(s) eligible for archiving.", len(rows))

    existing_ids = _load_existing_ids()
    archived_count = 0
    skipped_count  = 0
    flagged_count  = 0

    for r in rows:
        fight_id         = r["fight_id"]
        upcoming_id      = r["upcoming_fight_id"]
        fighter_a_id     = r["fighter_a_id"]
        fighter_b_id     = r["fighter_b_id"]
        win_prob_a       = r["win_prob_a"]
        win_prob_b       = r["win_prob_b"]
        actual_winner_id = r["actual_winner_id"]

        # ------------------------------------------------------------------
        # 2. Idempotency: skip if already archived for this fight
        # ------------------------------------------------------------------
        with engine.connect() as conn:
            exists = conn.execute(text("""
                SELECT 1 FROM past_predictions
                WHERE fight_id = :fight_id
                  AND prediction_source = 'pre_fight_archive'
                LIMIT 1
            """), {"fight_id": fight_id}).first()

        if exists:
            logger.info("Fight %s already archived — skipping.", fight_id)
            skipped_count += 1
            continue

        # ------------------------------------------------------------------
        # 3. Derive correctness metrics
        # ------------------------------------------------------------------
        predicted_winner_id = fighter_a_id if (win_prob_a or 0) >= 0.5 else fighter_b_id
        is_correct          = score_pick(predicted_winner_id, actual_winner_id, r["actual_outcome"])
        confidence          = (max(win_prob_a or 0, win_prob_b or 0) - 0.5) * 2
        is_upset            = (not is_correct) and (confidence >= 0.65) if is_correct is not None else None

        methods = {
            "KO/TKO":     r["pred_method_ko_tko"] or 0,
            "Submission": r["pred_method_sub"]     or 0,
            "Decision":   r["pred_method_dec"]     or 0,
        }
        predicted_method = max(methods, key=methods.get)

        weight_class = r["fr_weight_class"] or r["uf_weight_class"]

        archive_row = {
            "id":                    _new_id(existing_ids),
            "fight_id":              fight_id,
            "event_id":              r["event_id"],
            "event_name":            r["event_name"],
            "event_date":            r["event_date"],
            "fighter_a_id":          fighter_a_id,
            "fighter_b_id":          fighter_b_id,
            "fighter_a_name":        r["fighter_a_name"],
            "fighter_b_name":        r["fighter_b_name"],
            "weight_class":          weight_class,
            "model_version":         r["model_version"],
            "win_prob_a":            win_prob_a,
            "win_prob_b":            win_prob_b,
            "pred_method_ko_tko":    r["pred_method_ko_tko"],
            "pred_method_sub":       r["pred_method_sub"],
            "pred_method_dec":       r["pred_method_dec"],
            "predicted_winner_id":   predicted_winner_id,
            "predicted_method":      predicted_method,
            "actual_winner_id":      actual_winner_id,
            "actual_method":         r["actual_method"],
            "is_correct":            is_correct,
            "confidence":            confidence,
            "is_upset":              is_upset,
            "prediction_source":     "pre_fight_archive",
            # Carried forward from the upcoming_prediction: the version that
            # actually computed these features, not the archive-time version.
            "pipeline_version":      r["pipeline_version"],
            "pre_fight_predicted_at": r["pre_fight_predicted_at"],
            "features_json":         json.dumps(r["features_json"]) if r["features_json"] is not None else None,
            # The reasons travel with the prediction they explain.
            "explanation_json":      json.dumps(r["explanation_json"]) if r["explanation_json"] is not None else None,
            "explanation_status":    r["explanation_status"],
            "odds_a":                r.get("odds_a"),
            "odds_b":                r.get("odds_b"),
            "implied_prob_a":        r.get("implied_prob_a"),
            "implied_prob_b":        r.get("implied_prob_b"),
            # Height, reach and win streak as they stood when the prediction
            # froze (migration 022). A prediction written before that has none.
            **{c: r[c] for c in pre_fight_traits.COLUMNS},
            "traits_source":         "snapshot" if r["win_streak_a"] is not None else None,
            **integrity_flags(r),
        }
        if archive_row["prediction_after_start"] or archive_row["odds_after_start"]:
            flagged_count += 1
            logger.warning(
                "Fight %s was written after its section started (prediction=%s, odds=%s); "
                "archived but excluded from scoring.",
                fight_id, archive_row["prediction_after_start"], archive_row["odds_after_start"],
            )

        if dry_run:
            logger.info(
                "[DRY RUN] Would archive fight %s (upcoming_fight=%s, correct=%s)",
                fight_id, upcoming_id, is_correct,
            )
            archived_count += 1
            continue

        # ------------------------------------------------------------------
        # 4. Insert into past_predictions + soft-delete upcoming_fight
        # ------------------------------------------------------------------
        with engine.begin() as conn:
            conn.execute(text("""
                INSERT INTO past_predictions (
                    id, fight_id, event_id, event_name, event_date,
                    fighter_a_id, fighter_b_id, fighter_a_name, fighter_b_name,
                    weight_class, model_version,
                    win_prob_a, win_prob_b,
                    pred_method_ko_tko, pred_method_sub, pred_method_dec,
                    predicted_winner_id, predicted_method,
                    actual_winner_id, actual_method,
                    is_correct, confidence, is_upset,
                    prediction_source, pipeline_version, pre_fight_predicted_at, features_json,
                    explanation_json, explanation_status,
                    odds_a, odds_b, implied_prob_a, implied_prob_b,
                    odds_scraped_at, section_start_at, prediction_after_start, odds_after_start,
                    height_a_inches, height_b_inches, reach_a_inches, reach_b_inches,
                    win_streak_a, win_streak_b, traits_source
                ) VALUES (
                    :id, :fight_id, :event_id, :event_name, :event_date,
                    :fighter_a_id, :fighter_b_id, :fighter_a_name, :fighter_b_name,
                    :weight_class, :model_version,
                    :win_prob_a, :win_prob_b,
                    :pred_method_ko_tko, :pred_method_sub, :pred_method_dec,
                    :predicted_winner_id, :predicted_method,
                    :actual_winner_id, :actual_method,
                    :is_correct, :confidence, :is_upset,
                    :prediction_source, :pipeline_version, :pre_fight_predicted_at, :features_json,
                    :explanation_json, :explanation_status,
                    :odds_a, :odds_b, :implied_prob_a, :implied_prob_b,
                    :odds_scraped_at, :section_start_at, :prediction_after_start, :odds_after_start,
                    :height_a_inches, :height_b_inches, :reach_a_inches, :reach_b_inches,
                    :win_streak_a, :win_streak_b, :traits_source
                )
                ON CONFLICT (fight_id, prediction_source) DO NOTHING
            """), archive_row)

            conn.execute(text("""
                UPDATE upcoming_fights SET archived = TRUE WHERE id = :id
            """), {"id": upcoming_id})

        logger.info(
            "Archived fight %s (upcoming_fight=%s, correct=%s)",
            fight_id, upcoming_id, is_correct,
        )
        archived_count += 1

    # ------------------------------------------------------------------
    # 5. Archive upcoming fights with NO prediction (debut fighters etc.)
    #    so they still appear in the scorecard event pages as "no prediction".
    # ------------------------------------------------------------------
    logger.info("Querying completed upcoming fights WITHOUT predictions...")

    with engine.connect() as conn:
        no_pred_rows = conn.execute(text("""
            SELECT
                uf.id                AS upcoming_fight_id,
                uf.fighter_a_id,
                uf.fighter_b_id,
                uf.fighter_a_name,
                uf.fighter_b_name,
                uf.weight_class      AS uf_weight_class,
                uf.odds_a,
                uf.odds_b,
                uf.implied_prob_a,
                uf.implied_prob_b,
                uf.odds_scraped_at,
                uf.section_start_at,
                prediction_freeze_at(uf.section_start_at, ue.date_proper) AS freeze_at,
                fd.id                AS fight_id,
                fd.event_id,
                e."EVENT"            AS event_name,
                e.date_proper        AS event_date,
                fr."METHOD"          AS actual_method,
                -- A draw or no contest has no winner. fight_results.fighter_id
                -- is then just the first fighter in the bout.
                CASE WHEN fr."OUTCOME" IN ('D/D', 'NC/NC') THEN NULL
                     ELSE fr.fighter_id END AS actual_winner_id,
                fr."OUTCOME"         AS actual_outcome,
                fr.weight_class      AS fr_weight_class
            FROM upcoming_fights uf
            JOIN upcoming_events ue ON ue.id = uf.event_id
            -- Fights with no prediction row
            LEFT JOIN upcoming_predictions up ON up.fight_id = uf.id
            JOIN fight_details fd ON (
                (fd.fighter_a_id = uf.fighter_a_id AND fd.fighter_b_id = uf.fighter_b_id)
                OR
                (fd.fighter_a_id = uf.fighter_b_id AND fd.fighter_b_id = uf.fighter_a_id)
            )
            JOIN event_details e ON e.id = fd.event_id
                AND ABS(e.date_proper - ue.date_proper) <= 14
            LEFT JOIN fight_results fr ON fr.fight_id = fd.id
            WHERE ue.date_proper < CURRENT_DATE
              AND uf.fighter_a_id IS NOT NULL
              AND uf.fighter_b_id IS NOT NULL
              AND (uf.archived IS NULL OR uf.archived = FALSE)
              AND up.fight_id IS NULL
        """)).mappings().all()

    no_pred_count = 0
    for r in no_pred_rows:
        fight_id    = r["fight_id"]
        upcoming_id = r["upcoming_fight_id"]
        weight_class = r["fr_weight_class"] or r["uf_weight_class"]

        with engine.connect() as conn:
            exists = conn.execute(text("""
                SELECT 1 FROM past_predictions
                WHERE fight_id = :fight_id
                LIMIT 1
            """), {"fight_id": fight_id}).first()

        if exists:
            skipped_count += 1
            continue

        no_pred_row = {
            "id":            _new_id(existing_ids),
            "fight_id":      fight_id,
            "event_id":      r["event_id"],
            "event_name":    r["event_name"],
            "event_date":    r["event_date"],
            "fighter_a_id":  r["fighter_a_id"],
            "fighter_b_id":  r["fighter_b_id"],
            "fighter_a_name": r["fighter_a_name"],
            "fighter_b_name": r["fighter_b_name"],
            "weight_class":  weight_class,
            "actual_winner_id": r["actual_winner_id"],
            "actual_method": r["actual_method"],
            "odds_a":        r.get("odds_a"),
            "odds_b":        r.get("odds_b"),
            "implied_prob_a": r.get("implied_prob_a"),
            "implied_prob_b": r.get("implied_prob_b"),
            "prediction_source": "pre_fight_archive",
            **integrity_flags(r),
        }

        if dry_run:
            logger.info("[DRY RUN] Would archive no-pred fight %s", fight_id)
            no_pred_count += 1
            continue

        with engine.begin() as conn:
            conn.execute(text("""
                INSERT INTO past_predictions (
                    id, fight_id, event_id, event_name, event_date,
                    fighter_a_id, fighter_b_id, fighter_a_name, fighter_b_name,
                    weight_class, actual_winner_id, actual_method,
                    odds_a, odds_b, implied_prob_a, implied_prob_b,
                    odds_scraped_at, section_start_at, prediction_after_start, odds_after_start,
                    prediction_source
                ) VALUES (
                    :id, :fight_id, :event_id, :event_name, :event_date,
                    :fighter_a_id, :fighter_b_id, :fighter_a_name, :fighter_b_name,
                    :weight_class, :actual_winner_id, :actual_method,
                    :odds_a, :odds_b, :implied_prob_a, :implied_prob_b,
                    :odds_scraped_at, :section_start_at, :prediction_after_start, :odds_after_start,
                    :prediction_source
                )
                ON CONFLICT (fight_id, prediction_source) DO NOTHING
            """), no_pred_row)

            conn.execute(text("""
                UPDATE upcoming_fights SET archived = TRUE WHERE id = :id
            """), {"id": upcoming_id})

        no_pred_count += 1

    suffix = " [DRY RUN]" if dry_run else ""
    logger.info(
        "Archive complete%s: %d archived, %d no-prediction, %d skipped.",
        suffix, archived_count, no_pred_count, skipped_count,
    )
    print(
        f"\n=== Prediction Archive Complete{suffix} ===\n"
        f"  Archived (predicted)    : {archived_count}\n"
        f"  Archived (no prediction): {no_pred_count}\n"
        f"  Skipped                 : {skipped_count} (already archived)\n"
        f"  Written after the start : {flagged_count} (archived, excluded from scoring)\n"
    )


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Archive pre-fight predictions from upcoming_predictions into past_predictions"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview what would be archived without writing to DB",
    )
    args = parser.parse_args()
    run(dry_run=args.dry_run)
