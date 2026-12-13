-- 023_bmf.sql
-- Marks BMF bouts. The BMF belt is not a divisional championship, so a BMF
-- bout is not a title fight, but the site still shows it with a "BMF" badge.
--
-- Found on 2026-12-12. UFC 335's Oliveira vs. Lopes is labeled "UFC BMF Title"
-- on UFCStats. The upcoming scraper already refused to call it a title fight,
-- but the ETL set fight_results.is_title_fight from "WEIGHTCLASS" LIKE
-- '%Title%', so the scorecard showed it as a title fight once it was scraped.
--
-- After this migration:
--   - upcoming_scraper.py sets upcoming_fights.is_bmf when the fight's row or
--     page says BMF.
--   - derived_columns.py (ETL phase 4) sets fight_results.is_bmf from
--     "WEIGHTCLASS", and no longer counts a BMF bout as a title fight.
--   - The API returns is_bmf wherever it returns is_title_fight.
--
-- Only bouts UFCStats labels BMF are marked. It labels none before UFC 335:
-- Masvidal vs. Diaz (UFC 244) is stored as "Welterweight Bout".

ALTER TABLE upcoming_fights ADD COLUMN IF NOT EXISTS is_bmf BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE fight_results   ADD COLUMN IF NOT EXISTS is_bmf BOOLEAN NOT NULL DEFAULT FALSE;

UPDATE fight_results
SET is_bmf = TRUE,
    is_title_fight = FALSE,
    is_interim_title = FALSE
WHERE "WEIGHTCLASS" ILIKE '%BMF%';
