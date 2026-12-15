-- 026_mononym_prediction_names.sql
-- Replaces five stored fighter names on past_predictions that hold a whole
-- bout string, and logs every change (issue #14).
--
-- Found on 2026-11-24, while diagnosing the UFC 293 winner-name bug. Five
-- 'backfill' rows from win_loss_v1 store a name such as
-- "Rongzhu vs. Kody Steele". Each sits next to a single-name fighter (FIRST is
-- NULL in fighter_details): the backfill that wrote them split the bout string
-- and did not handle a one-word name. In two rows (765482eb, 6cd54265) the
-- mangled name is on the single-name fighter's side but starts with the
-- opponent's name, so a reader sees the wrong person.
--
-- compute_past_predictions.py no longer splits the bout: it names each fighter
-- from fighter_details by id. validate_etl.py warns on any stored name that
-- holds " vs. ", in past_predictions or upcoming_fights.
--
-- What this changes: fighter_a_name or fighter_b_name on those five rows, to
-- the fighter_details name for the row's own fighter id. The ids were already
-- right, so no prediction, pick, winner or score moves; the assertions below
-- prove it.
--
-- prediction_record_corrections (migration 014) logged id columns only. Its
-- value columns are widened to TEXT and its column list gains the two name
-- columns, so a name correction is logged in the same table with its old and
-- new value.
--
-- Safe to run twice: a second run finds the corrections already logged and
-- changes nothing.

BEGIN;

ALTER TABLE prediction_record_corrections
    ALTER COLUMN old_value TYPE TEXT,
    ALTER COLUMN new_value TYPE TEXT;

ALTER TABLE prediction_record_corrections
    DROP CONSTRAINT IF EXISTS prediction_record_corrections_column_name_check;
ALTER TABLE prediction_record_corrections
    ADD CONSTRAINT prediction_record_corrections_column_name_check
    CHECK (column_name IN ('actual_winner_id', 'predicted_winner_id',
                           'fighter_a_name', 'fighter_b_name'));

DO $$
DECLARE
    n_fixed INT;
    n_left  INT;
BEGIN
    IF EXISTS (SELECT 1 FROM prediction_record_corrections
               WHERE migration = '026_mononym_prediction_names') THEN
        RAISE NOTICE '026 already applied; nothing to do';
        RETURN;
    END IF;

    -- Snapshot of every column that must not move.
    CREATE TEMP TABLE pp_026_before ON COMMIT DROP AS
    SELECT id, fighter_a_id, fighter_b_id, win_prob_a, win_prob_b,
           predicted_winner_id, actual_winner_id, confidence, is_correct, is_upset
    FROM past_predictions;

    -- One correction per mangled name, to the name of the row's own fighter id.
    INSERT INTO prediction_record_corrections
        (past_prediction_id, fight_id, prediction_source, column_name,
         old_value, new_value, old_name, new_name, reason, migration)
    SELECT pp.id, pp.fight_id, pp.prediction_source, side.col,
           side.old_name, side.new_name, side.old_name, side.new_name,
           'stored name held the whole bout string; replaced with the fighter_details name for the row''s fighter id',
           '026_mononym_prediction_names'
    FROM past_predictions pp
    CROSS JOIN LATERAL (
        SELECT 'fighter_a_name' AS col, pp.fighter_a_name AS old_name,
               trim(coalesce(f."FIRST", '') || ' ' || coalesce(f."LAST", '')) AS new_name
        FROM fighter_details f WHERE f.id = pp.fighter_a_id
        UNION ALL
        SELECT 'fighter_b_name', pp.fighter_b_name,
               trim(coalesce(f."FIRST", '') || ' ' || coalesce(f."LAST", ''))
        FROM fighter_details f WHERE f.id = pp.fighter_b_id
    ) side
    WHERE side.old_name LIKE '% vs. %'
      AND side.new_name <> '';
    GET DIAGNOSTICS n_fixed = ROW_COUNT;

    -- Counted on 2026-12-14 (4a116a55, 765482eb, 6cd54265, 1f70a451, UUKSQ6).
    -- A different count means the data moved since the audit.
    IF n_fixed <> 5 THEN
        RAISE EXCEPTION '026: expected 5 name corrections, found %', n_fixed;
    END IF;

    UPDATE past_predictions pp
    SET fighter_a_name = c.new_value
    FROM prediction_record_corrections c
    WHERE c.migration = '026_mononym_prediction_names'
      AND c.column_name = 'fighter_a_name'
      AND c.past_prediction_id = pp.id
      AND pp.fighter_a_name IS NOT DISTINCT FROM c.old_value;

    UPDATE past_predictions pp
    SET fighter_b_name = c.new_value
    FROM prediction_record_corrections c
    WHERE c.migration = '026_mononym_prediction_names'
      AND c.column_name = 'fighter_b_name'
      AND c.past_prediction_id = pp.id
      AND pp.fighter_b_name IS NOT DISTINCT FROM c.old_value;

    -- No bout string may remain in a stored name.
    SELECT COUNT(*) INTO n_left
    FROM past_predictions
    WHERE fighter_a_name LIKE '% vs. %' OR fighter_b_name LIKE '% vs. %';
    IF n_left <> 0 THEN
        RAISE EXCEPTION '026: % row(s) still store a bout string as a name', n_left;
    END IF;

    -- Each corrected row now names its own fighters.
    SELECT COUNT(*) INTO n_left
    FROM past_predictions pp
    JOIN fighter_details fa ON fa.id = pp.fighter_a_id
    JOIN fighter_details fb ON fb.id = pp.fighter_b_id
    WHERE pp.id IN (SELECT past_prediction_id FROM prediction_record_corrections
                    WHERE migration = '026_mononym_prediction_names')
      AND (pp.fighter_a_name <> trim(coalesce(fa."FIRST", '') || ' ' || coalesce(fa."LAST", ''))
        OR pp.fighter_b_name <> trim(coalesce(fb."FIRST", '') || ' ' || coalesce(fb."LAST", '')));
    IF n_left <> 0 THEN
        RAISE EXCEPTION '026: % corrected row(s) do not match fighter_details', n_left;
    END IF;

    -- No id, prediction or score moved.
    SELECT COUNT(*) INTO n_left
    FROM past_predictions pp
    JOIN pp_026_before b ON b.id = pp.id
    WHERE pp.fighter_a_id        IS DISTINCT FROM b.fighter_a_id
       OR pp.fighter_b_id        IS DISTINCT FROM b.fighter_b_id
       OR pp.win_prob_a          IS DISTINCT FROM b.win_prob_a
       OR pp.win_prob_b          IS DISTINCT FROM b.win_prob_b
       OR pp.predicted_winner_id IS DISTINCT FROM b.predicted_winner_id
       OR pp.actual_winner_id    IS DISTINCT FROM b.actual_winner_id
       OR pp.confidence          IS DISTINCT FROM b.confidence
       OR pp.is_correct          IS DISTINCT FROM b.is_correct
       OR pp.is_upset            IS DISTINCT FROM b.is_upset;
    IF n_left <> 0 THEN
        RAISE EXCEPTION '026: % row(s) changed an id, prediction or score column', n_left;
    END IF;

    RAISE NOTICE '026: corrected % stored fighter names', n_fixed;
END $$;

COMMIT;
