-- 027_sakuraba_silveira_rematch.sql
-- Files the two Sakuraba vs. Silveira bouts' results and round stats under
-- their own fight ids (issue #50).
--
-- Kazushi Sakuraba fought Marcus Silveira twice at UFC - Ultimate Japan on
-- 1997-12-21. The first bout was stopped early, then overturned to a no
-- contest, and they fought again later that night. fight_details has both:
--
--   2750ac58  .../fight-details/2750ac5854e8b28b
--   ec1bda9a  .../fight-details/ec1bda9a4c2aab42
--
-- Before this migration both fight_results rows pointed at ec1bda9a, and all
-- four fight_stats rows sat under 2750ac58.
--
-- Ground truth: scrape_ufc_stats/ufc_fight_results.csv and
-- ufc_fight_stats.csv, the Greko scrape of UFCStats this database was loaded
-- from.
--   * Results carry each bout's URL: the NC/NC Overturned result (1:51) is
--     .../2750ac5854e8b28b, the W/L Submission result (3:44) is
--     .../ec1bda9a4c2aab42.
--   * Stats carry no URL but are written in the same bout order as the
--     results (results lines 8330 and 8333, stats lines 39580-39581 and
--     39586-39587, with the Belfort and Shamrock bouts between the two in
--     both files). So the first stats pair belongs to the submission bout and
--     the second pair to the overturned bout. It also fits the bouts: the
--     submission pair has Sakuraba's 2 submission attempts, and the overturned
--     pair has the 4 of 10 strikes from Silveira that led to the early
--     stoppage.
--
-- Old values, for rollback:
--   fight_results 2750ac58  fight_id ec1bda9a
--   fight_stats   e111a0da  fight_id 2750ac58
--   fight_stats   c3d58508  fight_id 2750ac58
--
-- Safe to run twice: every UPDATE is guarded by its old value.

BEGIN;

-- The overturned result belongs to its own bout.
UPDATE fight_results
SET    fight_id = '2750ac58'
WHERE  id = '2750ac58'
  AND  fight_id = 'ec1bda9a'
  AND  "OUTCOME" = 'NC/NC'
  AND  "TIME" = '1:51';

-- The submission bout's round 1 stats: Sakuraba 1 of 2 sig. strikes with 2
-- submission attempts, Silveira 1 of 2 (11 of 13 total).
UPDATE fight_stats
SET    fight_id = 'ec1bda9a'
WHERE  id IN ('e111a0da', 'c3d58508')
  AND  fight_id = '2750ac58';

DO $$
DECLARE
    bad INT;
BEGIN
    -- Each bout has exactly one result, its own.
    SELECT COUNT(*) INTO bad FROM (
        SELECT fd.id
        FROM fight_details fd
        LEFT JOIN fight_results fr ON fr.fight_id = fd.id
        WHERE fd.id IN ('2750ac58', 'ec1bda9a')
        GROUP BY fd.id
        HAVING COUNT(fr.id) <> 1 OR MIN(fr.id) <> fd.id
    ) x;
    IF bad <> 0 THEN
        RAISE EXCEPTION '027: % bout(s) do not have exactly their own result', bad;
    END IF;

    -- Each bout has one round 1 row per fighter, and no other rows.
    SELECT COUNT(*) INTO bad FROM (
        SELECT fd.id
        FROM fight_details fd
        LEFT JOIN fight_stats fs ON fs.fight_id = fd.id
        WHERE fd.id IN ('2750ac58', 'ec1bda9a')
        GROUP BY fd.id
        HAVING COUNT(fs.id) <> 2
            OR COUNT(DISTINCT fs.fighter_id) <> 2
            OR bool_or(fs."ROUND" <> 'Round 1')
    ) x;
    IF bad <> 0 THEN
        RAISE EXCEPTION '027: % bout(s) do not have one round 1 row per fighter', bad;
    END IF;

    -- The pairs landed where the Greko scrape puts them.
    IF NOT EXISTS (SELECT 1 FROM fight_stats
                   WHERE id = 'e111a0da' AND fight_id = 'ec1bda9a'
                     AND "SUB.ATT" = '2.0')
       OR NOT EXISTS (SELECT 1 FROM fight_stats
                      WHERE id = '79af062b' AND fight_id = '2750ac58'
                        AND "SIG.STR." = '4 of 10') THEN
        RAISE EXCEPTION '027: stats rows are not on the expected bouts';
    END IF;
END $$;

COMMIT;
