-- 025_live_between_rounds.sql
--
-- Between rounds UFC.com clears LiveRoundNumber while the bout is still the
-- live fight, so the card showed "In progress" with no round for the minute
-- of rest. The poller now keeps the last round in live_round and sets
-- between_rounds, and the card shows "After R1". Also true after the last
-- round while the result is awaited.

BEGIN;

ALTER TABLE live_bouts
    ADD COLUMN IF NOT EXISTS between_rounds BOOLEAN NOT NULL DEFAULT FALSE;

COMMIT;
