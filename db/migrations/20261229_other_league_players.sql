-- Repeatable. Not yet applied.
-- Player match stats from 29 more leagues, kept apart from fixture_players (owner, 2026-12-29: "build the
-- 29 leagues download"). The ranks read every row of fixture_players, so these wait in a table of their
-- own, which no model and no page reads, until a test says they help.
--   other_fixture_players          the same columns as fixture_players
--   other_fixture_players_fetched  the matches asked for, so a run carries on where the last one stopped
--                                  and a match the feed has no players for isn't asked for again
-- Filled by the "Other leagues' players" workflow (python -m thecornerfc sync other_players), which has to
-- be on main first; without these tables it does nothing.
-- Cost: about 52,000 matches and 1.5 million rows, about 250 MB once (the database is at 4.9 GB of the
-- 8 GB in the plan), and about 2,600 API calls once, inside the plan. Also in db/schema.sql.
BEGIN;

CREATE TABLE IF NOT EXISTS public.other_fixture_players (LIKE public.fixture_players INCLUDING DEFAULTS);
CREATE UNIQUE INDEX IF NOT EXISTS other_fixture_players_key ON public.other_fixture_players (fixture_id, player_id);
CREATE TABLE IF NOT EXISTS public.other_fixture_players_fetched (
    fixture_id integer PRIMARY KEY,
    fetched_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE public.other_fixture_players ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.other_fixture_players_fetched ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.other_fixture_players, public.other_fixture_players_fetched FROM anon, authenticated;

-- the owner's own read-only role, for testing on this data
DROP POLICY IF EXISTS other_fixture_players_local ON public.other_fixture_players;
DROP POLICY IF EXISTS other_fixture_players_fetched_local ON public.other_fixture_players_fetched;
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'local_readonly') THEN
        GRANT SELECT ON public.other_fixture_players, public.other_fixture_players_fetched TO local_readonly;
        CREATE POLICY other_fixture_players_local ON public.other_fixture_players FOR SELECT TO local_readonly USING (true);
        CREATE POLICY other_fixture_players_fetched_local ON public.other_fixture_players_fetched FOR SELECT TO local_readonly USING (true);
    END IF;
END; $$;

COMMIT;
