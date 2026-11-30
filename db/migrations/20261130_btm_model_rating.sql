-- Repeatable. Applied 2026-11-30 to staging; production waiting.
-- Beat the Model's leaderboard gives The Model a rating (owner, 2026-11-30: "Give The Model a
-- 'Rating'"): worked out by the same formula and averages as the players' and the bots'
-- (btm_rating, btm_board_avg), from everything it played in the season or round, and shown in its
-- row at the top of the table; it still takes no place. btm_board is as in 20261130_btm_bots.sql
-- apart from the 'model' entry, which gains the rating as its seventh item. Reads: the averages
-- (btm_board_avg) once more per board open, a few small cached aggregates. Also in db/schema.sql.
BEGIN;

CREATE OR REPLACE FUNCTION public.btm_board(p_round integer DEFAULT NULL) RETURNS jsonb
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    v_me uuid := auth.uid();
    v_season smallint := public.btm_season_of(pg_catalog.now());
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF v_me IS NULL OR coalesce((auth.jwt()->>'is_anonymous')::boolean, false) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Sign in to play');
    END IF;
    RETURN (
        WITH named AS (
            SELECT r.*, p.display_name,
                   pg_catalog.rank() OVER (ORDER BY r.rating DESC, r.xi_correct DESC, r.results DESC) AS pos
            FROM public.btm_board_rows(v_season, p_round) r JOIN public.btm_players p ON p.user_id = r.user_id),
        mxi AS (
            SELECT coalesce(pg_catalog.sum(b.points), 0)::integer AS correct, pg_catalog.count(*)::integer AS played,
                   pg_catalog.count(DISTINCT b.team_id)::integer AS teams
            FROM public.btm_xi_model b WHERE b.scored AND b.season = v_season AND (p_round IS NULL OR b.round = p_round)),
        msc AS (
            SELECT pg_catalog.count(*) FILTER (WHERE b.points = 3)::integer AS exact,
                   pg_catalog.count(*) FILTER (WHERE b.points >= 1)::integer AS results,
                   pg_catalog.count(b.points)::integer AS played
            FROM public.btm_model b WHERE b.season = v_season AND (p_round IS NULL OR b.round = p_round)),
        bots AS (
            SELECT bt.name, bt.line, t.*
            FROM public.btm_bots bt JOIN (
                SELECT s.bot, s.exact, s.results, s.played, s.model_exact, s.model_results, s.xi_correct, s.xi_played, s.xi_model, s.teams
                FROM public.btm_bot_seasons s WHERE p_round IS NULL AND s.season = v_season
                UNION ALL
                SELECT s.bot, s.exact, s.results, s.played, s.model_exact, s.model_results, s.xi_correct, s.xi_played, s.xi_model, s.teams
                FROM public.btm_bot_rounds s WHERE p_round IS NOT NULL AND s.season = v_season AND s.round = p_round) t
              ON t.bot = bt.bot)
        SELECT pg_catalog.jsonb_build_object('ok', true, 'season', v_season, 'round', p_round,
            'players', (SELECT pg_catalog.count(*) FROM named),
            -- [position, name, rating, starters right, XIs, the model's starters on them, exact,
            --  right results, score picks, the model's exact, the model's results, teams, is it me]
            'top', coalesce((SELECT pg_catalog.jsonb_agg(pg_catalog.jsonb_build_array(n.pos, n.display_name, n.rating,
                        n.xi_correct, n.xi_played, n.xi_model, n.exact, n.results, n.played, n.model_exact,
                        n.model_results, n.teams, n.user_id = v_me) ORDER BY n.pos, n.display_name)
                    FROM (SELECT * FROM named ORDER BY pos, display_name LIMIT 50) n), '[]'::jsonb),
            'me', (SELECT pg_catalog.jsonb_build_array(n.pos, n.display_name, n.rating, n.xi_correct, n.xi_played,
                        n.xi_model, n.exact, n.results, n.played, n.model_exact, n.model_results, n.teams, true)
                   FROM named n WHERE n.user_id = v_me),
            -- [starters right, XIs, exact, right results, matches, teams, rating]: the model is rated by
            -- the same formula and averages as everyone, and takes no place
            'model', (SELECT pg_catalog.jsonb_build_array(x.correct, x.played, s.exact, s.results, s.played, x.teams,
                          public.btm_rating(x.correct, x.played, s.results, s.exact, s.played, x.teams, a.px, a.pr, a.pe))
                      FROM mxi x, msc s, public.btm_board_avg(v_season, p_round) a),
            -- [name, line, rating, starters right, XIs, the model's starters on them, exact, right
            --  results, matches, the model's exact, the model's results, teams]: rated as players are
            'bots', coalesce((SELECT pg_catalog.jsonb_agg(pg_catalog.jsonb_build_array(b.name, b.line,
                        public.btm_rating(b.xi_correct, b.xi_played, b.results, b.exact, b.played, pg_catalog.cardinality(b.teams), a.px, a.pr, a.pe),
                        b.xi_correct, b.xi_played, b.xi_model, b.exact, b.results, b.played, b.model_exact, b.model_results,
                        pg_catalog.cardinality(b.teams)) ORDER BY b.name)
                    FROM bots b CROSS JOIN public.btm_board_avg(v_season, p_round) a), '[]'::jsonb)));
END; $$;

REVOKE ALL ON FUNCTION public.btm_board(integer) FROM PUBLIC;
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        REVOKE ALL ON FUNCTION public.btm_board(integer) FROM anon;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        GRANT EXECUTE ON FUNCTION public.btm_board(integer) TO authenticated;
    END IF;
END; $$;

COMMIT;
