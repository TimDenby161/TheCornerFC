-- Repeatable. Applied to staging and production 2026-12-22.
-- Creator links (the owner's creator deal, 2026-12-10): a creator is paid only for results, so each
-- has a link of their own (thecornerfc.com/?ref=name) and the account that signs up from it keeps
-- that name. The site keeps the first creator's name a visitor arrives with in a cookie (fc_ref, 30
-- days); it goes with an email sign-up (raw_user_meta_data.ref, recorded here when the account is
-- made, whichever browser opens the confirmation link) and is claimed by a Google sign-up on its
-- first page back (referral_claim). Only a new account can take a name, and only once.
--
--   referrals       one row per account that signed up from a creator's link: the name, when it
--                   signed up, when its free trial started and when it first paid after the trial
--                   (filled from public.subscriptions as Stripe's webhook writes it).
--   referral_claim(p_ref)   the caller's account takes the name if it was made in the last hour and
--                   has none yet; true when it did. Signed-in callers only.
--   my_referral()   the caller's name or null, for Stripe's checkout metadata. Signed-in only.
--   creator_refs_report   per name: confirmed sign-ups, trials started, paid past the trial, still
--                   paying. For the owner, in the SQL editor: select * from creator_refs_report;
--                   Neither key can read it.
--
-- Size: about 80 bytes an account from a creator's link. Reads: each function reads one row by its
-- key; the trigger on subscriptions updates one row by its key. Leaving the site removes the row
-- (ON DELETE CASCADE). Also in db/schema.sql.
BEGIN;

CREATE TABLE IF NOT EXISTS public.referrals (
    user_id uuid PRIMARY KEY REFERENCES auth.users (id) ON DELETE CASCADE,
    ref text NOT NULL CHECK (ref ~ '^[a-z0-9_-]{1,32}$'),
    signed_up_at timestamptz NOT NULL DEFAULT now(),
    trial_started_at timestamptz,
    paid_at timestamptz
);
CREATE INDEX IF NOT EXISTS referrals_ref_idx ON public.referrals (ref);
ALTER TABLE public.referrals ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.referrals FROM PUBLIC, anon, authenticated;

-- An email sign-up carries the name in its details: recorded as the account is made. Never stops a
-- sign-up: a name that isn't one is left out.
CREATE OR REPLACE FUNCTION public.referral_from_signup() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    v_ref text := pg_catalog.lower(NEW.raw_user_meta_data->>'ref');
BEGIN
    IF v_ref ~ '^[a-z0-9_-]{1,32}$' THEN
        INSERT INTO public.referrals (user_id, ref, signed_up_at) VALUES (NEW.id, v_ref, NEW.created_at)
        ON CONFLICT (user_id) DO NOTHING;
    END IF;
    RETURN NEW;
EXCEPTION WHEN OTHERS THEN
    RETURN NEW;
END; $$;
REVOKE ALL ON FUNCTION public.referral_from_signup() FROM PUBLIC, anon, authenticated;
DROP TRIGGER IF EXISTS referral_from_signup ON auth.users;
CREATE TRIGGER referral_from_signup AFTER INSERT ON auth.users
    FOR EACH ROW EXECUTE FUNCTION public.referral_from_signup();

-- A Google sign-up has no details of ours: the site claims the name on its first page back
CREATE OR REPLACE FUNCTION public.referral_claim(p_ref text) RETURNS boolean
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    v_me uuid := auth.uid();
    v_ref text := pg_catalog.lower(p_ref);
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF v_me IS NULL OR coalesce((auth.jwt()->>'is_anonymous')::boolean, false)
       OR v_ref IS NULL OR v_ref !~ '^[a-z0-9_-]{1,32}$' THEN
        RETURN false;
    END IF;
    INSERT INTO public.referrals (user_id, ref, signed_up_at)
    SELECT u.id, v_ref, u.created_at FROM auth.users u
    WHERE u.id = v_me AND u.created_at > pg_catalog.now() - interval '1 hour'
    ON CONFLICT (user_id) DO NOTHING;
    RETURN FOUND;
END; $$;
REVOKE ALL ON FUNCTION public.referral_claim(text) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION public.referral_claim(text) TO authenticated;

CREATE OR REPLACE FUNCTION public.my_referral() RETURNS text
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    RETURN (SELECT r.ref FROM public.referrals r WHERE r.user_id = auth.uid());
END; $$;
REVOKE ALL ON FUNCTION public.my_referral() FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION public.my_referral() TO authenticated;

-- What Stripe's webhook writes to subscriptions moves the account on: 'trialing' is the free trial
-- started, and 'active' is the first payment after it taken (Stripe stays 'trialing' until then,
-- and a failed charge is 'past_due', not 'active')
CREATE OR REPLACE FUNCTION public.referral_progress() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
    IF NEW.status = 'trialing' THEN
        UPDATE public.referrals SET trial_started_at = coalesce(trial_started_at, pg_catalog.now())
        WHERE user_id = NEW.user_id AND trial_started_at IS NULL;
    ELSIF NEW.status = 'active' THEN
        UPDATE public.referrals SET trial_started_at = coalesce(trial_started_at, pg_catalog.now()),
                                    paid_at = coalesce(paid_at, pg_catalog.now())
        WHERE user_id = NEW.user_id AND paid_at IS NULL;
    END IF;
    RETURN NULL;
END; $$;
REVOKE ALL ON FUNCTION public.referral_progress() FROM PUBLIC, anon, authenticated;
DROP TRIGGER IF EXISTS referral_progress ON public.subscriptions;
CREATE TRIGGER referral_progress AFTER INSERT OR UPDATE OF status ON public.subscriptions
    FOR EACH ROW EXECUTE FUNCTION public.referral_progress();

-- The owner's report: what each creator is owed is paid_past_trial (the deal: e.g. £10 each);
-- still_paying shows who has since cancelled or been refunded
CREATE OR REPLACE VIEW public.creator_refs_report WITH (security_invoker = true) AS
SELECT r.ref,
       pg_catalog.count(*) FILTER (WHERE u.email_confirmed_at IS NOT NULL) AS sign_ups,
       pg_catalog.count(r.trial_started_at) AS trials_started,
       pg_catalog.count(r.paid_at) AS paid_past_trial,
       pg_catalog.count(*) FILTER (WHERE r.paid_at IS NOT NULL AND s.status = 'active') AS still_paying,
       pg_catalog.min(r.signed_up_at) AS first_sign_up,
       pg_catalog.max(r.signed_up_at) AS last_sign_up
FROM public.referrals r
JOIN auth.users u ON u.id = r.user_id
LEFT JOIN public.subscriptions s ON s.user_id = r.user_id
GROUP BY r.ref;
REVOKE ALL ON public.creator_refs_report FROM PUBLIC, anon, authenticated;

COMMIT;
NOTIFY pgrst, 'reload schema';
