-- 018_chat_reader_role.sql
-- A login for the chatbot that can only read the tables it answers from.
--
-- Why: the chatbot runs SQL a model writes from user text. As the postgres
-- role, one SELECT could still call pg_terminate_backend on other connections
-- (postgres is a member of pg_signal_backend), and any future gap in the
-- read-only guard in api/v1/endpoints/chat.py would have the owner's rights.
-- This role has SELECT on nine tables and nothing else, is read-only by
-- default, and can only signal its own connections.
--
-- No password here. Set one in the Supabase SQL editor:
--     ALTER ROLE chat_reader PASSWORD '<long random password>';
-- then store the connection string as the CHAT_DATABASE_URL secret
-- (docs/credentials_inventory.md).
--
-- Row-level security is on for all nine tables, so without a policy the role
-- would see no rows. Each policy lets it read every row of one table.

CREATE ROLE chat_reader LOGIN CONNECTION LIMIT 5;
ALTER ROLE chat_reader SET default_transaction_read_only = on;
ALTER ROLE chat_reader SET statement_timeout = '5s';

GRANT USAGE ON SCHEMA public TO chat_reader;
GRANT SELECT ON
    event_details, fight_details, fight_results, fight_stats, fighter_details,
    fighter_tott, upcoming_events, upcoming_fights, upcoming_predictions
TO chat_reader;

DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY[
        'event_details', 'fight_details', 'fight_results', 'fight_stats', 'fighter_details',
        'fighter_tott', 'upcoming_events', 'upcoming_fights', 'upcoming_predictions'
    ] LOOP
        EXECUTE format(
            'CREATE POLICY chat_reader_select ON public.%I FOR SELECT TO chat_reader USING (true)', t);
    END LOOP;
END $$;
