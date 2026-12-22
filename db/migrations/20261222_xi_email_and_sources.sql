-- Repeatable. Applied to staging 2026-12-22; production waiting for the owner.
-- Two things for the free marketing push (2026-12-22):
--
-- 1. The deadline-day email list: anyone, signed in or not, can leave an email address on the home
--    page, Predicted line-ups or Beat the Model to be sent two free predicted XIs about 24 hours
--    before each FPL deadline. Double opt-in (UK PECR/GDPR): an address gets nothing but one
--    confirmation email until its link is pressed, and every email carries an unsubscribe link.
--
--      xi_email_list    one row an address: its token (the confirm and unsubscribe links), where the
--                       visitor came from (src), when it joined, was sent its confirmation, confirmed
--                       and unsubscribed. An unsubscribed row is kept so the address isn't emailed
--                       again; it is deleted on a removal request (thecornerfc/privacy).
--      xi_email_sends   one row an email sent: the confirmation ('confirm') or a round's XIs
--                       ('2026-17'). The job counts these in the emails' shared daily cap.
--      xi_list_join(p_email, p_src)   signed out: puts an address on the list as waiting. Answers
--                       the same whatever happened, so the box can't tell anyone who is on it, and
--                       stops taking addresses past 30 an hour or 200 a day.
--      xi_list_confirm(p_token)   signed out: the confirmation link's button. True when confirmed.
--      xi_list_stop(p_token)      signed out: the unsubscribe button (/email/stop?k=xi).
--
-- 2. Where visitors come from (?src= on a link, beside the creator links' ?ref=): the site keeps the
--    first src a visitor arrives with in a cookie (fc_src, 30 days), counts the landing once, and the
--    account made from that browser keeps it.
--
--      site_src_visits  visits a day by src (only tagged landings; the rest are "direct").
--      src_landing(p_src)   signed out: counts one tagged landing for today.
--      account_sources  one row an account that arrived with a src: the src and when it signed up.
--                       Filled from an email sign-up's details (raw_user_meta_data.src) by a trigger,
--                       or claimed by a Google sign-up on its first page back (source_claim).
--      source_claim(p_src)  signed in: the caller's account takes the src if it was made in the last
--                       hour and has none yet.
--
-- The job (thecornerfc/pipeline/xi_email.py) and the owner's report read these as the database owner.
-- Size: about 150 bytes an address, 60 a send, 40 a src a day, 80 an account with a src. Reads: each
-- function touches one row by its key, or counts the last day's rows by an index. Leaving the site
-- removes the account's row (ON DELETE CASCADE). Also in db/schema.sql.
BEGIN;

CREATE TABLE IF NOT EXISTS public.xi_email_list (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    email           text NOT NULL UNIQUE CHECK (email = pg_catalog.lower(email) AND pg_catalog.length(email) <= 254),
    token           uuid NOT NULL DEFAULT gen_random_uuid() UNIQUE,
    src             text CHECK (src ~ '^[a-z0-9_-]{1,32}$'),
    created_at      timestamptz NOT NULL DEFAULT pg_catalog.now(),
    confirm_sent_at timestamptz,
    confirmed_at    timestamptz,
    unsubscribed_at timestamptz
);
CREATE INDEX IF NOT EXISTS xi_email_list_created_idx ON public.xi_email_list (created_at);
ALTER TABLE public.xi_email_list ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.xi_email_list FROM PUBLIC, anon, authenticated;

CREATE TABLE IF NOT EXISTS public.xi_email_sends (
    list_id bigint NOT NULL REFERENCES public.xi_email_list (id) ON DELETE CASCADE,
    what    text NOT NULL CHECK (what = 'confirm' OR what ~ '^[0-9]{4}-[0-9]{1,2}$'),
    sent_at timestamptz NOT NULL DEFAULT pg_catalog.now(),
    PRIMARY KEY (list_id, what)
);
CREATE INDEX IF NOT EXISTS xi_email_sends_sent_idx ON public.xi_email_sends (sent_at);
ALTER TABLE public.xi_email_sends ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.xi_email_sends FROM PUBLIC, anon, authenticated;

-- A new address waits for its confirmation. One already confirmed is left alone; one that
-- unsubscribed over a day ago, or waited over a week without a confirmation, starts again (with a
-- new token, so an old link does nothing).
CREATE OR REPLACE FUNCTION public.xi_list_join(p_email text, p_src text DEFAULT NULL) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    v_email text := pg_catalog.lower(pg_catalog.btrim(p_email));
    v_src text := pg_catalog.lower(p_src);
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF v_email IS NULL OR pg_catalog.length(v_email) > 254
       OR v_email !~ '^[^@[:space:]]+@[^@[:space:]]+\.[a-z]{2,}$' THEN
        RETURN pg_catalog.jsonb_build_object('ok', false);
    END IF;
    IF v_src IS NULL OR v_src !~ '^[a-z0-9_-]{1,32}$' THEN
        v_src := NULL;
    END IF;
    IF (SELECT pg_catalog.count(*) FROM public.xi_email_list l WHERE l.created_at > pg_catalog.now() - interval '1 hour') >= 30
       OR (SELECT pg_catalog.count(*) FROM public.xi_email_list l WHERE l.created_at > pg_catalog.now() - interval '1 day') >= 200 THEN
        RETURN pg_catalog.jsonb_build_object('ok', true);
    END IF;
    INSERT INTO public.xi_email_list AS l (email, src) VALUES (v_email, v_src)
    ON CONFLICT (email) DO UPDATE
        SET token = pg_catalog.gen_random_uuid(), created_at = pg_catalog.now(), confirm_sent_at = NULL,
            confirmed_at = NULL, unsubscribed_at = NULL, src = coalesce(EXCLUDED.src, l.src)
        WHERE (l.unsubscribed_at IS NOT NULL AND l.unsubscribed_at < pg_catalog.now() - interval '1 day')
           OR (l.confirmed_at IS NULL AND l.unsubscribed_at IS NULL AND l.created_at < pg_catalog.now() - interval '7 days');
    RETURN pg_catalog.jsonb_build_object('ok', true);
END; $$;
REVOKE ALL ON FUNCTION public.xi_list_join(text, text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.xi_list_join(text, text) TO anon, authenticated;

-- Only an address that was sent its confirmation can confirm, and not after unsubscribing
CREATE OR REPLACE FUNCTION public.xi_list_confirm(p_token uuid) RETURNS boolean
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = '' AS $$
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF p_token IS NULL THEN
        RETURN false;
    END IF;
    UPDATE public.xi_email_list l SET confirmed_at = coalesce(l.confirmed_at, pg_catalog.now())
    WHERE l.token = p_token AND l.confirm_sent_at IS NOT NULL AND l.unsubscribed_at IS NULL;
    RETURN FOUND;
END; $$;
REVOKE ALL ON FUNCTION public.xi_list_confirm(uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.xi_list_confirm(uuid) TO anon, authenticated;

CREATE OR REPLACE FUNCTION public.xi_list_stop(p_token uuid) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = '' AS $$
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF p_token IS NOT NULL THEN
        UPDATE public.xi_email_list l SET unsubscribed_at = pg_catalog.now()
        WHERE l.token = p_token AND l.unsubscribed_at IS NULL;
    END IF;
    RETURN pg_catalog.jsonb_build_object('ok', true);
END; $$;
REVOKE ALL ON FUNCTION public.xi_list_stop(uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.xi_list_stop(uuid) TO anon, authenticated;

CREATE TABLE IF NOT EXISTS public.site_src_visits (
    day    date NOT NULL,
    src    text NOT NULL CHECK (src ~ '^[a-z0-9_-]{1,32}$'),
    visits integer NOT NULL DEFAULT 0,
    PRIMARY KEY (day, src)
);
ALTER TABLE public.site_src_visits ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.site_src_visits FROM PUBLIC, anon, authenticated;

-- One tagged landing (the site calls it once a browser, when it sets the cookie). At most 50
-- different srcs a day, so made-up values can't fill the table.
CREATE OR REPLACE FUNCTION public.src_landing(p_src text) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    v_src text := pg_catalog.lower(p_src);
    v_day date := (pg_catalog.now() AT TIME ZONE 'UTC')::date;
BEGIN
    IF v_src IS NULL OR v_src !~ '^[a-z0-9_-]{1,32}$' THEN
        RETURN pg_catalog.jsonb_build_object('ok', false);
    END IF;
    UPDATE public.site_src_visits s SET visits = s.visits + 1 WHERE s.day = v_day AND s.src = v_src;
    IF NOT FOUND AND (SELECT pg_catalog.count(*) FROM public.site_src_visits s WHERE s.day = v_day) < 50 THEN
        INSERT INTO public.site_src_visits AS s (day, src, visits) VALUES (v_day, v_src, 1)
        ON CONFLICT (day, src) DO UPDATE SET visits = s.visits + 1;
    END IF;
    RETURN pg_catalog.jsonb_build_object('ok', true);
END; $$;
REVOKE ALL ON FUNCTION public.src_landing(text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.src_landing(text) TO anon, authenticated;

CREATE TABLE IF NOT EXISTS public.account_sources (
    user_id      uuid PRIMARY KEY REFERENCES auth.users (id) ON DELETE CASCADE,
    src          text NOT NULL CHECK (src ~ '^[a-z0-9_-]{1,32}$'),
    signed_up_at timestamptz NOT NULL DEFAULT pg_catalog.now()
);
CREATE INDEX IF NOT EXISTS account_sources_src_idx ON public.account_sources (src);
ALTER TABLE public.account_sources ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.account_sources FROM PUBLIC, anon, authenticated;

-- An email sign-up carries the src in its details. Never stops a sign-up.
CREATE OR REPLACE FUNCTION public.source_from_signup() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    v_src text := pg_catalog.lower(NEW.raw_user_meta_data->>'src');
BEGIN
    IF v_src ~ '^[a-z0-9_-]{1,32}$' THEN
        INSERT INTO public.account_sources (user_id, src, signed_up_at) VALUES (NEW.id, v_src, NEW.created_at)
        ON CONFLICT (user_id) DO NOTHING;
    END IF;
    RETURN NEW;
EXCEPTION WHEN OTHERS THEN
    RETURN NEW;
END; $$;
REVOKE ALL ON FUNCTION public.source_from_signup() FROM PUBLIC, anon, authenticated;
DROP TRIGGER IF EXISTS source_from_signup ON auth.users;
CREATE TRIGGER source_from_signup AFTER INSERT ON auth.users
    FOR EACH ROW EXECUTE FUNCTION public.source_from_signup();

CREATE OR REPLACE FUNCTION public.source_claim(p_src text) RETURNS boolean
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    v_me uuid := auth.uid();
    v_src text := pg_catalog.lower(p_src);
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF v_me IS NULL OR coalesce((auth.jwt()->>'is_anonymous')::boolean, false)
       OR v_src IS NULL OR v_src !~ '^[a-z0-9_-]{1,32}$' THEN
        RETURN false;
    END IF;
    INSERT INTO public.account_sources (user_id, src, signed_up_at)
    SELECT u.id, v_src, u.created_at FROM auth.users u
    WHERE u.id = v_me AND u.created_at > pg_catalog.now() - interval '1 hour'
    ON CONFLICT (user_id) DO NOTHING;
    RETURN FOUND;
END; $$;
REVOKE ALL ON FUNCTION public.source_claim(text) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION public.source_claim(text) TO authenticated;

COMMIT;
NOTIFY pgrst, 'reload schema';
