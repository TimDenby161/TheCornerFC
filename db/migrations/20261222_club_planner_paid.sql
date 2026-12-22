-- Repeatable. Applied to staging and production 2026-12-22. Club Planner: saving a plan is for subscribers (owner, 2026-12-22). Viewing the
-- squad, its contracts and wages stays free; a plan already saved can still be read back.
BEGIN;

CREATE OR REPLACE FUNCTION public.club_plan_save(p_club integer, p_plan jsonb, p_previous uuid, p_revision uuid)
RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    me uuid := auth.uid();
    prior public.club_plans%ROWTYPE;
BEGIN
    IF me IS NULL OR coalesce((auth.jwt()->>'is_anonymous')::boolean, false) THEN
        RAISE EXCEPTION 'Sign in first';
    END IF;
    -- Planning is for subscribers (owner, 2026-12-22): the squad view stays free
    IF NOT site.entitled() THEN
        RAISE EXCEPTION 'Subscribers only';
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

REVOKE ALL ON FUNCTION public.club_plan_save(integer,jsonb,uuid,uuid) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION public.club_plan_save(integer,jsonb,uuid,uuid) TO authenticated;
COMMIT;
NOTIFY pgrst, 'reload schema';
