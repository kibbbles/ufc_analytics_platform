-- 022_pre_fight_traits.sql
-- Stores each fighter's height, reach and win streak as they stood before the
-- fight, with the prediction, so a betting strategy's record never depends on
-- values learned afterwards.
--
-- Found on 2026-12-07. Betting Insights bets the taller fighter, the longer
-- reach and the hotter streak on every archived pick:
--   - Height and reach came from today's fighter_tott row, which the weekly
--     scrape refreshes after every fight. Where the archived model inputs kept
--     a height or reach gap (120 and 190 of the 310 picks), today's values
--     agree with every one, but 8 gaps the model saw as unknown now have a
--     value, so those picks were bet on information from after the fight.
--   - The win streak came from the archived model inputs. Inference computed
--     it wrong before commit e2e9787 (2026-07-13): 99 of those 131 picks had a
--     wrong streak gap, and 79 of them named the wrong fighter as hotter.
--
-- After this migration:
--   - compute_predictions.py writes the six values with each prediction. The
--     freeze trigger from 011 already refuses any write once the section
--     starts, so they are the values from before the fight.
--   - archive_completed_predictions.py copies them into past_predictions with
--     traits_source = 'snapshot'.
--   - backfill_pre_fight_traits.py fills win_streak_a/b for archived rows
--     that predate this migration, from results dated before each event, with
--     traits_source = 'streak_recomputed'. It fills their height and reach only
--     where the Greko fighter_tott CSV written on 2025-12-07, before every
--     archived prediction, shows today's value; the rest stay NULL (unknown).
--   - scored_predictions gets the seven columns appended (CREATE OR REPLACE
--     VIEW may only append), so its filter and existing columns are unchanged.
--
-- Run once in the Supabase SQL editor, then:
--     python backend/scripts/backfill_pre_fight_traits.py --write --         --tott-csv scrape_ufc_stats/ufc_fighter_tott.csv
--
-- Safe to run twice.

BEGIN;

ALTER TABLE upcoming_predictions
    ADD COLUMN IF NOT EXISTS height_a_inches DOUBLE PRECISION,
    ADD COLUMN IF NOT EXISTS height_b_inches DOUBLE PRECISION,
    ADD COLUMN IF NOT EXISTS reach_a_inches  DOUBLE PRECISION,
    ADD COLUMN IF NOT EXISTS reach_b_inches  DOUBLE PRECISION,
    ADD COLUMN IF NOT EXISTS win_streak_a    INTEGER,
    ADD COLUMN IF NOT EXISTS win_streak_b    INTEGER;

ALTER TABLE past_predictions
    ADD COLUMN IF NOT EXISTS height_a_inches DOUBLE PRECISION,
    ADD COLUMN IF NOT EXISTS height_b_inches DOUBLE PRECISION,
    ADD COLUMN IF NOT EXISTS reach_a_inches  DOUBLE PRECISION,
    ADD COLUMN IF NOT EXISTS reach_b_inches  DOUBLE PRECISION,
    ADD COLUMN IF NOT EXISTS win_streak_a    INTEGER,
    ADD COLUMN IF NOT EXISTS win_streak_b    INTEGER,
    ADD COLUMN IF NOT EXISTS traits_source   TEXT;

ALTER TABLE past_predictions DROP CONSTRAINT IF EXISTS past_predictions_traits_source_check;
ALTER TABLE past_predictions ADD CONSTRAINT past_predictions_traits_source_check
    CHECK (traits_source IS NULL OR traits_source IN ('snapshot', 'streak_recomputed'));

COMMENT ON COLUMN upcoming_predictions.win_streak_a IS
    'Fighter A''s win streak from results before the event (analytics/pre_fight_traits.py), written with the prediction.';
COMMENT ON COLUMN past_predictions.traits_source IS
    'snapshot: the six trait columns were written with the prediction, before the fight. streak_recomputed: streaks recomputed later from results before the event; height and reach only where a profile copy dated 2025-12-07 shows the same value, else NULL. NULL: none.';

-- Same definition as 015, with the seven columns appended.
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
    CASE WHEN odds_after_start IS FALSE THEN odds_a          END AS odds_a,
    CASE WHEN odds_after_start IS FALSE THEN odds_b          END AS odds_b,
    CASE WHEN odds_after_start IS FALSE THEN implied_prob_a  END AS implied_prob_a,
    CASE WHEN odds_after_start IS FALSE THEN implied_prob_b  END AS implied_prob_b,
    CASE WHEN odds_after_start IS FALSE THEN odds_scraped_at END AS odds_scraped_at,
    pipeline_version,
    section_start_at,
    prediction_after_start,
    odds_after_start,
    explanation_json,
    explanation_status,
    height_a_inches,
    height_b_inches,
    reach_a_inches,
    reach_b_inches,
    win_streak_a,
    win_streak_b,
    traits_source
FROM past_predictions
WHERE NOT prediction_after_start;

COMMIT;
