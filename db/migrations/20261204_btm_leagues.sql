-- Repeatable. Applied 2026-12-04, to staging and to production.
-- Beat the Model's private leagues (T-121, owner's decision 2026-12-04, "Leagues + share card"):
-- a player makes a league and shares its invite link (/beat-the-model?join=CODE), for a WhatsApp
-- group of friends; anyone with the link who has an account can join. A league's table is the main
-- leaderboard's rating (btm_board_rows) for its members only, so both rank the same way.
--
--   btm_leagues           a league: its name, its invite code (10 capital letters and numbers, random),
--                         who made it (left empty if that account is deleted; the league stays).
--   btm_league_members    who is in each league. Removed with the account or the league.
--   btm_league_create(p_name)       make a league (the maker joins it): {ok, league, code}
--   btm_league_peek(p_code)         an invite's league name and how many are in it, for the invite
--                                   page; the only function a signed-out visitor may call
--   btm_league_join(p_code)         join by the invite code: {ok, league, name}
--   btm_league_leave(p_league)      leave a league; the last one out removes it
--   btm_leagues_mine()              the caller's leagues: [id, name, code, members, made by me]
--   btm_league_table(p_league, p_round)  a league's table, for its members only: the board's row
--                                   for each member with a name, members without picks last
-- Limits: a name of 3 to 30 characters; 20 leagues a player; 500 members a league. Join and leave
-- lock the league's row, and create and join lock the player, so the limits hold under calls at once.
-- Size: about 100 bytes a league and 60 a membership: 1,000 players in 3 leagues each is about
-- 0.2 MB. Reads: a league's table reads the board's rows for the season (one row a player) and the
-- league's members, each time a member opens it. No job changes. Also in db/schema.sql.
BEGIN;

CREATE TABLE IF NOT EXISTS public.btm_leagues (
    league_id  bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    code       text NOT NULL UNIQUE CHECK (code ~ '^[A-Z0-9]{10}$'),
    name       text NOT NULL CHECK (pg_catalog.char_length(name) BETWEEN 3 AND 30),
    made_by    uuid REFERENCES auth.users (id) ON DELETE SET NULL,
    made_at    timestamptz NOT NULL DEFAULT pg_catalog.now()
);
CREATE INDEX IF NOT EXISTS btm_leagues_made_by ON public.btm_leagues (made_by);

CREATE TABLE IF NOT EXISTS public.btm_league_members (
    league_id  bigint NOT NULL REFERENCES public.btm_leagues (league_id) ON DELETE CASCADE,
    user_id    uuid NOT NULL REFERENCES auth.users (id) ON DELETE CASCADE,
    joined_at  timestamptz NOT NULL DEFAULT pg_catalog.now(),
    PRIMARY KEY (league_id, user_id)
);
CREATE INDEX IF NOT EXISTS btm_league_members_user ON public.btm_league_members (user_id);

ALTER TABLE public.btm_leagues ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.btm_league_members ENABLE ROW LEVEL SECURITY;
DO $$ DECLARE r text; BEGIN
    FOREACH r IN ARRAY ARRAY['anon', 'authenticated'] LOOP
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
            EXECUTE format('REVOKE ALL ON public.btm_leagues, public.btm_league_members FROM %I', r);
        END IF;
    END LOOP;
END; $$;

-- A league name: 3 to 30 letters, numbers, spaces and a little punctuation, trimmed
CREATE OR REPLACE FUNCTION public.btm_league_name_ok(p_name text) RETURNS boolean
LANGUAGE sql IMMUTABLE SET search_path = '' AS $$
    SELECT p_name IS NOT NULL AND pg_catalog.btrim(p_name) ~ '^[A-Za-z0-9][A-Za-z0-9 .''&!?_-]{1,28}[A-Za-z0-9.''!?_-]$';
$$;

CREATE OR REPLACE FUNCTION public.btm_league_create(p_name text) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    v_me uuid := auth.uid();
    v_code text;
    v_id bigint;
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF v_me IS NULL OR coalesce((auth.jwt()->>'is_anonymous')::boolean, false) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Sign in to play');
    END IF;
    IF NOT public.btm_league_name_ok(p_name) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'A name of 3 to 30 letters or numbers');
    END IF;
    PERFORM pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended(v_me::text, 0));
    IF (SELECT pg_catalog.count(*) FROM public.btm_league_members m WHERE m.user_id = v_me) >= 20 THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'You can be in 20 leagues at most');
    END IF;
    LOOP
        -- 10 characters of A-Z and 0-9 from a random uuid's bytes (about 51 bits)
        SELECT pg_catalog.string_agg(pg_catalog.substr('ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789',
                   pg_catalog.get_byte(b.v, i) % 36 + 1, 1), '' ORDER BY i)
            INTO v_code
            FROM (SELECT pg_catalog.uuid_send(pg_catalog.gen_random_uuid()) AS v) b, pg_catalog.generate_series(0, 9) i;
        BEGIN
            INSERT INTO public.btm_leagues (code, name, made_by) VALUES (v_code, pg_catalog.btrim(p_name), v_me)
            RETURNING league_id INTO v_id;
            EXIT;
        EXCEPTION WHEN unique_violation THEN
            -- the same code drawn twice: draw again
        END;
    END LOOP;
    INSERT INTO public.btm_league_members (league_id, user_id) VALUES (v_id, v_me);
    RETURN pg_catalog.jsonb_build_object('ok', true, 'league', v_id, 'code', v_code);
END; $$;

CREATE OR REPLACE FUNCTION public.btm_league_peek(p_code text) RETURNS jsonb
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    RETURN coalesce((
        SELECT pg_catalog.jsonb_build_object('ok', true, 'name', l.name,
                   'members', (SELECT pg_catalog.count(*) FROM public.btm_league_members m WHERE m.league_id = l.league_id))
        FROM public.btm_leagues l WHERE l.code = pg_catalog.upper(pg_catalog.btrim(p_code))),
        pg_catalog.jsonb_build_object('ok', false, 'error', 'No league has that invite'));
END; $$;

CREATE OR REPLACE FUNCTION public.btm_league_join(p_code text) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    v_me uuid := auth.uid();
    l public.btm_leagues;
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF v_me IS NULL OR coalesce((auth.jwt()->>'is_anonymous')::boolean, false) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Sign in to play');
    END IF;
    PERFORM pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended(v_me::text, 0));
    SELECT * INTO l FROM public.btm_leagues x WHERE x.code = pg_catalog.upper(pg_catalog.btrim(p_code)) FOR UPDATE;
    IF NOT FOUND THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'No league has that invite');
    END IF;
    IF EXISTS (SELECT 1 FROM public.btm_league_members m WHERE m.league_id = l.league_id AND m.user_id = v_me) THEN
        RETURN pg_catalog.jsonb_build_object('ok', true, 'league', l.league_id, 'name', l.name);
    END IF;
    IF (SELECT pg_catalog.count(*) FROM public.btm_league_members m WHERE m.user_id = v_me) >= 20 THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'You can be in 20 leagues at most');
    END IF;
    IF (SELECT pg_catalog.count(*) FROM public.btm_league_members m WHERE m.league_id = l.league_id) >= 500 THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'That league is full');
    END IF;
    INSERT INTO public.btm_league_members (league_id, user_id) VALUES (l.league_id, v_me) ON CONFLICT DO NOTHING;
    RETURN pg_catalog.jsonb_build_object('ok', true, 'league', l.league_id, 'name', l.name);
END; $$;

CREATE OR REPLACE FUNCTION public.btm_league_leave(p_league bigint) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    v_me uuid := auth.uid();
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF v_me IS NULL OR coalesce((auth.jwt()->>'is_anonymous')::boolean, false) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Sign in to play');
    END IF;
    PERFORM 1 FROM public.btm_leagues x WHERE x.league_id = p_league FOR UPDATE;
    DELETE FROM public.btm_league_members m WHERE m.league_id = p_league AND m.user_id = v_me;
    DELETE FROM public.btm_leagues l WHERE l.league_id = p_league
        AND NOT EXISTS (SELECT 1 FROM public.btm_league_members m WHERE m.league_id = p_league);
    RETURN pg_catalog.jsonb_build_object('ok', true);
END; $$;

CREATE OR REPLACE FUNCTION public.btm_leagues_mine() RETURNS jsonb
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    v_me uuid := auth.uid();
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF v_me IS NULL OR coalesce((auth.jwt()->>'is_anonymous')::boolean, false) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Sign in to play');
    END IF;
    RETURN pg_catalog.jsonb_build_object('ok', true,
        -- [id, name, invite code, members, made by me]
        'leagues', coalesce((
            SELECT pg_catalog.jsonb_agg(pg_catalog.jsonb_build_array(l.league_id, l.name, l.code,
                       (SELECT pg_catalog.count(*) FROM public.btm_league_members c WHERE c.league_id = l.league_id),
                       l.made_by IS NOT DISTINCT FROM v_me) ORDER BY m.joined_at, l.league_id)
            FROM public.btm_league_members m JOIN public.btm_leagues l ON l.league_id = m.league_id
            WHERE m.user_id = v_me), '[]'::jsonb));
END; $$;

CREATE OR REPLACE FUNCTION public.btm_league_table(p_league bigint, p_round integer DEFAULT NULL) RETURNS jsonb
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    v_me uuid := auth.uid();
    v_season smallint := public.btm_season_of(pg_catalog.now());
    l public.btm_leagues;
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF v_me IS NULL OR coalesce((auth.jwt()->>'is_anonymous')::boolean, false) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Sign in to play');
    END IF;
    SELECT x.* INTO l FROM public.btm_leagues x
        JOIN public.btm_league_members m ON m.league_id = x.league_id AND m.user_id = v_me
        WHERE x.league_id = p_league;
    IF NOT FOUND THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Not a league you are in');
    END IF;
    RETURN (
        WITH members AS (
            SELECT m.user_id, p.display_name FROM public.btm_league_members m
            LEFT JOIN public.btm_players p ON p.user_id = m.user_id
            WHERE m.league_id = l.league_id),
        rows AS (
            SELECT r.* FROM public.btm_board_rows(v_season, p_round) r
            WHERE r.user_id IN (SELECT w.user_id FROM members w)),
        named AS (
            SELECT w.user_id, coalesce(w.display_name, 'New player') AS display_name, r.rating,
                   coalesce(r.xi_correct, 0) AS xi_correct, coalesce(r.xi_played, 0) AS xi_played, coalesce(r.xi_model, 0) AS xi_model,
                   coalesce(r.exact, 0) AS exact, coalesce(r.results, 0) AS results, coalesce(r.played, 0) AS played,
                   coalesce(r.model_exact, 0) AS model_exact, coalesce(r.model_results, 0) AS model_results, coalesce(r.teams, 0) AS teams,
                   CASE WHEN r.user_id IS NULL THEN NULL
                        ELSE pg_catalog.rank() OVER (ORDER BY r.user_id IS NULL, r.rating DESC, r.xi_correct DESC, r.results DESC) END AS pos
            FROM members w LEFT JOIN rows r ON r.user_id = w.user_id)
        SELECT pg_catalog.jsonb_build_object('ok', true, 'season', v_season, 'round', p_round,
            'league', l.league_id, 'name', l.name, 'code', l.code, 'mine', l.made_by IS NOT DISTINCT FROM v_me,
            'members', (SELECT pg_catalog.count(*) FROM named),
            -- as the board's rows: [position (null: no picks yet), name, rating, starters right, XIs,
            --  the model's starters on them, exact, right results, score picks, the model's exact,
            --  the model's results, teams, is it me]
            'top', coalesce((SELECT pg_catalog.jsonb_agg(pg_catalog.jsonb_build_array(n.pos, n.display_name, n.rating,
                        n.xi_correct, n.xi_played, n.xi_model, n.exact, n.results, n.played, n.model_exact,
                        n.model_results, n.teams, n.user_id = v_me) ORDER BY n.pos NULLS LAST, n.display_name)
                    FROM named n), '[]'::jsonb)));
END; $$;

REVOKE ALL ON FUNCTION public.btm_league_name_ok(text) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_league_create(text) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_league_peek(text) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_league_join(text) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_league_leave(bigint) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_leagues_mine() FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_league_table(bigint, integer) FROM PUBLIC;
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        REVOKE ALL ON FUNCTION public.btm_league_name_ok(text), public.btm_league_create(text), public.btm_league_join(text),
                               public.btm_league_leave(bigint), public.btm_leagues_mine(), public.btm_league_table(bigint, integer) FROM anon;
        GRANT EXECUTE ON FUNCTION public.btm_league_peek(text) TO anon;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        REVOKE ALL ON FUNCTION public.btm_league_name_ok(text) FROM authenticated;
        GRANT EXECUTE ON FUNCTION public.btm_league_create(text), public.btm_league_peek(text), public.btm_league_join(text),
                                  public.btm_league_leave(bigint), public.btm_leagues_mine(), public.btm_league_table(bigint, integer) TO authenticated;
    END IF;
END; $$;

COMMIT;
