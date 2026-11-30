-- Repeatable. Applied 2026-11-30 to staging; production waiting.
-- The round email (T-116, owner's decision 2026-11-30): an email before each Premier League round to
-- the accounts that asked for it: the round is open in Beat the Model, how they did in the last one
-- against the model, and where they are in the table. Opt-in only (UK email law): an unticked box
-- when creating an account (kept in the account's sign-up details until first read here), a question
-- on Beat the Model and the Account page until answered, and a switch on the Account page. Every
-- email has a one-click unsubscribe link with the account's own token.
--
--   email_prefs   one row per account that has answered: weekly (true: send it), when it answered,
--                 and the unsubscribe token (random, never shown on a page).
--   email_sends   one row per account and round emailed: the job sends each account one email a
--                 round, at most a fixed number a day (Resend's free plan, shared with the site's
--                 other emails), and carries on the next morning.
--
--   email_prefs_get()           {asked, weekly} for the caller. An account that ticked the box
--                               when signing up is recorded here on first read.
--   email_prefs_set(p_weekly)   the caller's answer or switch.
--   email_unsubscribe(p_token)  turns the email off for the account holding the token; answers ok
--                               whatever the token, so it tells nobody whether one exists. Callable
--                               signed out: it is the link in the email.
--
-- The job (thecornerfc/pipeline/round_email.py, in the daily report's workflow) reads these tables
-- and auth.users as the database owner. Size: about 100 bytes an account, 40 bytes a send. Leaving
-- the site removes both (ON DELETE CASCADE). Also in db/schema.sql.
BEGIN;

CREATE TABLE IF NOT EXISTS public.email_prefs (
    user_id uuid PRIMARY KEY REFERENCES auth.users (id) ON DELETE CASCADE,
    weekly boolean NOT NULL DEFAULT false,
    answered_at timestamptz NOT NULL DEFAULT now(),
    token uuid NOT NULL DEFAULT gen_random_uuid() UNIQUE
);
CREATE INDEX IF NOT EXISTS email_prefs_weekly_idx ON public.email_prefs (user_id) WHERE weekly;

CREATE TABLE IF NOT EXISTS public.email_sends (
    user_id uuid NOT NULL REFERENCES auth.users (id) ON DELETE CASCADE,
    season smallint NOT NULL,
    round smallint NOT NULL,
    sent_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, season, round)
);
CREATE INDEX IF NOT EXISTS email_sends_day_idx ON public.email_sends (sent_at);

ALTER TABLE public.email_prefs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.email_sends ENABLE ROW LEVEL SECURITY;

CREATE OR REPLACE FUNCTION public.email_prefs_get() RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    v_me uuid := auth.uid();
    v_weekly boolean;
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF v_me IS NULL OR coalesce((auth.jwt()->>'is_anonymous')::boolean, false) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Sign in first');
    END IF;
    SELECT e.weekly INTO v_weekly FROM public.email_prefs e WHERE e.user_id = v_me;
    IF NOT FOUND THEN
        -- the box ticked when creating the account, kept in its sign-up details
        -- (answered when the account was created, which is when the box was ticked)
        IF (SELECT (u.raw_user_meta_data->>'weekly_email') = 'true' FROM auth.users u WHERE u.id = v_me) THEN
            INSERT INTO public.email_prefs (user_id, weekly, answered_at)
            SELECT v_me, true, u.created_at FROM auth.users u WHERE u.id = v_me
            ON CONFLICT (user_id) DO NOTHING;
            RETURN pg_catalog.jsonb_build_object('ok', true, 'asked', true, 'weekly', true);
        END IF;
        RETURN pg_catalog.jsonb_build_object('ok', true, 'asked', false, 'weekly', false);
    END IF;
    RETURN pg_catalog.jsonb_build_object('ok', true, 'asked', true, 'weekly', v_weekly);
END; $$;

CREATE OR REPLACE FUNCTION public.email_prefs_set(p_weekly boolean) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    v_me uuid := auth.uid();
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF v_me IS NULL OR coalesce((auth.jwt()->>'is_anonymous')::boolean, false) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Sign in first');
    END IF;
    IF p_weekly IS NULL THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Say yes or no');
    END IF;
    INSERT INTO public.email_prefs AS e (user_id, weekly) VALUES (v_me, p_weekly)
    ON CONFLICT (user_id) DO UPDATE SET weekly = EXCLUDED.weekly, answered_at = pg_catalog.now();
    RETURN pg_catalog.jsonb_build_object('ok', true, 'asked', true, 'weekly', p_weekly);
END; $$;

CREATE OR REPLACE FUNCTION public.email_unsubscribe(p_token uuid) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = '' AS $$
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF p_token IS NOT NULL THEN
        UPDATE public.email_prefs e SET weekly = false, answered_at = pg_catalog.now()
        WHERE e.token = p_token AND e.weekly;
    END IF;
    RETURN pg_catalog.jsonb_build_object('ok', true);
END; $$;

-- Shut to the public key, signed-in callers and the service key, apart from the three functions
DO $$ DECLARE r text; BEGIN
    FOREACH r IN ARRAY ARRAY['anon', 'authenticated', 'service_role'] LOOP
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
            EXECUTE format('REVOKE ALL ON public.email_prefs, public.email_sends FROM %I', r);
        END IF;
    END LOOP;
END; $$;
REVOKE ALL ON FUNCTION public.email_prefs_get() FROM PUBLIC;
REVOKE ALL ON FUNCTION public.email_prefs_set(boolean) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.email_unsubscribe(uuid) FROM PUBLIC;
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        REVOKE ALL ON FUNCTION public.email_prefs_get(), public.email_prefs_set(boolean) FROM anon;
        GRANT EXECUTE ON FUNCTION public.email_unsubscribe(uuid) TO anon;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        GRANT EXECUTE ON FUNCTION public.email_prefs_get(), public.email_prefs_set(boolean),
                                  public.email_unsubscribe(uuid) TO authenticated;
    END IF;
END; $$;

COMMIT;
