-- Repeatable. NOT YET APPLIED (write the date here once it has been).
-- Fantasy points and the Transfer planner without an account (owner's decision 2026-12-23): the
-- 'fpl_predictions' document (each Premier League player's expected points) may now be read by a
-- signed-out visitor too, through the site's public key. It replaces the check in
-- 20261123_fantasy_points_public.sql, which let only signed-in accounts read it. Nothing else is
-- opened: the owner's team, the lock-ins and the Fantasy EFL predictions stay behind fpl_owner_data,
-- and the table (fpl_owner_docs) itself still can't be read by either role.
--
--   fantasy_points_stamp()   {ok, updated_at}. About 100 bytes: the site asks it at most once a
--                            minute for every signed-out visitor together, and per signed-in one.
--   fantasy_points_doc()     {ok, updated_at, doc}. About 1 MB: the site keeps one copy for
--                            everyone, asked for once a night after the export, and after a restart.
--
-- No table changes, nothing stored. Also in db/schema.sql.
BEGIN;

CREATE OR REPLACE FUNCTION public.fantasy_points_stamp() RETURNS jsonb
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    RETURN pg_catalog.jsonb_build_object('ok', true,
        'updated_at', (SELECT d.updated_at FROM public.fpl_owner_docs d WHERE d.name = 'fpl_predictions'));
END; $$;

CREATE OR REPLACE FUNCTION public.fantasy_points_doc() RETURNS jsonb
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    RETURN coalesce((SELECT pg_catalog.jsonb_build_object('ok', true, 'updated_at', d.updated_at, 'doc', d.doc)
                     FROM public.fpl_owner_docs d WHERE d.name = 'fpl_predictions'),
                    pg_catalog.jsonb_build_object('ok', true, 'updated_at', null, 'doc', null));
END; $$;

REVOKE ALL ON FUNCTION public.fantasy_points_stamp() FROM PUBLIC;
REVOKE ALL ON FUNCTION public.fantasy_points_doc() FROM PUBLIC;
DO $$
DECLARE r text;
BEGIN
    FOREACH r IN ARRAY ARRAY['anon', 'authenticated'] LOOP
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
            EXECUTE pg_catalog.format('GRANT EXECUTE ON FUNCTION public.fantasy_points_stamp() TO %I', r);
            EXECUTE pg_catalog.format('GRANT EXECUTE ON FUNCTION public.fantasy_points_doc() TO %I', r);
        END IF;
    END LOOP;
END; $$;

COMMIT;
NOTIFY pgrst, 'reload schema';
