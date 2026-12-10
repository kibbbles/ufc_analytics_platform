-- 021_live_preview_role.sql
-- A login for watching live results privately while they are off on the site.
--
-- Why: in shadow mode (LIVE_PUBLIC off) the site shows no live results, but
-- Kabe wants to watch UFC 335 come in through the real live card. He runs the
-- API locally with LIVE_PUBLIC on, logged in as this role
-- (scripts/live-preview.ps1), and checks the poller with scripts/live-health.ps1.
--
-- Why not chat_reader (018): the chatbot runs SQL a model writes as that role,
-- so granting it the live tables would let the public chatbot answer "who
-- won?" with shadow results. Its 5 connections are also the chatbot's.
--
-- This role can SELECT the three upcoming tables the Upcoming page reads and
-- the three live tables the live card and the health check read, and nothing
-- else. It is read-only by default and owns nothing, so even a session that
-- turns read-only off has no table it may write. Every other page of a local
-- site logged in as this role fails with "permission denied"; that is expected.
--
-- No password here. Set one in the Supabase SQL editor:
--     ALTER ROLE live_preview PASSWORD '<long random password>';
-- then put the connection string in the repository's .env as
-- LIVE_PREVIEW_DATABASE_URL (same host and port as DATABASE_URL, user live_preview).
--
-- Row-level security is on for the upcoming tables, so each gets a policy that
-- lets this role read every row. The live tables have it off.

CREATE ROLE live_preview LOGIN CONNECTION LIMIT 3;
ALTER ROLE live_preview SET default_transaction_read_only = on;
ALTER ROLE live_preview SET statement_timeout = '10s';

GRANT USAGE ON SCHEMA public TO live_preview;
GRANT SELECT ON
    upcoming_events, upcoming_fights, upcoming_predictions,
    live_events, live_bouts, live_poll_log
TO live_preview;

DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['upcoming_events', 'upcoming_fights', 'upcoming_predictions'] LOOP
        EXECUTE format(
            'CREATE POLICY live_preview_select ON public.%I FOR SELECT TO live_preview USING (true)', t);
    END LOOP;
END $$;
