-- Repeatable. Applied 2026-12-31.
-- Each player's real expected goals in a match, from where his shots were taken (PitchAPI; the owner's
-- decision, 2026-12-31), for the Finishing score on the players list. No model and no page reads it: the
-- export does (publish/site_finishing.py), and without this table it keeps the scores it had.
--   players  {player_id: [expected goals, goals]}, penalties left out, for whoever had a shot;
--            a json null where the source has no shots for the match
-- Filled by the nightly run (python -m thecornerfc real-xg): this season and last in the 13 leagues with
-- per-match player stats.
-- Cost: one row a match, about 8,000 rows and 3 MB, and about 4,000 rows a season replaced as an old
-- season drops out. Also in db/schema.sql.
BEGIN;

CREATE TABLE IF NOT EXISTS public.fixture_real_xg (
    fixture_id integer PRIMARY KEY REFERENCES public.fixtures(fixture_id) ON DELETE CASCADE,
    players jsonb NOT NULL,
    fetched_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE public.fixture_real_xg ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.fixture_real_xg FROM PUBLIC, anon, authenticated;

-- the owner's own read-only role, for testing on this data
DROP POLICY IF EXISTS fixture_real_xg_local ON public.fixture_real_xg;
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'local_readonly') THEN
        GRANT SELECT ON public.fixture_real_xg TO local_readonly;
        CREATE POLICY fixture_real_xg_local ON public.fixture_real_xg FOR SELECT TO local_readonly USING (true);
    END IF;
END; $$;

COMMIT;
