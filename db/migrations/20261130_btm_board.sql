-- Repeatable. Applied 2026-11-30 to staging; production waiting.
-- Beat the Model's one leaderboard (owner's decisions 2026-11-30): the most accurate guesser, not the
-- one who guesses most. It replaces the separate scores and line-ups tables on the page.
--
-- Shown for the season or a round, for each player and for the model on the same picks:
-- correct starters out of 11 a XI, exact scores and right results out of the matches picked. The
-- ranking is a rating out of 100:
--   - three accuracies: starters (correct / 11 a XI), results (right results / picks), exact scores
--     (exact / picks), each pulled toward everyone's average while there are few picks: as if the
--     player also had 3 average XIs (33 starters) and 10 average score picks. One lucky guess can't
--     top the table; more accurate picks bring a player's own accuracy through. A part never played
--     counts as average.
--   - the rating is their mean x 100, times a variety bonus: +1% for each different team a player
--     has picked an XI for, after the first, up to +10%.
--   - quantity alone never adds: more picks only make the accuracy more the player's own.
-- Ties are split by correct starters, then right results.
--
-- For the totals this adds: btm_rounds and btm_seasons get the model's exact scores and right
-- results on the matches each player picked (model_exact, model_results); btm_xi_rounds and
-- btm_xi_seasons get the teams each player picked an XI for (teams). Both are filled in for what is
-- already scored (worked out again from the picks, so running this twice gives the same), and
-- btm_score() and btm_xi_score() now add them as they score.
--
--   btm_board_rows(p_season, p_round)  every player's figures and rating (no names): for the board
--                                     and the round email (thecornerfc/pipeline/round_email.py).
--                                     Not callable by any API role.
--   btm_board(p_round)                the board for a signed-in player: the top 50 with a display
--                                     name, the caller's own row, and the model's row. p_round null:
--                                     the season.
-- Size: two integers and a short array a row of the totals. Reads: the season's totals (one row a
-- player) and the model's frozen rows, each time a player opens the board. Also in db/schema.sql.
BEGIN;

ALTER TABLE public.btm_rounds ADD COLUMN IF NOT EXISTS model_exact integer NOT NULL DEFAULT 0;
ALTER TABLE public.btm_rounds ADD COLUMN IF NOT EXISTS model_results integer NOT NULL DEFAULT 0;
ALTER TABLE public.btm_seasons ADD COLUMN IF NOT EXISTS model_exact integer NOT NULL DEFAULT 0;
ALTER TABLE public.btm_seasons ADD COLUMN IF NOT EXISTS model_results integer NOT NULL DEFAULT 0;
ALTER TABLE public.btm_xi_rounds ADD COLUMN IF NOT EXISTS teams integer[] NOT NULL DEFAULT '{}';
ALTER TABLE public.btm_xi_seasons ADD COLUMN IF NOT EXISTS teams integer[] NOT NULL DEFAULT '{}';

-- Fill in what is already scored, worked out from the picks (the same however often it runs)
UPDATE public.btm_rounds t SET model_exact = x.e, model_results = x.r
FROM (SELECT k.user_id, b.season, b.round, pg_catalog.count(*) FILTER (WHERE b.points = 3)::integer AS e,
             pg_catalog.count(*) FILTER (WHERE b.points >= 1)::integer AS r
      FROM public.btm_picks k JOIN public.btm_model b ON b.fixture_id = k.fixture_id
      WHERE k.points IS NOT NULL AND b.points IS NOT NULL GROUP BY 1, 2, 3) x
WHERE t.user_id = x.user_id AND t.season = x.season AND t.round = x.round;
UPDATE public.btm_seasons t SET model_exact = x.e, model_results = x.r
FROM (SELECT r.user_id, r.season, pg_catalog.sum(r.model_exact)::integer AS e, pg_catalog.sum(r.model_results)::integer AS r
      FROM public.btm_rounds r GROUP BY 1, 2) x
WHERE t.user_id = x.user_id AND t.season = x.season;
UPDATE public.btm_xi_rounds t SET teams = x.teams
FROM (SELECT k.user_id, b.season, b.round, pg_catalog.array_agg(DISTINCT k.team_id ORDER BY k.team_id) AS teams
      FROM public.btm_xi_picks k JOIN public.btm_xi_model b ON b.fixture_id = k.fixture_id AND b.team_id = k.team_id
      WHERE b.scored GROUP BY 1, 2, 3) x
WHERE t.user_id = x.user_id AND t.season = x.season AND t.round = x.round;
UPDATE public.btm_xi_seasons t SET teams = x.teams
FROM (SELECT k.user_id, b.season, pg_catalog.array_agg(DISTINCT k.team_id ORDER BY k.team_id) AS teams
      FROM public.btm_xi_picks k JOIN public.btm_xi_model b ON b.fixture_id = k.fixture_id AND b.team_id = k.team_id
      WHERE b.scored GROUP BY 1, 2) x
WHERE t.user_id = x.user_id AND t.season = x.season;

-- Two sets of team ids as one, each once, in order
CREATE OR REPLACE FUNCTION public.btm_team_union(p_a integer[], p_b integer[]) RETURNS integer[]
LANGUAGE sql IMMUTABLE SET search_path = '' AS $$
    SELECT coalesce(pg_catalog.array_agg(DISTINCT x ORDER BY x), '{}'::integer[])
    FROM pg_catalog.unnest(coalesce(p_a, '{}'::integer[]) || coalesce(p_b, '{}'::integer[])) x;
$$;

-- The score game's scoring (as in 20261123_beat_the_model.sql), now also adding the model's exact
-- scores and right results on the matches each player picked
CREATE OR REPLACE FUNCTION public.btm_score() RETURNS integer
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    marked integer := 0;
BEGIN
    -- 1. Freeze the model's score of each Premier League match that has kicked off
    INSERT INTO public.btm_model (fixture_id, season, round, home, away)
    SELECT m.fixture_id, public.btm_season_of(m.kickoff),
           pg_catalog.substring(m.data->>3, '(\d+)\s*$')::smallint,
           pg_catalog.split_part(m.data->>16, '-', 1)::smallint,
           pg_catalog.split_part(m.data->>16, '-', 2)::smallint
    FROM site.matches m
    WHERE m.league_id = 39 AND m.kickoff <= pg_catalog.now() AND m.kickoff > pg_catalog.now() - interval '30 days'
      AND pg_catalog.substring(m.data->>3, '(\d+)\s*$') IS NOT NULL
      AND (m.data->>16) ~ '^\d+-\d+$'
    ON CONFLICT (fixture_id) DO NOTHING;

    -- 2. Mark the model's points for finished matches
    UPDATE public.btm_model b
    SET points = public.btm_points(b.home, b.away, (m.data->>7)::integer, (m.data->>8)::integer)
    FROM site.matches m
    WHERE b.points IS NULL AND m.fixture_id = b.fixture_id AND m.status IN ('FT', 'AET', 'PEN')
      AND (m.data->>7) IS NOT NULL AND (m.data->>8) IS NOT NULL;

    -- 3. Mark the players' picks for finished matches and add them, and the model's on the same
    -- matches, to the round and season
    WITH scored AS (
        UPDATE public.btm_picks k
        SET points = public.btm_points(k.home, k.away, (m.data->>7)::integer, (m.data->>8)::integer)
        FROM site.matches m
        WHERE k.points IS NULL AND m.fixture_id = k.fixture_id AND m.status IN ('FT', 'AET', 'PEN')
          AND (m.data->>7) IS NOT NULL AND (m.data->>8) IS NOT NULL
          AND pg_catalog.substring(m.data->>3, '(\d+)\s*$') IS NOT NULL
        RETURNING k.user_id, k.fixture_id, k.points, public.btm_season_of(m.kickoff) AS season,
                  pg_catalog.substring(m.data->>3, '(\d+)\s*$')::smallint AS round),
    by_round AS (
        SELECT s.season, s.round, s.user_id, pg_catalog.sum(s.points)::integer AS points,
               pg_catalog.count(*) FILTER (WHERE s.points = 3)::integer AS exact,
               pg_catalog.count(*) FILTER (WHERE s.points >= 1)::integer AS results,
               pg_catalog.count(*)::integer AS played,
               pg_catalog.count(*) FILTER (WHERE b.points = 3)::integer AS model_exact,
               pg_catalog.count(*) FILTER (WHERE b.points >= 1)::integer AS model_results
        FROM scored s LEFT JOIN public.btm_model b ON b.fixture_id = s.fixture_id
        GROUP BY 1, 2, 3),
    rounds AS (
        INSERT INTO public.btm_rounds AS t (season, round, user_id, points, exact, results, played, model_exact, model_results)
        SELECT * FROM by_round
        ON CONFLICT (season, round, user_id) DO UPDATE SET points = t.points + EXCLUDED.points,
            exact = t.exact + EXCLUDED.exact, results = t.results + EXCLUDED.results, played = t.played + EXCLUDED.played,
            model_exact = t.model_exact + EXCLUDED.model_exact, model_results = t.model_results + EXCLUDED.model_results
        RETURNING 1),
    seasons AS (
        INSERT INTO public.btm_seasons AS t (season, user_id, points, exact, results, played, model_exact, model_results)
        SELECT r.season, r.user_id, pg_catalog.sum(r.points), pg_catalog.sum(r.exact), pg_catalog.sum(r.results),
               pg_catalog.sum(r.played), pg_catalog.sum(r.model_exact), pg_catalog.sum(r.model_results)
        FROM by_round r GROUP BY 1, 2
        ON CONFLICT (season, user_id) DO UPDATE SET points = t.points + EXCLUDED.points,
            exact = t.exact + EXCLUDED.exact, results = t.results + EXCLUDED.results, played = t.played + EXCLUDED.played,
            model_exact = t.model_exact + EXCLUDED.model_exact, model_results = t.model_results + EXCLUDED.model_results
        RETURNING 1)
    -- (rounds and seasons run whether read or not: data-changing WITH parts always do)
    SELECT pg_catalog.count(*)::integer INTO marked FROM scored;
    RETURN marked;
END; $$;

-- The line-ups' scoring (as in 20261130_btm_lineups.sql), now also adding the teams picked
CREATE OR REPLACE FUNCTION public.btm_xi_score() RETURNS integer
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    added integer := 0;
BEGIN
    -- 1. Freeze the model's XI of each Premier League team whose picks have closed
    INSERT INTO public.btm_xi_model (fixture_id, team_id, season, round, players)
    SELECT x.fixture_id, x.team_id, x.season, x.round, x.players FROM (
        SELECT m.fixture_id, t.team_id, public.btm_season_of(m.kickoff) AS season,
               pg_catalog.substring(m.data->>3, '(\d+)\s*$')::smallint AS round,
               public.btm_xi_model_now(m.fixture_id, t.team_id, public.btm_xi_close(m.kickoff)) AS players
        FROM site.matches m CROSS JOIN LATERAL (VALUES (m.home_id), (m.away_id)) t(team_id)
        WHERE m.league_id = 39 AND public.btm_xi_close(m.kickoff) <= pg_catalog.now()
          AND m.kickoff > pg_catalog.now() - interval '30 days'
          AND (m.status IS NULL OR m.status NOT IN ('PST', 'TBD', 'CANC', 'ABD', 'AWD', 'WO'))
          AND pg_catalog.substring(m.data->>3, '(\d+)\s*$') IS NOT NULL
          AND NOT EXISTS (SELECT 1 FROM public.btm_xi_model b WHERE b.fixture_id = m.fixture_id AND b.team_id = t.team_id)) x
    WHERE x.players IS NOT NULL
    ON CONFLICT (fixture_id, team_id) DO NOTHING;

    -- 2. Score each frozen team of a finished match and add its picks to the round and season:
    -- one statement, so a rerun finds nothing new
    WITH ready AS (
        SELECT b.fixture_id, b.team_id, public.btm_xi_started(b.fixture_id, b.team_id) AS ids
        FROM public.btm_xi_model b JOIN site.matches m ON m.fixture_id = b.fixture_id
        WHERE NOT b.scored AND m.status IN ('FT', 'AET', 'PEN')),
    marked AS (
        UPDATE public.btm_xi_model b
        SET started = r.ids, points = public.btm_xi_hits(b.players, r.ids), scored = true
        FROM ready r
        WHERE b.fixture_id = r.fixture_id AND b.team_id = r.team_id AND NOT b.scored AND r.ids IS NOT NULL
        RETURNING b.fixture_id, b.team_id, b.season, b.round, b.started, b.points),
    picks AS (
        SELECT k.user_id, f.season, f.round, f.team_id, public.btm_xi_hits(k.players, f.started) AS correct, f.points AS model
        FROM marked f JOIN public.btm_xi_picks k ON k.fixture_id = f.fixture_id AND k.team_id = f.team_id),
    by_round AS (
        SELECT p.season, p.round, p.user_id, pg_catalog.sum(p.correct - p.model)::integer AS margin,
               pg_catalog.sum(p.correct)::integer AS correct, pg_catalog.sum(p.model)::integer AS model,
               pg_catalog.count(*)::integer AS played,
               pg_catalog.array_agg(DISTINCT p.team_id ORDER BY p.team_id) AS teams
        FROM picks p GROUP BY 1, 2, 3),
    rounds AS (
        INSERT INTO public.btm_xi_rounds AS t (season, round, user_id, margin, correct, model, played, teams)
        SELECT * FROM by_round
        ON CONFLICT (season, round, user_id) DO UPDATE SET margin = t.margin + EXCLUDED.margin,
            correct = t.correct + EXCLUDED.correct, model = t.model + EXCLUDED.model, played = t.played + EXCLUDED.played,
            teams = public.btm_team_union(t.teams, EXCLUDED.teams)
        RETURNING 1),
    seasons AS (
        INSERT INTO public.btm_xi_seasons AS t (season, user_id, margin, correct, model, played, teams)
        SELECT r.season, r.user_id, pg_catalog.sum(r.margin), pg_catalog.sum(r.correct), pg_catalog.sum(r.model),
               pg_catalog.sum(r.played),
               (SELECT coalesce(pg_catalog.array_agg(DISTINCT x ORDER BY x), '{}'::integer[])
                FROM by_round b2, pg_catalog.unnest(b2.teams) x WHERE b2.season = r.season AND b2.user_id = r.user_id)
        FROM by_round r GROUP BY 1, 2
        ON CONFLICT (season, user_id) DO UPDATE SET margin = t.margin + EXCLUDED.margin,
            correct = t.correct + EXCLUDED.correct, model = t.model + EXCLUDED.model, played = t.played + EXCLUDED.played,
            teams = public.btm_team_union(t.teams, EXCLUDED.teams)
        RETURNING 1)
    -- (rounds and seasons run whether read or not: data-changing WITH parts always do)
    SELECT pg_catalog.count(*)::integer INTO added FROM marked;
    RETURN added;
END; $$;

-- Every player's figures and rating for a season (p_round null) or one round. The averages the
-- accuracies are pulled toward are everyone's in the same season or round (the model's starting
-- figures before anyone has played).
CREATE OR REPLACE FUNCTION public.btm_board_rows(p_season smallint, p_round integer)
RETURNS TABLE (user_id uuid, rating numeric, xi_correct integer, xi_played integer, xi_model integer,
               exact integer, results integer, played integer, model_exact integer, model_results integer, teams integer)
LANGUAGE sql STABLE SET search_path = '' AS $$
    WITH xi AS (
        SELECT t.user_id, t.correct, t.model, t.played, t.teams FROM public.btm_xi_seasons t
        WHERE p_round IS NULL AND t.season = p_season
        UNION ALL
        SELECT t.user_id, t.correct, t.model, t.played, t.teams FROM public.btm_xi_rounds t
        WHERE p_round IS NOT NULL AND t.season = p_season AND t.round = p_round),
    sc AS (
        SELECT t.user_id, t.exact, t.results, t.played, t.model_exact, t.model_results FROM public.btm_seasons t
        WHERE p_round IS NULL AND t.season = p_season
        UNION ALL
        SELECT t.user_id, t.exact, t.results, t.played, t.model_exact, t.model_results FROM public.btm_rounds t
        WHERE p_round IS NOT NULL AND t.season = p_season AND t.round = p_round),
    avg AS (
        SELECT coalesce((SELECT pg_catalog.sum(x.correct)::numeric / NULLIF(11 * pg_catalog.sum(x.played), 0) FROM xi x), 0.70) AS px,
               coalesce((SELECT pg_catalog.sum(s.results)::numeric / NULLIF(pg_catalog.sum(s.played), 0) FROM sc s), 0.50) AS pr,
               coalesce((SELECT pg_catalog.sum(s.exact)::numeric / NULLIF(pg_catalog.sum(s.played), 0) FROM sc s), 0.10) AS pe),
    who AS (SELECT x.user_id FROM xi x UNION SELECT s.user_id FROM sc s)
    SELECT w.user_id,
           pg_catalog.round(100 * (
               (coalesce(x.correct, 0) + 33 * a.px) / (11 * coalesce(x.played, 0) + 33)
             + (coalesce(s.results, 0) + 10 * a.pr) / (coalesce(s.played, 0) + 10)
             + (coalesce(s.exact, 0) + 10 * a.pe) / (coalesce(s.played, 0) + 10)) / 3
             * (1 + LEAST(0.10, 0.01 * GREATEST(coalesce(pg_catalog.cardinality(x.teams), 0) - 1, 0))), 1),
           coalesce(x.correct, 0), coalesce(x.played, 0), coalesce(x.model, 0),
           coalesce(s.exact, 0), coalesce(s.results, 0), coalesce(s.played, 0),
           coalesce(s.model_exact, 0), coalesce(s.model_results, 0),
           coalesce(pg_catalog.cardinality(x.teams), 0)
    FROM who w CROSS JOIN avg a
    LEFT JOIN xi x ON x.user_id = w.user_id
    LEFT JOIN sc s ON s.user_id = w.user_id;
$$;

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
        -- the model on everything it played: every scored XI and every marked match
        mxi AS (
            SELECT coalesce(pg_catalog.sum(b.points), 0)::integer AS correct, pg_catalog.count(*)::integer AS played,
                   pg_catalog.count(DISTINCT b.team_id)::integer AS teams
            FROM public.btm_xi_model b WHERE b.scored AND b.season = v_season AND (p_round IS NULL OR b.round = p_round)),
        msc AS (
            SELECT pg_catalog.count(*) FILTER (WHERE b.points = 3)::integer AS exact,
                   pg_catalog.count(*) FILTER (WHERE b.points >= 1)::integer AS results,
                   pg_catalog.count(b.points)::integer AS played
            FROM public.btm_model b WHERE b.season = v_season AND (p_round IS NULL OR b.round = p_round))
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
            -- [starters right, XIs, exact, right results, matches, teams]
            'model', (SELECT pg_catalog.jsonb_build_array(x.correct, x.played, s.exact, s.results, s.played, x.teams)
                      FROM mxi x, msc s)));
END; $$;

-- Shut to the public key, signed-in callers and the service key, apart from btm_board for players
DO $$ DECLARE r text; BEGIN
    FOREACH r IN ARRAY ARRAY['anon', 'authenticated', 'service_role'] LOOP
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
            EXECUTE format('REVOKE ALL ON FUNCTION public.btm_board_rows(smallint, integer), public.btm_team_union(integer[], integer[]) FROM %I', r);
            EXECUTE format('REVOKE ALL ON FUNCTION public.btm_score(), public.btm_xi_score() FROM %I', r);
        END IF;
    END LOOP;
END; $$;
REVOKE ALL ON FUNCTION public.btm_board_rows(smallint, integer) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_team_union(integer[], integer[]) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_score() FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_xi_score() FROM PUBLIC;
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
