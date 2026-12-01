-- 017_drop_duplicate_indexes.sql
-- Drops two plain indexes that duplicate a unique constraint's index.
--
-- Why: each pair indexes the same columns in the same order, so a read can use
-- either one and gains nothing from the second, while every insert and update
-- maintains both. The unique constraints stay: they enforce one prediction per
-- fight and source, and ON CONFLICT relies on them.
--
--   past_predictions:     idx_pp_fight_id_source (004) duplicates
--                         uq_past_predictions_fight_source (002)
--   upcoming_predictions: idx_upcoming_predictions_fight_id (001) duplicates
--                         upcoming_predictions_fight_id_key (UNIQUE on fight_id)
--
-- Checked 2026-12-01: the three ON CONFLICT clauses in the scrapers
-- (archive_completed_predictions.py x2, compute_past_predictions.py) name the
-- columns (fight_id, prediction_source), which Postgres matches against unique
-- indexes only, and no ON CONFLICT ON CONSTRAINT names either index.
--
-- Run once in the Supabase SQL editor, after the Dec 5 recording. Both tables
-- are small (under 4,000 rows), so the brief lock is not noticeable.

DROP INDEX IF EXISTS idx_pp_fight_id_source;
DROP INDEX IF EXISTS idx_upcoming_predictions_fight_id;
