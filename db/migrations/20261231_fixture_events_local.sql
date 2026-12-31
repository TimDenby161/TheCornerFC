-- Repeatable. Applied 2026-12-31, to production (staging has no such login).
-- The match events can be read by the owner's own Mac, through its read-only login, so a model test
-- can take penalties out of a player's goals (idea I-003, 2026-12-31). Every other match table is
-- already open to that login. It can only read, and the public key still reaches nothing here.
--
-- One policy, nothing stored. Also in db/schema.sql.
BEGIN;

DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'local_readonly') THEN
        GRANT SELECT ON public.fixture_events TO local_readonly;
        DROP POLICY IF EXISTS fixture_events_local ON public.fixture_events;
        CREATE POLICY fixture_events_local ON public.fixture_events FOR SELECT TO local_readonly USING (true);
    END IF;
END; $$;

COMMIT;
