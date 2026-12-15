-- 028_namesake_tott_profiles.sql
-- Restores two fighter_tott rows that a profile scrape overwrote with a
-- namesake's profile (issue #51).
--
-- Two fighters are named Jean Silva: 9211aae0 (b. 1977) and 52ef95b5
-- (b. 1996). Row 9211aae0 held the 1996 Silva's URL and text fields. Two are
-- named Mike Davis: row c8661e20 held the URL of the active Mike Davis
-- (fb3e6172); its other fields were already empty. The likely cause is a
-- profile scrape that matched by name, before get_or_create_fighter matched
-- on URL first.
--
-- Ground truth: scrape_ufc_stats/ufc_fighter_tott.csv, the Greko scrape of
-- UFCStats this database was loaded from, and each row's own URL in
-- fighter_details:
--
--   .../fighter-details/9211aae062b799d6
--       Jean Silva: 5' 6", 160 lbs., reach --, Orthodox, Oct 08, 1977
--   .../fighter-details/c8661e204c66f325
--       Mike Davis: every field --
--
-- The typed columns already held the 1977 Silva's height (66), weight (160)
-- and date of birth (1977-10-08, verified in migration 007), except
-- reach_inches: it held 69, the 1996 Silva's reach. His page lists no reach,
-- so it becomes NULL. "--" is stored as NULL, as ETL phase 2 does.
--
-- Nothing that predicts reads these rows: neither fighter has a fight, and
-- the features join fighter_tott on fighter_id.
--
-- Old values, for rollback:
--   9211aae0  URL .../52ef95b5860fb28c, HEIGHT 5' 7", WEIGHT 145 lbs.,
--             REACH 69", STANCE Orthodox, DOB Dec 27, 1996, reach_inches 69
--   c8661e20  URL .../fb3e61720be4690c
--
-- Safe to run twice: each UPDATE is guarded by its old URL.

BEGIN;

UPDATE fighter_tott
SET    "URL"        = 'http://ufcstats.com/fighter-details/9211aae062b799d6',
       "HEIGHT"     = '5'' 6"',
       "WEIGHT"     = '160 lbs.',
       "REACH"      = NULL,
       "STANCE"     = 'Orthodox',
       "DOB"        = 'Oct 08, 1977',
       reach_inches = NULL
WHERE  id = '9211aae0'
  AND  fighter_id = '9211aae0'
  AND  "URL" = 'http://ufcstats.com/fighter-details/52ef95b5860fb28c';

UPDATE fighter_tott
SET    "URL" = 'http://ufcstats.com/fighter-details/c8661e204c66f325'
WHERE  id = 'c8661e20'
  AND  fighter_id = 'c8661e20'
  AND  "URL" = 'http://ufcstats.com/fighter-details/fb3e61720be4690c';

DO $$
DECLARE
    bad INT;
BEGIN
    -- Every tale-of-the-tape row now carries its own fighter's URL.
    SELECT COUNT(*) INTO bad
    FROM fighter_tott t
    JOIN fighter_details f ON f.id = t.fighter_id
    WHERE t."URL" IS DISTINCT FROM f."URL"
      AND t.id IN ('9211aae0', 'c8661e20');
    IF bad <> 0 THEN
        RAISE EXCEPTION '028: % row(s) still carry another fighter''s URL', bad;
    END IF;

    -- The typed columns agree with the restored text.
    IF NOT EXISTS (SELECT 1 FROM fighter_tott
                   WHERE id = '9211aae0' AND height_inches = 66
                     AND weight_lbs = 160 AND reach_inches IS NULL
                     AND dob_date = DATE '1977-10-08') THEN
        RAISE EXCEPTION '028: 9211aae0 typed columns do not match its profile';
    END IF;
END $$;

COMMIT;
