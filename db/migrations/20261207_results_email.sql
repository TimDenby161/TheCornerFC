-- Repeatable. Applied 2026-12-07, to staging and to production.
-- The results email (T-123, owner's decision 2026-12-07): once every match of a Premier League round
-- is finished, one email to each account that played that round in Beat the Model, with their own
-- results against the model and their place in the table. A service message about the player's own
-- game, so it needs no opt-in; players who asked for the round email are left out (it already gives
-- them the same figures). It carries no invitation to play, and every one has a one-click
-- unsubscribe with the account's own token.
--
--   email_results        one row per account the results email has been sent to: off (true: never
--                        again) and the unsubscribe token (random, never shown on a page). Written by
--                        the job before the first send.
--   email_results_sends  one row per account and round emailed: one results email a round each.
--
--   email_results_stop(p_token)  turns the results email off for the account holding the token;
--                                answers ok whatever the token, so it tells nobody whether one
--                                exists. Callable signed out: it is the link in the email.
--
-- The job (thecornerfc/pipeline/results_email.py, in the daily report's workflow) reads these tables,
-- the game's round tables and auth.users as the database owner. Size: about 100 bytes an account and
-- 40 bytes a send. Leaving the site removes both (ON DELETE CASCADE). Also in db/schema.sql.
BEGIN;

CREATE TABLE IF NOT EXISTS public.email_results (
    user_id uuid PRIMARY KEY REFERENCES auth.users (id) ON DELETE CASCADE,
    off boolean NOT NULL DEFAULT false,
    changed_at timestamptz NOT NULL DEFAULT now(),
    token uuid NOT NULL DEFAULT gen_random_uuid() UNIQUE
);

CREATE TABLE IF NOT EXISTS public.email_results_sends (
    user_id uuid NOT NULL REFERENCES auth.users (id) ON DELETE CASCADE,
    season smallint NOT NULL,
    round smallint NOT NULL,
    sent_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, season, round)
);
CREATE INDEX IF NOT EXISTS email_results_sends_day_idx ON public.email_results_sends (sent_at);

ALTER TABLE public.email_results ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.email_results_sends ENABLE ROW LEVEL SECURITY;

CREATE OR REPLACE FUNCTION public.email_results_stop(p_token uuid) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = '' AS $$
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF p_token IS NOT NULL THEN
        UPDATE public.email_results e SET off = true, changed_at = pg_catalog.now()
        WHERE e.token = p_token AND NOT e.off;
    END IF;
    RETURN pg_catalog.jsonb_build_object('ok', true);
END; $$;

-- Shut to the public key, signed-in callers and the service key, apart from the one function
DO $$ DECLARE r text; BEGIN
    FOREACH r IN ARRAY ARRAY['anon', 'authenticated', 'service_role'] LOOP
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
            EXECUTE format('REVOKE ALL ON public.email_results, public.email_results_sends FROM %I', r);
        END IF;
    END LOOP;
END; $$;
REVOKE ALL ON FUNCTION public.email_results_stop(uuid) FROM PUBLIC;
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        GRANT EXECUTE ON FUNCTION public.email_results_stop(uuid) TO anon;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        GRANT EXECUTE ON FUNCTION public.email_results_stop(uuid) TO authenticated;
    END IF;
END; $$;

COMMIT;
