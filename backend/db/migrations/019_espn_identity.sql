-- 019_espn_identity.sql
-- ESPN ids for upcoming events, upcoming fights and fighters.
--
-- Applied to the live database on 2026-12-03, before this file was committed.
--
-- Why: an ESPN fallback for the upcoming-card scrape, for runs where the
-- UFCStats scrape fails. UFCStats stays the primary source. ESPN publishes the
-- same cards through its public site API.
--
-- Columns:
--   - upcoming_events.espn_event_id and upcoming_fights.espn_competition_id
--     are the fallback's upsert keys, as ufcstats_url and the fighter URLs are
--     for the UFCStats scraper. A card the fallback writes has no UFCStats
--     URL, so ufcstats_url is no longer required.
--   - fighter_details.espn_id is reserved for a later, separate decision on
--     linking our fighters to ESPN athletes. Nothing writes it yet: the
--     fallback matches fighters at run time on exact name plus date of birth
--     and stores no link. It is added now so that decision does not need
--     another change to the live schema.
--
-- Additive: nothing is dropped or rewritten, and every new column is nullable.

ALTER TABLE fighter_details
    ADD COLUMN IF NOT EXISTS espn_id TEXT;
CREATE UNIQUE INDEX IF NOT EXISTS fighter_details_espn_id_key
    ON fighter_details (espn_id);
COMMENT ON COLUMN fighter_details.espn_id IS
    'ESPN athlete id. Reserved; not written yet.';

ALTER TABLE upcoming_events
    ADD COLUMN IF NOT EXISTS espn_event_id TEXT;
CREATE UNIQUE INDEX IF NOT EXISTS upcoming_events_espn_event_id_key
    ON upcoming_events (espn_event_id);
ALTER TABLE upcoming_events
    ALTER COLUMN ufcstats_url DROP NOT NULL;

ALTER TABLE upcoming_fights
    ADD COLUMN IF NOT EXISTS espn_competition_id TEXT;
CREATE UNIQUE INDEX IF NOT EXISTS upcoming_fights_espn_competition_id_key
    ON upcoming_fights (espn_competition_id);
