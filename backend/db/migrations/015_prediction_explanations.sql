-- 015_prediction_explanations.sql
-- Stores the model's per-input reasons with each prediction, so a fight page
-- can explain a prediction after the model that made it has been retrained.
--
-- Why: the win model is retrained every Sunday. Measured on 2026-11-29, the
-- deployed model reproduced 0 of 328 live archived predictions (median gap
-- 4.7 points), so reasons computed at request time explain a different model
-- from the one that made the pick. Reasons are now computed when the
-- prediction is written and travel with it into past_predictions.
--
-- explanation_json: {"model": <artefact fingerprint>, "items": [...], "total": <log-odds>}
--   items as produced by ml/explain.explain(). Only an exact, additive split
--   is stored; nothing approximate.
-- explanation_status: why explanation_json is or is not there.
--   exact            the reasons of the model that made this prediction
--   nonlinear_model  made by a random forest or XGBoost model, whose output
--                    cannot be split into exact per-input parts
--   model_ambiguous  older row with no recorded model, where more than one
--                    archived model reproduces the stored probability
--   model_not_found  older row with no recorded model, and no archived model
--                    reproduces the stored probability
--   NULL             not computed yet
--
-- Only adds nullable columns. Code deployed before this migration never reads
-- or writes them. scored_predictions gets the two columns appended at the end,
-- so its existing 36 columns, its filter and the views built on it are
-- unchanged (CREATE OR REPLACE VIEW may only append).
--
-- Run once in the Supabase SQL editor, then:
--     python backend/scripts/backfill_explanations.py --write
--
-- Safe to run twice.

BEGIN;

ALTER TABLE upcoming_predictions
    ADD COLUMN IF NOT EXISTS explanation_json   JSONB,
    ADD COLUMN IF NOT EXISTS explanation_status TEXT;

ALTER TABLE past_predictions
    ADD COLUMN IF NOT EXISTS explanation_json   JSONB,
    ADD COLUMN IF NOT EXISTS explanation_status TEXT;

ALTER TABLE upcoming_predictions DROP CONSTRAINT IF EXISTS upcoming_predictions_explanation_status_check;
ALTER TABLE upcoming_predictions ADD CONSTRAINT upcoming_predictions_explanation_status_check
    CHECK ((explanation_status IS NULL AND explanation_json IS NULL)
           OR (explanation_status IN ('exact', 'nonlinear_model', 'model_ambiguous', 'model_not_found')
               AND (explanation_json IS NOT NULL) = (explanation_status = 'exact')));

ALTER TABLE past_predictions DROP CONSTRAINT IF EXISTS past_predictions_explanation_status_check;
ALTER TABLE past_predictions ADD CONSTRAINT past_predictions_explanation_status_check
    CHECK ((explanation_status IS NULL AND explanation_json IS NULL)
           OR (explanation_status IN ('exact', 'nonlinear_model', 'model_ambiguous', 'model_not_found')
               AND (explanation_json IS NOT NULL) = (explanation_status = 'exact')));

COMMENT ON COLUMN upcoming_predictions.explanation_json IS
    'Per-input log-odds contributions of the model that made this prediction (ml/explain.py), with that model''s fingerprint. Set only when explanation_status = exact.';
COMMENT ON COLUMN upcoming_predictions.explanation_status IS
    'exact | nonlinear_model | model_ambiguous | model_not_found. NULL: not computed yet.';
COMMENT ON COLUMN past_predictions.explanation_json IS
    'Per-input log-odds contributions of the model that made this prediction (ml/explain.py), with that model''s fingerprint. Set only when explanation_status = exact.';
COMMENT ON COLUMN past_predictions.explanation_status IS
    'exact | nonlinear_model | model_ambiguous | model_not_found. NULL: not computed yet.';

-- Same definition as 011, with the two columns appended.
CREATE OR REPLACE VIEW scored_predictions AS
SELECT
    id,
    fight_id,
    event_id,
    event_name,
    event_date,
    fighter_a_id,
    fighter_b_id,
    fighter_a_name,
    fighter_b_name,
    weight_class,
    model_version,
    win_prob_a,
    win_prob_b,
    pred_method_ko_tko,
    pred_method_sub,
    pred_method_dec,
    predicted_winner_id,
    predicted_method,
    actual_winner_id,
    actual_method,
    is_correct,
    confidence,
    is_upset,
    computed_at,
    prediction_source,
    pre_fight_predicted_at,
    features_json,
    CASE WHEN odds_after_start IS FALSE THEN odds_a END AS odds_a,
    CASE WHEN odds_after_start IS FALSE THEN odds_b END AS odds_b,
    CASE WHEN odds_after_start IS FALSE THEN implied_prob_a END AS implied_prob_a,
    CASE WHEN odds_after_start IS FALSE THEN implied_prob_b END AS implied_prob_b,
    CASE WHEN odds_after_start IS FALSE THEN odds_scraped_at END AS odds_scraped_at,
    pipeline_version,
    section_start_at,
    prediction_after_start,
    odds_after_start,
    explanation_json,
    explanation_status
FROM past_predictions
WHERE NOT prediction_after_start;

COMMIT;
