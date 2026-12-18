-- Repeatable. Verified on staging and production 2026-12-18. One private plan per account and club.
BEGIN;

CREATE TABLE IF NOT EXISTS public.club_plans (
    user_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    club_id integer NOT NULL CHECK (club_id > 0),
    plan jsonb NOT NULL CHECK (jsonb_typeof(plan) = 'object' AND octet_length(plan::text) <= 49152),
    revision uuid NOT NULL,
    changed_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, club_id)
);
ALTER TABLE public.club_plans ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.club_plans FROM PUBLIC, anon, authenticated;

-- Without a club, return just the saved club IDs, most recently changed first.
CREATE OR REPLACE FUNCTION public.club_plan_get(p_club integer DEFAULT NULL) RETURNS jsonb
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    me uuid := auth.uid();
BEGIN
    IF me IS NULL OR coalesce((auth.jwt()->>'is_anonymous')::boolean, false) THEN
        RAISE EXCEPTION 'Sign in first';
    END IF;
    IF p_club IS NULL THEN
        RETURN (SELECT coalesce(jsonb_agg(club_id ORDER BY changed_at DESC), '[]'::jsonb)
                FROM public.club_plans WHERE user_id = me AND plan <> '{}'::jsonb);
    END IF;
    RETURN coalesce((SELECT jsonb_build_object('plan', plan, 'revision', revision)
                     FROM public.club_plans WHERE user_id = me AND club_id = p_club),
                    '{"plan":{},"revision":null}'::jsonb);
END; $$;

-- Compare revisions so an old browser tab can't overwrite a newer edit. Repeating
-- the same request after a network failure is safe. Reset keeps just an empty plan.
CREATE OR REPLACE FUNCTION public.club_plan_save(p_club integer, p_plan jsonb, p_previous uuid, p_revision uuid)
RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    me uuid := auth.uid();
    prior public.club_plans%ROWTYPE;
BEGIN
    IF me IS NULL OR coalesce((auth.jwt()->>'is_anonymous')::boolean, false) THEN
        RAISE EXCEPTION 'Sign in first';
    END IF;
    PERFORM pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtext(me::text));
    SELECT * INTO prior FROM public.club_plans WHERE user_id = me AND club_id = p_club;
    IF FOUND THEN
        IF prior.revision = p_revision THEN RETURN prior.plan = p_plan; END IF;
        IF prior.revision IS DISTINCT FROM p_previous THEN RETURN false; END IF;
        UPDATE public.club_plans SET plan = p_plan, revision = p_revision, changed_at = now()
            WHERE user_id = me AND club_id = p_club;
    ELSE
        IF p_previous IS NOT NULL OR (SELECT count(*) FROM public.club_plans WHERE user_id = me) >= 500 THEN
            RETURN false;
        END IF;
        INSERT INTO public.club_plans(user_id, club_id, plan, revision) VALUES (me, p_club, p_plan, p_revision);
    END IF;
    RETURN true;
END; $$;

REVOKE ALL ON FUNCTION public.club_plan_get(integer), public.club_plan_save(integer,jsonb,uuid,uuid) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION public.club_plan_get(integer), public.club_plan_save(integer,jsonb,uuid,uuid) TO authenticated;
COMMIT;
NOTIFY pgrst, 'reload schema';
