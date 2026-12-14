-- 024_draw_nc_scoring.sql
-- A draw or no contest has no winner, and a pick on one is wrong.
--
-- archive_completed_predictions.py stored fight_results.fighter_id as the actual
-- winner. In a draw (D/D) or no contest (NC/NC) that is just the first fighter in
-- the bout, so a pick on the first-listed fighter scored as correct: two live
-- draws did (Padilla vs. Mederos, Simon vs. Yanez). Kabe's rule (2026-12-14): the
-- model always picks a winner, so a draw or no contest is a wrong pick, for the
-- model and for the Vegas favorite alike.
--
-- Idempotent. Rows with no pick (predicted_winner_id NULL) keep is_correct NULL.
-- is_upset is re-derived as the archive does: a wrong pick at conviction >= 0.65
-- (pre_fight_archive) or >= 0.30 (backfill).

UPDATE past_predictions pp
SET actual_winner_id = NULL,
    is_correct = CASE WHEN pp.predicted_winner_id IS NULL THEN NULL ELSE FALSE END,
    is_upset   = CASE WHEN pp.predicted_winner_id IS NULL OR pp.confidence IS NULL THEN NULL
                      WHEN pp.prediction_source = 'pre_fight_archive' THEN pp.confidence >= 0.65
                      ELSE pp.confidence >= 0.30 END
FROM fight_results fr
WHERE fr.fight_id = pp.fight_id
  AND fr."OUTCOME" IN ('D/D', 'NC/NC')
  AND (pp.actual_winner_id IS NOT NULL
       OR (pp.predicted_winner_id IS NOT NULL AND pp.is_correct IS DISTINCT FROM FALSE));
