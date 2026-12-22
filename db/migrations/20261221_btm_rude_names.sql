-- Repeatable. Applied 2026-12-22.
-- Beat the Model: no rude names (owner's request, 2026-12-21). A rude display name had reached the
-- leaderboard: btm_set_name took any 3 to 20 letters or numbers. Now a name, or a private league's
-- name, is refused when it holds a rude word, and the display names already in use that do are
-- removed. A player's picks, XIs and totals belong to the account, not the name: removing the name
-- only takes the player off the tables until they choose another, and the page then asks for one.
-- Numbers on their own (69 and the like) are allowed.
--
--   btm_name_rude(p_name)   true when the name holds a rude word. The name is lowered, common
--                           letter swaps are undone (0 o, 1 i, 3 e, 4 a, 5 s, 7 t, @ a, $ s) and
--                           everything but letters dropped, then searched for the words below;
--                           short words that sit inside ordinary ones (Arsenal, Essex, Spice,
--                           Nazir, Shaggy) count only as a whole word of the name, and a few
--                           place names that hold a rude word (Scunthorpe, Penistone) are let through.
--   btm_set_name(p_name)    as before (20261130_btm_bots.sql), and refuses a rude name.
--   btm_league_create(p_name) as before (20261204_btm_leagues.sql), and refuses a rude name.
-- Cost: nothing stored; a few regular expressions on one short name a call.

CREATE OR REPLACE FUNCTION public.btm_name_rude(p_name text) RETURNS boolean
LANGUAGE sql IMMUTABLE SET search_path = '' AS $$
    WITH n AS (
        SELECT pg_catalog.lower(coalesce(p_name, '')) AS raw),
    s AS (
        -- squashed: letter swaps undone, only letters kept, place names that hold a rude word taken out
        SELECT n.raw,
               pg_catalog.regexp_replace(
                   pg_catalog.regexp_replace(pg_catalog.translate(n.raw, '013457@$', 'oieastas'), '[^a-z]', '', 'g'),
                   'scunthorpe|penistone|clitheroe|fukushima|shiite|shiitake|cockermouth|shitterton|hancock|peacock|cockerel|cockburn|dickinson|dickson|dickens',
                   '', 'g') AS sq
        FROM n)
    SELECT s.sq ~ ('fu+c*k|fvck|fck|phuck|sh+i+t|cu+nt|kunt|twat|wank|bollock|bellend|nigger|nigga|faggot|fagot|retard|spastic|spaz'
                   || '|paedo|pedophil|paedophil|nonce|whore|slut|dildo|pussy|penis|vagina|minge|fanny|gash|muncher'
                   || '|jizz|spunk|cumshot|cumslut|knobhead|knobend|dickhead|cocksuck|cockhead|prick|bitch|bastard|arsehol|asshol'
                   || '|piss|bugger|tosser|slag|rapist|porn|hitler|rimjob|blowjob|handjob|titties|boobies|tranny|golliwog|gollywog')
        OR s.raw ~ ('(^|[^a-z])(paki|dick|cock|cum|tit|tits|ass|arse|sex|rape|anal|fag|fags|nob|knob|bum|shag|shagger'
                    || '|nazi|wog|chink|kike|spic|coon|dyke|homo|queer|lesbo|isis)([^a-z]|$)')
    FROM s;
$$;

CREATE OR REPLACE FUNCTION public.btm_set_name(p_name text) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    v_me uuid := auth.uid();
    v_name text := pg_catalog.btrim(p_name);
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF v_me IS NULL OR coalesce((auth.jwt()->>'is_anonymous')::boolean, false) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Sign in to play');
    END IF;
    IF v_name IS NULL OR v_name !~ '^[A-Za-z0-9][A-Za-z0-9 ._-]{1,18}[A-Za-z0-9._-]$' THEN
        RETURN pg_catalog.jsonb_build_object('ok', false,
            'error', '3 to 20 letters or numbers (spaces, dots, dashes and underscores allowed)');
    END IF;
    IF public.btm_name_rude(v_name) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'That name isn''t allowed: please choose another');
    END IF;
    IF EXISTS (SELECT 1 FROM public.btm_players p WHERE pg_catalog.lower(p.display_name) = pg_catalog.lower(v_name)
               AND p.user_id <> v_me)
       OR EXISTS (SELECT 1 FROM public.btm_bots b WHERE pg_catalog.lower(b.name) = pg_catalog.lower(v_name)) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'That name is taken');
    END IF;
    INSERT INTO public.btm_players (user_id, display_name) VALUES (v_me, v_name)
    ON CONFLICT (user_id) DO UPDATE SET display_name = EXCLUDED.display_name;
    RETURN pg_catalog.jsonb_build_object('ok', true, 'name', v_name);
EXCEPTION WHEN unique_violation THEN
    RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'That name is taken');
END; $$;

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
    IF public.btm_name_rude(p_name) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'That name isn''t allowed: please choose another');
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

-- The rude names already in use: removed, so those players choose again (their picks stay)
DELETE FROM public.btm_players p WHERE public.btm_name_rude(p.display_name);

REVOKE ALL ON FUNCTION public.btm_name_rude(text) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_set_name(text) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_league_create(text) FROM PUBLIC;
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        REVOKE ALL ON FUNCTION public.btm_name_rude(text), public.btm_set_name(text), public.btm_league_create(text) FROM anon;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        REVOKE ALL ON FUNCTION public.btm_name_rude(text) FROM authenticated;
        GRANT EXECUTE ON FUNCTION public.btm_set_name(text), public.btm_league_create(text) TO authenticated;
    END IF;
END; $$;
