-- 020_live_corrections_and_changes.sql
-- Applied to the live database on 2026-12-06, after 013.
--
-- Phase 1 of live results, on top of 013: corrections, ESPN's own verdict per
-- bout, and a full history of every change the poller makes.
--
-- Corrections: a result that changes on UFC.com after it was shown is updated
-- and marked (corrected_at, previous_result), never swapped silently.
--
-- ESPN columns: ESPN only cross-checks the winner, but its status and winner
-- are recorded for every bout it lists, so the Dec 12 2026 shadow run can be
-- compared with the recording (live_feed_snapshots) afterwards.
--
-- live_bout_changes: append-only, one row per bout per poll in which any
-- tracked field changed (live/reconcile.py CHANGE_FIELDS), as
-- {"field": [old, new]}. live_bouts holds only the latest state; this holds
-- when each state was reached. A card is about 15 bouts and a few changes
-- each, so a few hundred rows an event. Like every live_ table it is never
-- read by training, and fight_results stays the record.

BEGIN;

ALTER TABLE live_bouts
    ADD COLUMN IF NOT EXISTS corrected_at     TIMESTAMPTZ,   -- last time a shown result changed
    ADD COLUMN IF NOT EXISTS previous_result  JSONB,         -- the result before that change
    ADD COLUMN IF NOT EXISTS espn_status      TEXT,          -- ESPN status.type.name, as received
    ADD COLUMN IF NOT EXISTS espn_winner_side TEXT,          -- 'a' | 'b' | 'none', once ESPN has posted
    ADD COLUMN IF NOT EXISTS espn_posted_at   TIMESTAMPTZ;   -- first poll that saw ESPN's posted result

CREATE TABLE IF NOT EXISTS live_bout_changes (
    id                BIGSERIAL PRIMARY KEY,
    changed_at        TIMESTAMPTZ NOT NULL,   -- the poll's time
    upcoming_event_id VARCHAR(6) NOT NULL,
    upcoming_fight_id VARCHAR(6),
    ufc_fight_id      INTEGER,
    bout_label        TEXT,
    changes           JSONB NOT NULL
);

CREATE INDEX IF NOT EXISTS live_bout_changes_event_idx ON live_bout_changes (upcoming_event_id, changed_at);

COMMENT ON TABLE live_bout_changes IS
    'Every change the live poller made to a live_bouts row. Never read by training; fight_results stays the record.';

COMMIT;
