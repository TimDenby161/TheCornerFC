-- Repeatable. Applied 2026-11-30 to staging; production waiting.
-- Beat the Model's leaderboard: the average a rating is pulled toward leans on the model while few
-- people have played (owner's yes 2026-11-30). Until now it was the players' own average, so with one
-- player it was that player's own figures: a single wrong pick pulled them toward 0%. Now each of the
-- three averages (starters, results, exact scores) is the players' figures blended with the model's
-- in the same season or round, the model counting as 10 XIs (110 starters) and 50 score picks: it
-- decides the average at first and fades as players make more picks. Without the model's figures
-- either, the starting figures stay 0.70, 0.50 and 0.10. Only btm_board_avg changes (same
-- signature), so the players' and the bots' ratings both follow; nothing is stored differently.
-- Reads: the model's frozen rows for the season or round (about 760 and 380 a season), each time a
-- player opens the board. Also in db/schema.sql.
BEGIN;

CREATE OR REPLACE FUNCTION public.btm_board_avg(p_season smallint, p_round integer)
RETURNS TABLE (px numeric, pr numeric, pe numeric) LANGUAGE sql STABLE SET search_path = '' AS $$
    WITH xi AS (
        SELECT t.correct, t.played FROM public.btm_xi_seasons t WHERE p_round IS NULL AND t.season = p_season
        UNION ALL
        SELECT t.correct, t.played FROM public.btm_xi_rounds t
        WHERE p_round IS NOT NULL AND t.season = p_season AND t.round = p_round),
    sc AS (
        SELECT t.exact, t.results, t.played FROM public.btm_seasons t WHERE p_round IS NULL AND t.season = p_season
        UNION ALL
        SELECT t.exact, t.results, t.played FROM public.btm_rounds t
        WHERE p_round IS NOT NULL AND t.season = p_season AND t.round = p_round),
    -- the model's own accuracy in the same season or round, or the starting figures without it
    m AS (
        SELECT coalesce((SELECT pg_catalog.sum(b.points)::numeric / NULLIF(11 * pg_catalog.count(*), 0)
                         FROM public.btm_xi_model b WHERE b.scored AND b.season = p_season AND (p_round IS NULL OR b.round = p_round)), 0.70) AS mx,
               coalesce((SELECT pg_catalog.count(*) FILTER (WHERE b.points >= 1)::numeric / NULLIF(pg_catalog.count(b.points), 0)
                         FROM public.btm_model b WHERE b.season = p_season AND (p_round IS NULL OR b.round = p_round)), 0.50) AS mr,
               coalesce((SELECT pg_catalog.count(*) FILTER (WHERE b.points = 3)::numeric / NULLIF(pg_catalog.count(b.points), 0)
                         FROM public.btm_model b WHERE b.season = p_season AND (p_round IS NULL OR b.round = p_round)), 0.10) AS me)
    -- the players' figures with the model's counted as 10 XIs and 50 score picks
    SELECT (coalesce((SELECT pg_catalog.sum(x.correct) FROM xi x), 0) + 110 * m.mx)
             / (11 * coalesce((SELECT pg_catalog.sum(x.played) FROM xi x), 0) + 110),
           (coalesce((SELECT pg_catalog.sum(s.results) FROM sc s), 0) + 50 * m.mr)
             / (coalesce((SELECT pg_catalog.sum(s.played) FROM sc s), 0) + 50),
           (coalesce((SELECT pg_catalog.sum(s.exact) FROM sc s), 0) + 50 * m.me)
             / (coalesce((SELECT pg_catalog.sum(s.played) FROM sc s), 0) + 50)
    FROM m;
$$;

DO $$ DECLARE r text; BEGIN
    FOREACH r IN ARRAY ARRAY['anon', 'authenticated', 'service_role'] LOOP
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
            EXECUTE format('REVOKE ALL ON FUNCTION public.btm_board_avg(smallint, integer) FROM %I', r);
        END IF;
    END LOOP;
END; $$;
REVOKE ALL ON FUNCTION public.btm_board_avg(smallint, integer) FROM PUBLIC;

COMMIT;
