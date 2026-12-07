-- Repeatable. Applied 2026-12-07, to staging and to production.
-- Beat the Model's challenges and the game's news email (T-124, owner's decision 2026-12-07): a
-- player's challenge link carries their own code (/beat-the-model?vs=CODE); a friend who opens it and
-- saves a pick becomes their rival. Rivals see each other's round score in the results and round
-- emails, and a daily news email tells a player when someone took their challenge or joined one of
-- their private leagues. Both are service messages about the player's own game: no invitation to
-- play, and the unsubscribe is the results email's (email_results: one switch for the emails about
-- your games).
--
--   btm_challenge_codes   one row per player shown their challenge link (after their first pick):
--                         their code (10 capital letters and numbers, random). Removed with the account.
--   btm_rivals            one row per challenge taken: who sent it, who took it, when. Removed with
--                         either account.
--   email_news_sends      one row per news email sent: its time is also how far the next one looks
--                         back (at most 2 days).
--
--   btm_challenge_code()         the caller's code, made on the first call: {ok, code}
--   btm_challenge_peek(p_code)   the challenger's display name, for the page the link opens (null
--                                if they have none yet); the only function here a signed-out
--                                visitor may call
--   btm_challenge_take(p_code)   the caller takes the challenge: {ok, name}. Not their own, and once
--                                for each pair of players either way round; 50 taken at most.
--
-- Size: about 60 bytes a code, 60 a rival pair, 40 a news email. Reads: each function reads one row
-- by its key. The news email (thecornerfc/pipeline/game_news.py) reads the last 2 days of league
-- joins and rivals each morning. Also in db/schema.sql.
BEGIN;

CREATE TABLE IF NOT EXISTS public.btm_challenge_codes (
    user_id uuid PRIMARY KEY REFERENCES auth.users (id) ON DELETE CASCADE,
    code    text NOT NULL UNIQUE CHECK (code ~ '^[A-Z0-9]{10}$'),
    made_at timestamptz NOT NULL DEFAULT pg_catalog.now()
);

CREATE TABLE IF NOT EXISTS public.btm_rivals (
    challenger uuid NOT NULL REFERENCES auth.users (id) ON DELETE CASCADE,
    taker      uuid NOT NULL REFERENCES auth.users (id) ON DELETE CASCADE,
    taken_at   timestamptz NOT NULL DEFAULT pg_catalog.now(),
    PRIMARY KEY (challenger, taker),
    CHECK (challenger <> taker)
);
CREATE INDEX IF NOT EXISTS btm_rivals_taker ON public.btm_rivals (taker);
CREATE INDEX IF NOT EXISTS btm_rivals_taken_at ON public.btm_rivals (taken_at);
-- The news email looks for the last 2 days' joins
CREATE INDEX IF NOT EXISTS btm_league_members_joined_at ON public.btm_league_members (joined_at);

CREATE TABLE IF NOT EXISTS public.email_news_sends (
    user_id uuid NOT NULL REFERENCES auth.users (id) ON DELETE CASCADE,
    sent_at timestamptz NOT NULL DEFAULT pg_catalog.now(),
    PRIMARY KEY (user_id, sent_at)
);
CREATE INDEX IF NOT EXISTS email_news_sends_day_idx ON public.email_news_sends (sent_at);

ALTER TABLE public.btm_challenge_codes ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.btm_rivals ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.email_news_sends ENABLE ROW LEVEL SECURITY;

CREATE OR REPLACE FUNCTION public.btm_challenge_code() RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    v_me uuid := auth.uid();
    v_code text;
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF v_me IS NULL OR coalesce((auth.jwt()->>'is_anonymous')::boolean, false) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Sign in to play');
    END IF;
    SELECT c.code INTO v_code FROM public.btm_challenge_codes c WHERE c.user_id = v_me;
    WHILE v_code IS NULL LOOP
        -- 10 characters of A-Z and 0-9 from a random uuid's bytes, as a league's invite
        SELECT pg_catalog.string_agg(pg_catalog.substr('ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789',
                   pg_catalog.get_byte(b.v, i) % 36 + 1, 1), '' ORDER BY i)
            INTO v_code
            FROM (SELECT pg_catalog.uuid_send(pg_catalog.gen_random_uuid()) AS v) b, pg_catalog.generate_series(0, 9) i;
        BEGIN
            INSERT INTO public.btm_challenge_codes (user_id, code) VALUES (v_me, v_code);
        EXCEPTION WHEN unique_violation THEN
            -- the same code drawn twice, or a second call at once: read again, draw again if none
            SELECT c.code INTO v_code FROM public.btm_challenge_codes c WHERE c.user_id = v_me;
        END;
    END LOOP;
    RETURN pg_catalog.jsonb_build_object('ok', true, 'code', v_code);
END; $$;

CREATE OR REPLACE FUNCTION public.btm_challenge_peek(p_code text) RETURNS jsonb
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    RETURN coalesce((
        SELECT pg_catalog.jsonb_build_object('ok', true, 'name', p.display_name)
        FROM public.btm_challenge_codes c LEFT JOIN public.btm_players p ON p.user_id = c.user_id
        WHERE c.code = pg_catalog.upper(pg_catalog.btrim(p_code))),
        pg_catalog.jsonb_build_object('ok', false, 'error', 'No challenge has that link'));
END; $$;

CREATE OR REPLACE FUNCTION public.btm_challenge_take(p_code text) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    v_me uuid := auth.uid();
    v_them uuid;
    v_name text;
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF v_me IS NULL OR coalesce((auth.jwt()->>'is_anonymous')::boolean, false) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Sign in to play');
    END IF;
    SELECT c.user_id, p.display_name INTO v_them, v_name
        FROM public.btm_challenge_codes c LEFT JOIN public.btm_players p ON p.user_id = c.user_id
        WHERE c.code = pg_catalog.upper(pg_catalog.btrim(p_code));
    IF v_them IS NULL THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'No challenge has that link');
    END IF;
    IF v_them = v_me THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'That''s your own challenge');
    END IF;
    -- the taker (for the 50), then the pair in a fixed order (two players taking each other's at once)
    PERFORM pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended(v_me::text, 0));
    PERFORM pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended(
        LEAST(v_me, v_them)::text || GREATEST(v_me, v_them)::text, 0));
    IF EXISTS (SELECT 1 FROM public.btm_rivals r
               WHERE (r.challenger = v_them AND r.taker = v_me) OR (r.challenger = v_me AND r.taker = v_them)) THEN
        RETURN pg_catalog.jsonb_build_object('ok', true, 'name', v_name);
    END IF;
    IF (SELECT pg_catalog.count(*) FROM public.btm_rivals r WHERE r.taker = v_me) >= 50 THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'You have taken 50 challenges already');
    END IF;
    INSERT INTO public.btm_rivals (challenger, taker) VALUES (v_them, v_me) ON CONFLICT DO NOTHING;
    RETURN pg_catalog.jsonb_build_object('ok', true, 'name', v_name);
END; $$;

-- The tables: shut to the public key, signed-in callers and the service key. The functions: peek
-- signed out, all three signed in
DO $$ DECLARE r text; BEGIN
    FOREACH r IN ARRAY ARRAY['anon', 'authenticated', 'service_role'] LOOP
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
            EXECUTE format('REVOKE ALL ON public.btm_challenge_codes, public.btm_rivals, public.email_news_sends FROM %I', r);
        END IF;
    END LOOP;
END; $$;
REVOKE ALL ON FUNCTION public.btm_challenge_code() FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_challenge_peek(text) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_challenge_take(text) FROM PUBLIC;
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        REVOKE ALL ON FUNCTION public.btm_challenge_code(), public.btm_challenge_take(text) FROM anon;
        GRANT EXECUTE ON FUNCTION public.btm_challenge_peek(text) TO anon;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        GRANT EXECUTE ON FUNCTION public.btm_challenge_code(), public.btm_challenge_peek(text),
                                  public.btm_challenge_take(text) TO authenticated;
    END IF;
END; $$;

COMMIT;
