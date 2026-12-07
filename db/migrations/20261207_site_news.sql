-- Repeatable. Applied 2026-12-07.
-- The site-news email (T-127, owner's decision 2026-12-07): news of new features and tips, about once
-- a month, to the accounts that asked for it. Marketing, so opt-in only (UK email law): an unticked
-- box when creating an account (kept in the account's sign-up details until the job or the account
-- reads it) and a switch on the Account page. Separate from the round email's answer, so saying
-- yes or no to one never answers the other. Every email has a one-click unsubscribe with the
-- account's own token.
--
--   email_site_news         one row per account that has answered: subscribed (true: send it),
--                           when and where it last answered (signup, account, unsubscribe: the record of
--                           consent; the latest answer only, which is the one relied on; the wording
--                           agreed to is kept, dated, in guide/accounts.md), and the unsubscribe token
--                           (random, never shown on a page).
--   email_site_news_sends   one row per account and issue sent: each issue once each.
--
--   email_site_news_get()          {asked, news} for the caller. An account that ticked the box when
--                              signing up is recorded here on first read.
--   email_site_news_set(p_on)      the caller's switch.
--   email_site_news_stop(p_token)  turns it off for the account holding the token; answers ok whatever
--                              the token. Callable signed out: it is the link in the email.
--
-- The job (thecornerfc/pipeline/site_news.py, in the daily report's workflow) reads these tables and
-- auth.users as the database owner. Size: about 120 bytes an account and 60 a send. Leaving the site
-- removes both (ON DELETE CASCADE). Also in db/schema.sql.
BEGIN;

CREATE TABLE IF NOT EXISTS public.email_site_news (
    user_id    uuid PRIMARY KEY REFERENCES auth.users (id) ON DELETE CASCADE,
    subscribed boolean NOT NULL DEFAULT false,
    changed_at timestamptz NOT NULL DEFAULT pg_catalog.now(),
    how        text NOT NULL CHECK (how IN ('signup', 'account', 'unsubscribe')),
    token      uuid NOT NULL DEFAULT gen_random_uuid() UNIQUE
);

CREATE TABLE IF NOT EXISTS public.email_site_news_sends (
    user_id uuid NOT NULL REFERENCES auth.users (id) ON DELETE CASCADE,
    issue   text NOT NULL CHECK (issue ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}-[a-z0-9-]{1,60}$'),
    sent_at timestamptz NOT NULL DEFAULT pg_catalog.now(),
    PRIMARY KEY (user_id, issue)
);
CREATE INDEX IF NOT EXISTS email_site_news_sends_day_idx ON public.email_site_news_sends (sent_at);

ALTER TABLE public.email_site_news ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.email_site_news_sends ENABLE ROW LEVEL SECURITY;

CREATE OR REPLACE FUNCTION public.email_site_news_get() RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    v_me uuid := auth.uid();
    v_on boolean;
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF v_me IS NULL OR coalesce((auth.jwt()->>'is_anonymous')::boolean, false) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Sign in first');
    END IF;
    SELECT e.subscribed INTO v_on FROM public.email_site_news e WHERE e.user_id = v_me;
    IF NOT FOUND THEN
        -- the box ticked when creating the account, kept in its sign-up details: recorded as seen
        -- now (an account can change its own sign-up details later, so not as of its creation)
        IF (SELECT (u.raw_user_meta_data->>'news_email') = 'true' FROM auth.users u WHERE u.id = v_me) THEN
            INSERT INTO public.email_site_news (user_id, subscribed, changed_at, how)
            VALUES (v_me, true, pg_catalog.now(), 'signup')
            ON CONFLICT (user_id) DO NOTHING;
            RETURN pg_catalog.jsonb_build_object('ok', true, 'asked', true, 'news', true);
        END IF;
        RETURN pg_catalog.jsonb_build_object('ok', true, 'asked', false, 'news', false);
    END IF;
    RETURN pg_catalog.jsonb_build_object('ok', true, 'asked', true, 'news', v_on);
END; $$;

CREATE OR REPLACE FUNCTION public.email_site_news_set(p_on boolean) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    v_me uuid := auth.uid();
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF v_me IS NULL OR coalesce((auth.jwt()->>'is_anonymous')::boolean, false) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Sign in first');
    END IF;
    IF p_on IS NULL THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Say yes or no');
    END IF;
    INSERT INTO public.email_site_news AS e (user_id, subscribed, how) VALUES (v_me, p_on, 'account')
    ON CONFLICT (user_id) DO UPDATE SET subscribed = EXCLUDED.subscribed, changed_at = pg_catalog.now(), how = 'account';
    RETURN pg_catalog.jsonb_build_object('ok', true, 'asked', true, 'news', p_on);
END; $$;

CREATE OR REPLACE FUNCTION public.email_site_news_stop(p_token uuid) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = '' AS $$
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF p_token IS NOT NULL THEN
        UPDATE public.email_site_news e SET subscribed = false, changed_at = pg_catalog.now(), how = 'unsubscribe'
        WHERE e.token = p_token AND e.subscribed;
    END IF;
    RETURN pg_catalog.jsonb_build_object('ok', true);
END; $$;

-- Shut to the public key, signed-in callers and the service key, apart from the three functions
DO $$ DECLARE r text; BEGIN
    FOREACH r IN ARRAY ARRAY['anon', 'authenticated', 'service_role'] LOOP
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
            EXECUTE format('REVOKE ALL ON public.email_site_news, public.email_site_news_sends FROM %I', r);
        END IF;
    END LOOP;
END; $$;
REVOKE ALL ON FUNCTION public.email_site_news_get() FROM PUBLIC;
REVOKE ALL ON FUNCTION public.email_site_news_set(boolean) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.email_site_news_stop(uuid) FROM PUBLIC;
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        REVOKE ALL ON FUNCTION public.email_site_news_get(), public.email_site_news_set(boolean) FROM anon;
        GRANT EXECUTE ON FUNCTION public.email_site_news_stop(uuid) TO anon;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        GRANT EXECUTE ON FUNCTION public.email_site_news_get(), public.email_site_news_set(boolean),
                                  public.email_site_news_stop(uuid) TO authenticated;
    END IF;
END; $$;

COMMIT;
