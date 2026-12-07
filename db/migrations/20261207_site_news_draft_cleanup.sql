-- Repeatable. Applied 2026-12-07.
-- Clears away the first draft of 20261207_site_news.sql (T-127), applied by mistake on 2026-12-07 before
-- its review's fixes: the table email_news (renamed email_site_news), its three functions
-- email_news_get/set/stop (renamed email_site_news_*) and the index email_site_news_sends_sent_at
-- (renamed email_site_news_sends_day_idx). Run this, then 20261207_site_news.sql again.
--
-- Nothing on the site or in the jobs uses the draft's names, so its table is empty; this refuses to
-- run if it isn't. Changes nothing where the draft was never applied. Not copied into db/schema.sql,
-- which holds the final shape only (20261207_site_news.sql).
BEGIN;

DO $$ BEGIN
    IF pg_catalog.to_regclass('public.email_news') IS NOT NULL
       AND EXISTS (SELECT 1 FROM public.email_news) THEN
        RAISE EXCEPTION 'public.email_news has rows: stop and ask before dropping it';
    END IF;
END; $$;

DROP FUNCTION IF EXISTS public.email_news_get();
DROP FUNCTION IF EXISTS public.email_news_set(boolean);
DROP FUNCTION IF EXISTS public.email_news_stop(uuid);
DROP TABLE IF EXISTS public.email_news;
DROP INDEX IF EXISTS public.email_site_news_sends_sent_at;

COMMIT;
