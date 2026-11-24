-- 013_live_results.sql
-- Provisional fight-night results (Phase 1 of the live-results work).
--
-- NOT APPLIED TO PRODUCTION. This lives on the live-results-phase1 branch and
-- is applied only to the local replay database (live/replay/seed.py) until
-- the Dec 5 2026 recording has been compared with the replay's assumptions.
--
-- live/poller.py writes these tables once a minute during an event window;
-- GET /api/v1/live/events/{id} reads them. Every result here is provisional:
-- the weekly UFCStats scrape stays the only source of fight_results, and
-- nothing in features/ or ml/ may read a live_ table (a test enforces this).
--
-- live_events and live_bouts keep their own copies of names and dates and have
-- no foreign keys into upcoming_*: upcoming cards are purged after the archive,
-- and these rows must outlive them for the post-event comparison.

BEGIN;

CREATE TABLE IF NOT EXISTS live_events (
    upcoming_event_id    VARCHAR(6) PRIMARY KEY,
    event_name           TEXT,
    event_date           DATE NOT NULL,
    ufc_event_fmid       INTEGER,
    status               TEXT NOT NULL DEFAULT 'polling',   -- 'polling' | 'complete'
    window_opens_at      TIMESTAMPTZ NOT NULL,
    window_closes_at     TIMESTAMPTZ NOT NULL,               -- hard cap
    first_polled_at      TIMESTAMPTZ,
    last_polled_at       TIMESTAMPTZ,
    last_ufc_ok_at       TIMESTAMPTZ,
    last_espn_ok_at      TIMESTAMPTZ,
    consecutive_failures INTEGER NOT NULL DEFAULT 0,
    all_final_since      TIMESTAMPTZ,
    completed_at         TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS live_bouts (
    id                   BIGSERIAL PRIMARY KEY,
    upcoming_event_id    VARCHAR(6) NOT NULL,
    upcoming_fight_id    VARCHAR(6),          -- NULL: on UFC.com's card but not ours (late replacement)
    ufc_fight_id         INTEGER,             -- NULL: on our card but not UFC.com's
    bout_order           INTEGER,             -- 1 = main event
    segment              TEXT,                -- UFC.com CardSegment: 'Main', 'Prelims1', ...
    segment_start_at     TIMESTAMPTZ,
    fighter_a_name       TEXT,                -- our names when matched, else UFC.com's
    fighter_b_name       TEXT,
    status               TEXT NOT NULL,       -- 'scheduled' | 'in_progress' | 'final' | 'cancelled' | 'off_card'
    raw_status           TEXT,                -- UFC.com Status as received, for the Dec 5 comparison
    live_round           INTEGER,
    outcome              TEXT,                -- 'win' | 'draw' | 'no_contest'
    winner_side          TEXT,                -- 'a' | 'b', relative to fighter_a/b_name
    method               TEXT,
    end_round            INTEGER,
    end_time             TEXT,
    result_first_seen_at TIMESTAMPTZ,
    espn_agrees          BOOLEAN,             -- NULL: ESPN has no posted result to compare
    disagreement_since   TIMESTAMPTZ,
    hold_reason          TEXT,                -- why a result is withheld: 'sources_disagree' | 'changed_after_final'
    provisional          BOOLEAN NOT NULL DEFAULT TRUE,
    missing_polls        INTEGER NOT NULL DEFAULT 0,
    updated_at           TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE UNIQUE INDEX IF NOT EXISTS live_bouts_event_ufc_idx
    ON live_bouts (upcoming_event_id, ufc_fight_id) WHERE ufc_fight_id IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS live_bouts_event_ours_idx
    ON live_bouts (upcoming_event_id, upcoming_fight_id) WHERE upcoming_fight_id IS NOT NULL;

CREATE TABLE IF NOT EXISTS live_poll_log (
    id                BIGSERIAL PRIMARY KEY,
    polled_at         TIMESTAMPTZ NOT NULL,
    upcoming_event_id VARCHAR(6),             -- NULL: no event window was open
    ok                BOOLEAN NOT NULL,
    ufc_http          INTEGER,
    espn_http         INTEGER,
    bouts_checked     INTEGER NOT NULL DEFAULT 0,
    changes           JSONB,
    errors            JSONB,
    duration_ms       INTEGER
);

CREATE INDEX IF NOT EXISTS live_poll_log_polled_idx ON live_poll_log (polled_at);

COMMENT ON TABLE live_bouts IS
    'Provisional fight-night results from UFC.com, cross-checked with ESPN. Never read by training; fight_results stays the record.';

COMMIT;
