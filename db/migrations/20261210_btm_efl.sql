-- Repeatable. Applied 2026-12-10 to staging and production.
-- Beat the Model in the Championship, League One and League Two (T-136, owner's request
-- 2026-12-10: "now add the Championship to the game, League One and League Two!"). Scores and
-- line-ups are played in all four leagues (39 Premier League, 40 Championship, 41 League One, 42
-- League Two), each with its own rounds, and one leaderboard covers them all. A player needn't
-- play every league or match: the rating is accuracy only, with a bonus for breadth (owner,
-- 2026-12-10: "accuracy over a greater number of leagues and teams will get a higher score"):
-- +1% for each different team picked an XI for after the first (up to +10%, as before) and +2% for
-- each league played after the first (up to +6%). The three leagues count from 12 December 2026,
-- their first weekend in the game: nothing earlier is filled in, so the model is never scored on an
-- XI it could only have known afterwards.
--
-- Every round table gains comp (the league, 39 for what is there now) in its key, since round 15
-- of the Championship is not round 15 of the Premier League; the frozen model rows gain it too.
-- The season tables are unchanged: a season adds every league together. The functions the site
-- calls take p_comp, defaulting to 39, so today's site keeps working until the new page is
-- deployed; btm_board_rows(smallint, integer) stays as the Premier League's for the emails.
-- Size: about 1,650 more matches a season (≈1,650 model rows, ≈3,300 frozen XIs, a few thousand
-- round rows): well under 1 MB. No new data is fetched: the three leagues' matches, predictions,
-- squads and predicted XIs are already kept. Also in db/schema.sql.
BEGIN;

-- 1. The league in every round table and the frozen model rows -------------------------------------
ALTER TABLE public.btm_model ADD COLUMN IF NOT EXISTS comp smallint NOT NULL DEFAULT 39;
ALTER TABLE public.btm_xi_model ADD COLUMN IF NOT EXISTS comp smallint NOT NULL DEFAULT 39;
ALTER TABLE public.btm_rounds ADD COLUMN IF NOT EXISTS comp smallint NOT NULL DEFAULT 39;
ALTER TABLE public.btm_xi_rounds ADD COLUMN IF NOT EXISTS comp smallint NOT NULL DEFAULT 39;
ALTER TABLE public.btm_bot_rounds ADD COLUMN IF NOT EXISTS comp smallint NOT NULL DEFAULT 39;

ALTER TABLE public.btm_rounds DROP CONSTRAINT IF EXISTS btm_rounds_pkey,
    ADD CONSTRAINT btm_rounds_pkey PRIMARY KEY (season, comp, round, user_id);
ALTER TABLE public.btm_xi_rounds DROP CONSTRAINT IF EXISTS btm_xi_rounds_pkey,
    ADD CONSTRAINT btm_xi_rounds_pkey PRIMARY KEY (season, comp, round, user_id);
ALTER TABLE public.btm_bot_rounds DROP CONSTRAINT IF EXISTS btm_bot_rounds_pkey,
    ADD CONSTRAINT btm_bot_rounds_pkey PRIMARY KEY (bot, season, comp, round);

DROP INDEX IF EXISTS public.btm_model_round_idx;
CREATE INDEX IF NOT EXISTS btm_model_comp_round_idx ON public.btm_model (season, comp, round);
DROP INDEX IF EXISTS public.btm_xi_model_round_idx;
CREATE INDEX IF NOT EXISTS btm_xi_model_comp_round_idx ON public.btm_xi_model (season, comp, round);

-- The leagues in the game
CREATE OR REPLACE FUNCTION public.btm_comp_ok(p_comp integer) RETURNS boolean
LANGUAGE sql IMMUTABLE SET search_path = '' AS $$
    SELECT p_comp IS NOT NULL AND p_comp IN (39, 40, 41, 42);
$$;

-- 2. Scores: the round, a pick, the scoring ---------------------------------------------------------
DROP FUNCTION IF EXISTS public.btm_round(integer);
CREATE OR REPLACE FUNCTION public.btm_round(p_round integer DEFAULT NULL, p_comp integer DEFAULT 39) RETURNS jsonb
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    v_me uuid := auth.uid();
    v_season smallint := public.btm_season_of(pg_catalog.now());
    v_round integer := p_round;
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF v_me IS NULL OR coalesce((auth.jwt()->>'is_anonymous')::boolean, false) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Sign in to play');
    END IF;
    IF NOT public.btm_comp_ok(p_comp) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Not a league in the game');
    END IF;
    IF v_round IS NULL THEN
        -- the round being played or next: the one holding the earliest unfinished match, among
        -- rounds with at least 5 matches listed (so a single rearranged game doesn't take over)
        SELECT r.round INTO v_round FROM (
            SELECT pg_catalog.substring(m.data->>3, '(\d+)\s*$')::integer AS round,
                   pg_catalog.count(*) AS n,
                   pg_catalog.min(m.kickoff) FILTER (WHERE (m.status IS NULL OR m.status NOT IN
                       ('FT', 'AET', 'PEN', 'PST', 'CANC', 'ABD', 'AWD', 'WO'))
                       AND m.kickoff > pg_catalog.now() - interval '1 day') AS first_open
            FROM site.matches m
            WHERE m.league_id = p_comp AND public.btm_season_of(m.kickoff) = v_season
            GROUP BY 1) r
        WHERE r.round IS NOT NULL AND r.n >= 5 AND r.first_open IS NOT NULL
        ORDER BY r.first_open LIMIT 1;
    END IF;
    RETURN pg_catalog.jsonb_build_object('ok', true, 'season', v_season, 'round', v_round, 'comp', p_comp,
        'name', (SELECT p.display_name FROM public.btm_players p WHERE p.user_id = v_me),
        'matches', coalesce((
            SELECT pg_catalog.jsonb_agg(pg_catalog.jsonb_build_object(
                'id', m.fixture_id, 'kickoff', m.kickoff, 'home', m.home_id, 'away', m.away_id,
                'status', m.status, 'hg', m.data->7, 'ag', m.data->8,
                'pick', CASE WHEN k.fixture_id IS NULL THEN NULL ELSE pg_catalog.jsonb_build_array(k.home, k.away) END,
                'points', k.points,
                'model', CASE WHEN b.fixture_id IS NOT NULL THEN pg_catalog.to_jsonb(b.home::text || '-' || b.away::text)
                              WHEN k.fixture_id IS NOT NULL OR m.kickoff <= pg_catalog.now() THEN (m.data->16)::jsonb
                              ELSE NULL END,
                'model_points', b.points)
                ORDER BY m.kickoff, m.fixture_id)
            FROM site.matches m
            LEFT JOIN public.btm_picks k ON k.user_id = v_me AND k.fixture_id = m.fixture_id
            LEFT JOIN public.btm_model b ON b.fixture_id = m.fixture_id
            WHERE m.league_id = p_comp AND public.btm_season_of(m.kickoff) = v_season
              AND pg_catalog.substring(m.data->>3, '(\d+)\s*$')::integer = v_round), '[]'::jsonb));
END; $$;

CREATE OR REPLACE FUNCTION public.btm_pick(p_fixture integer, p_home integer, p_away integer) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    v_me uuid := auth.uid();
    m site.matches;
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF v_me IS NULL OR coalesce((auth.jwt()->>'is_anonymous')::boolean, false) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Sign in to play');
    END IF;
    IF p_home IS NULL OR p_away IS NULL OR p_home NOT BETWEEN 0 AND 20 OR p_away NOT BETWEEN 0 AND 20 THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Not a valid score');
    END IF;
    SELECT * INTO m FROM site.matches x WHERE x.fixture_id = p_fixture AND x.league_id IN (39, 40, 41, 42);
    IF NOT FOUND THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Not a match in the game');
    END IF;
    IF m.kickoff <= pg_catalog.now() THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'This match has kicked off');
    END IF;
    IF m.kickoff > pg_catalog.now() + interval '14 days' THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Picks open two weeks before kick-off');
    END IF;
    INSERT INTO public.btm_picks (user_id, fixture_id, home, away) VALUES (v_me, p_fixture, p_home, p_away)
    ON CONFLICT (user_id, fixture_id) DO NOTHING;
    IF NOT FOUND THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'You have already picked this match');
    END IF;
    RETURN pg_catalog.jsonb_build_object('ok', true, 'pick', pg_catalog.jsonb_build_array(p_home, p_away),
                                         'model', m.data->16);
END; $$;

-- The score game's own table (before the one leaderboard): the Premier League's rounds
CREATE OR REPLACE FUNCTION public.btm_table(p_round integer DEFAULT NULL) RETURNS jsonb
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
        WITH entries AS (
            SELECT t.user_id, t.points, t.exact, t.results, t.played
            FROM public.btm_seasons t WHERE p_round IS NULL AND t.season = v_season
            UNION ALL
            SELECT t.user_id, t.points, t.exact, t.results, t.played
            FROM public.btm_rounds t WHERE p_round IS NOT NULL AND t.season = v_season AND t.comp = 39 AND t.round = p_round),
        named AS (
            SELECT r.*, p.display_name,
                   pg_catalog.rank() OVER (ORDER BY r.points DESC, r.exact DESC) AS pos
            FROM entries r JOIN public.btm_players p ON p.user_id = r.user_id),
        model AS (
            SELECT coalesce(pg_catalog.sum(b.points), 0) AS points,
                   pg_catalog.count(*) FILTER (WHERE b.points = 3) AS exact,
                   pg_catalog.count(*) FILTER (WHERE b.points >= 1) AS results,
                   pg_catalog.count(b.points) AS played
            FROM public.btm_model b
            WHERE b.season = v_season AND (p_round IS NULL OR (b.comp = 39 AND b.round = p_round)))
        SELECT pg_catalog.jsonb_build_object('ok', true, 'season', v_season, 'round', p_round,
            'players', (SELECT pg_catalog.count(*) FROM named),
            'top', coalesce((SELECT pg_catalog.jsonb_agg(pg_catalog.jsonb_build_array(n.pos, n.display_name, n.points,
                                                                                       n.exact, n.results, n.played, n.user_id = v_me)
                                                         ORDER BY n.pos, n.display_name)
                             FROM (SELECT * FROM named ORDER BY pos, display_name LIMIT 50) n), '[]'::jsonb),
            'me', (SELECT pg_catalog.jsonb_build_array(n.pos, n.display_name, n.points, n.exact, n.results, n.played, true)
                   FROM named n WHERE n.user_id = v_me),
            'model', (SELECT pg_catalog.jsonb_build_array(m.points, m.exact, m.results, m.played) FROM model m)));
END; $$;

CREATE OR REPLACE FUNCTION public.btm_score() RETURNS integer
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    marked integer := 0;
BEGIN
    -- 1. Freeze the model's score of each match in the game that has kicked off
    INSERT INTO public.btm_model (fixture_id, season, comp, round, home, away)
    SELECT m.fixture_id, public.btm_season_of(m.kickoff), m.league_id,
           pg_catalog.substring(m.data->>3, '(\d+)\s*$')::smallint,
           pg_catalog.split_part(m.data->>16, '-', 1)::smallint,
           pg_catalog.split_part(m.data->>16, '-', 2)::smallint
    FROM site.matches m
    WHERE m.league_id IN (39, 40, 41, 42) AND m.kickoff <= pg_catalog.now() AND m.kickoff > pg_catalog.now() - interval '30 days'
      -- the three new leagues from their first weekend in the game: nothing filled in afterwards
      AND (m.league_id = 39 OR m.kickoff >= '2026-12-12 00:00+00'::timestamptz)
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
    -- matches, to the league's round and the season
    WITH scored AS (
        UPDATE public.btm_picks k
        SET points = public.btm_points(k.home, k.away, (m.data->>7)::integer, (m.data->>8)::integer)
        FROM site.matches m
        WHERE k.points IS NULL AND m.fixture_id = k.fixture_id AND m.status IN ('FT', 'AET', 'PEN')
          AND (m.data->>7) IS NOT NULL AND (m.data->>8) IS NOT NULL
          AND pg_catalog.substring(m.data->>3, '(\d+)\s*$') IS NOT NULL
        RETURNING k.user_id, k.fixture_id, k.points, public.btm_season_of(m.kickoff) AS season, m.league_id::smallint AS comp,
                  pg_catalog.substring(m.data->>3, '(\d+)\s*$')::smallint AS round),
    by_round AS (
        SELECT s.season, s.comp, s.round, s.user_id, pg_catalog.sum(s.points)::integer AS points,
               pg_catalog.count(*) FILTER (WHERE s.points = 3)::integer AS exact,
               pg_catalog.count(*) FILTER (WHERE s.points >= 1)::integer AS results,
               pg_catalog.count(*)::integer AS played,
               pg_catalog.count(*) FILTER (WHERE b.points = 3)::integer AS model_exact,
               pg_catalog.count(*) FILTER (WHERE b.points >= 1)::integer AS model_results
        FROM scored s LEFT JOIN public.btm_model b ON b.fixture_id = s.fixture_id
        GROUP BY 1, 2, 3, 4),
    rounds AS (
        INSERT INTO public.btm_rounds AS t (season, comp, round, user_id, points, exact, results, played, model_exact, model_results)
        SELECT * FROM by_round
        ON CONFLICT (season, comp, round, user_id) DO UPDATE SET points = t.points + EXCLUDED.points,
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

-- 3. Line-ups: the round, an XI, the scoring -------------------------------------------------------
DROP FUNCTION IF EXISTS public.btm_xi_round(integer);
CREATE OR REPLACE FUNCTION public.btm_xi_round(p_round integer DEFAULT NULL, p_comp integer DEFAULT 39) RETURNS jsonb
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    v_me uuid := auth.uid();
    v_season smallint := public.btm_season_of(pg_catalog.now());
    v_round integer := p_round;
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF v_me IS NULL OR coalesce((auth.jwt()->>'is_anonymous')::boolean, false) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Sign in to play');
    END IF;
    IF NOT public.btm_comp_ok(p_comp) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Not a league in the game');
    END IF;
    IF v_round IS NULL THEN
        -- as btm_round: the round holding the earliest unfinished match, among rounds of 5 or more
        SELECT r.round INTO v_round FROM (
            SELECT pg_catalog.substring(m.data->>3, '(\d+)\s*$')::integer AS round,
                   pg_catalog.count(*) AS n,
                   pg_catalog.min(m.kickoff) FILTER (WHERE (m.status IS NULL OR m.status NOT IN
                       ('FT', 'AET', 'PEN', 'PST', 'CANC', 'ABD', 'AWD', 'WO'))
                       AND m.kickoff > pg_catalog.now() - interval '1 day') AS first_open
            FROM site.matches m
            WHERE m.league_id = p_comp AND public.btm_season_of(m.kickoff) = v_season
            GROUP BY 1) r
        WHERE r.round IS NOT NULL AND r.n >= 5 AND r.first_open IS NOT NULL
        ORDER BY r.first_open LIMIT 1;
    END IF;
    RETURN pg_catalog.jsonb_build_object('ok', true, 'season', v_season, 'round', v_round, 'comp', p_comp,
        'name', (SELECT p.display_name FROM public.btm_players p WHERE p.user_id = v_me),
        'matches', coalesce((
            SELECT pg_catalog.jsonb_agg(pg_catalog.jsonb_build_object(
                'id', m.fixture_id, 'kickoff', m.kickoff, 'close', public.btm_xi_close(m.kickoff),
                'home', m.home_id, 'away', m.away_id, 'status', m.status,
                'sides', (SELECT pg_catalog.jsonb_object_agg(t.team_id::text, pg_catalog.jsonb_build_object(
                    'pick', public.btm_xi_named(k.players),
                    'formation', k.formation,
                    -- the model's XI only once picks have closed: frozen if the jobs have, else as it stands
                    'model', CASE WHEN public.btm_xi_close(m.kickoff) <= pg_catalog.now()
                                  THEN public.btm_xi_named(coalesce(b.players,
                                       public.btm_xi_model_now(m.fixture_id, t.team_id, public.btm_xi_close(m.kickoff)))) END,
                    'started', b.started,
                    'mine', public.btm_xi_hits(k.players, b.started),
                    'model_points', b.points))
                    FROM (VALUES (m.home_id), (m.away_id)) t(team_id)
                    LEFT JOIN public.btm_xi_picks k ON k.user_id = v_me AND k.fixture_id = m.fixture_id AND k.team_id = t.team_id
                    LEFT JOIN public.btm_xi_model b ON b.fixture_id = m.fixture_id AND b.team_id = t.team_id))
                ORDER BY m.kickoff, m.fixture_id)
            FROM site.matches m
            WHERE m.league_id = p_comp AND public.btm_season_of(m.kickoff) = v_season
              AND pg_catalog.substring(m.data->>3, '(\d+)\s*$')::integer = v_round), '[]'::jsonb));
END; $$;

CREATE OR REPLACE FUNCTION public.btm_xi_pick(p_fixture integer, p_team integer, p_players integer[], p_formation text DEFAULT NULL) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    v_me uuid := auth.uid();
    m site.matches;
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF v_me IS NULL OR coalesce((auth.jwt()->>'is_anonymous')::boolean, false) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Sign in to play');
    END IF;
    SELECT * INTO m FROM site.matches x WHERE x.fixture_id = p_fixture AND x.league_id IN (39, 40, 41, 42);
    IF NOT FOUND OR p_team IS NULL OR p_team NOT IN (m.home_id, m.away_id) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Not a team in the game');
    END IF;
    -- closed at the close, and for good once the model's XI has been frozen and shown (a match moved
    -- after its close doesn't reopen)
    IF public.btm_xi_close(m.kickoff) <= pg_catalog.now()
       OR EXISTS (SELECT 1 FROM public.btm_xi_model b WHERE b.fixture_id = p_fixture AND b.team_id = p_team) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Picks for this match have closed');
    END IF;
    -- (a match with no round number is never scored, so it isn't offered)
    IF pg_catalog.substring(m.data->>3, '(\d+)\s*$') IS NULL THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Not a match in the game');
    END IF;
    IF m.kickoff > pg_catalog.now() + interval '14 days' THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Picks open two weeks before kick-off');
    END IF;
    -- 11 different players, kept in the order given (their places in the formation)
    IF p_players IS NULL OR pg_catalog.cardinality(p_players) IS DISTINCT FROM 11
       OR pg_catalog.array_position(p_players, NULL) IS NOT NULL
       OR (SELECT pg_catalog.count(DISTINCT x) FROM pg_catalog.unnest(p_players) x) <> 11 THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Pick 11 different players');
    END IF;
    -- a formation: two to five lines of 1 to 6 players, 10 outfield players in all
    IF p_formation IS NOT NULL AND (p_formation !~ '^[1-6](-[1-6]){1,4}$'
       OR (SELECT pg_catalog.sum(x::integer) FROM pg_catalog.regexp_split_to_table(p_formation, '-') x) <> 10) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Not a formation');
    END IF;
    IF (SELECT pg_catalog.count(*) FROM public.team_squads s WHERE s.team_id = p_team AND s.player_id = ANY (p_players)) <> 11 THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Pick players from the club''s squad');
    END IF;
    INSERT INTO public.btm_xi_picks AS k (user_id, fixture_id, team_id, players, formation)
    VALUES (v_me, p_fixture, p_team, p_players, p_formation)
    ON CONFLICT (user_id, fixture_id, team_id) DO UPDATE
        SET players = EXCLUDED.players, formation = EXCLUDED.formation, picked_at = pg_catalog.now();
    RETURN pg_catalog.jsonb_build_object('ok', true, 'pick', public.btm_xi_named(p_players), 'formation', p_formation);
END; $$;

-- The line-up game's own table (before the one leaderboard): the Premier League's rounds
CREATE OR REPLACE FUNCTION public.btm_xi_table(p_round integer DEFAULT NULL) RETURNS jsonb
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
        WITH entries AS (
            SELECT t.user_id, t.margin, t.correct, t.model, t.played
            FROM public.btm_xi_seasons t WHERE p_round IS NULL AND t.season = v_season
            UNION ALL
            SELECT t.user_id, t.margin, t.correct, t.model, t.played
            FROM public.btm_xi_rounds t WHERE p_round IS NOT NULL AND t.season = v_season AND t.comp = 39 AND t.round = p_round),
        named AS (
            SELECT r.*, p.display_name,
                   pg_catalog.rank() OVER (ORDER BY r.margin DESC, r.correct DESC) AS pos
            FROM entries r JOIN public.btm_players p ON p.user_id = r.user_id)
        SELECT pg_catalog.jsonb_build_object('ok', true, 'season', v_season, 'round', p_round,
            'players', (SELECT pg_catalog.count(*) FROM named),
            -- [position, name, beaten the model by, correct starters, the model's, XIs, is it me]
            'top', coalesce((SELECT pg_catalog.jsonb_agg(pg_catalog.jsonb_build_array(n.pos, n.display_name, n.margin,
                                                                                       n.correct, n.model, n.played, n.user_id = v_me)
                                                         ORDER BY n.pos, n.display_name)
                             FROM (SELECT * FROM named ORDER BY pos, display_name LIMIT 50) n), '[]'::jsonb),
            'me', (SELECT pg_catalog.jsonb_build_array(n.pos, n.display_name, n.margin, n.correct, n.model, n.played, true)
                   FROM named n WHERE n.user_id = v_me)));
END; $$;

CREATE OR REPLACE FUNCTION public.btm_xi_score() RETURNS integer
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    added integer := 0;
BEGIN
    -- 1. Freeze the model's XI of each team in the game whose picks have closed
    INSERT INTO public.btm_xi_model (fixture_id, team_id, season, comp, round, players)
    SELECT x.fixture_id, x.team_id, x.season, x.comp, x.round, x.players FROM (
        SELECT m.fixture_id, t.team_id, public.btm_season_of(m.kickoff) AS season, m.league_id::smallint AS comp,
               pg_catalog.substring(m.data->>3, '(\d+)\s*$')::smallint AS round,
               public.btm_xi_model_now(m.fixture_id, t.team_id, public.btm_xi_close(m.kickoff)) AS players
        FROM site.matches m CROSS JOIN LATERAL (VALUES (m.home_id), (m.away_id)) t(team_id)
        WHERE m.league_id IN (39, 40, 41, 42) AND public.btm_xi_close(m.kickoff) <= pg_catalog.now()
          AND m.kickoff > pg_catalog.now() - interval '30 days'
          -- the three new leagues from their first weekend in the game: no XI from after the fact
          AND (m.league_id = 39 OR m.kickoff >= '2026-12-12 00:00+00'::timestamptz)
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
        RETURNING b.fixture_id, b.team_id, b.season, b.comp, b.round, b.started, b.points),
    picks AS (
        SELECT k.user_id, f.season, f.comp, f.round, f.team_id, public.btm_xi_hits(k.players, f.started) AS correct, f.points AS model
        FROM marked f JOIN public.btm_xi_picks k ON k.fixture_id = f.fixture_id AND k.team_id = f.team_id),
    by_round AS (
        SELECT p.season, p.comp, p.round, p.user_id, pg_catalog.sum(p.correct - p.model)::integer AS margin,
               pg_catalog.sum(p.correct)::integer AS correct, pg_catalog.sum(p.model)::integer AS model,
               pg_catalog.count(*)::integer AS played,
               pg_catalog.array_agg(DISTINCT p.team_id ORDER BY p.team_id) AS teams
        FROM picks p GROUP BY 1, 2, 3, 4),
    rounds AS (
        INSERT INTO public.btm_xi_rounds AS t (season, comp, round, user_id, margin, correct, model, played, teams)
        SELECT * FROM by_round
        ON CONFLICT (season, comp, round, user_id) DO UPDATE SET margin = t.margin + EXCLUDED.margin,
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

-- 4. The bots play every league ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.btm_bot_score() RETURNS integer
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    n_scores integer := 0;
    n_xis integer := 0;
BEGIN
    -- 1. Score picks: every match the model's score has been marked for and the bots haven't had
    WITH fresh AS (
        INSERT INTO public.btm_bot_done (fixture_id)
        SELECT b.fixture_id FROM public.btm_model b JOIN site.matches m ON m.fixture_id = b.fixture_id
        WHERE b.points IS NOT NULL AND (m.data->>7) IS NOT NULL AND (m.data->>8) IS NOT NULL
          AND NOT EXISTS (SELECT 1 FROM public.btm_bot_done d WHERE d.fixture_id = b.fixture_id)
        ON CONFLICT DO NOTHING RETURNING fixture_id),
    picks AS (
        SELECT bt.bot, b.season, b.comp, b.round,
               public.btm_points(p.home, p.away, (m.data->>7)::integer, (m.data->>8)::integer) AS points, b.points AS model
        FROM fresh f JOIN public.btm_model b ON b.fixture_id = f.fixture_id
        JOIN site.matches m ON m.fixture_id = f.fixture_id
        CROSS JOIN public.btm_bots bt CROSS JOIN LATERAL public.btm_bot_pick(bt.bot, f.fixture_id) p),
    by_round AS (
        SELECT k.bot, k.season, k.comp, k.round,
               pg_catalog.count(*) FILTER (WHERE k.points = 3)::integer AS exact,
               pg_catalog.count(*) FILTER (WHERE k.points >= 1)::integer AS results,
               pg_catalog.count(*)::integer AS played,
               pg_catalog.count(*) FILTER (WHERE k.model = 3)::integer AS model_exact,
               pg_catalog.count(*) FILTER (WHERE k.model >= 1)::integer AS model_results
        FROM picks k WHERE k.points IS NOT NULL GROUP BY 1, 2, 3, 4),
    rounds AS (
        INSERT INTO public.btm_bot_rounds AS t (bot, season, comp, round, exact, results, played, model_exact, model_results)
        SELECT * FROM by_round
        ON CONFLICT (bot, season, comp, round) DO UPDATE SET exact = t.exact + EXCLUDED.exact, results = t.results + EXCLUDED.results,
            played = t.played + EXCLUDED.played, model_exact = t.model_exact + EXCLUDED.model_exact,
            model_results = t.model_results + EXCLUDED.model_results
        RETURNING 1),
    seasons AS (
        INSERT INTO public.btm_bot_seasons AS t (bot, season, exact, results, played, model_exact, model_results)
        SELECT r.bot, r.season, pg_catalog.sum(r.exact), pg_catalog.sum(r.results), pg_catalog.sum(r.played),
               pg_catalog.sum(r.model_exact), pg_catalog.sum(r.model_results)
        FROM by_round r GROUP BY 1, 2
        ON CONFLICT (bot, season) DO UPDATE SET exact = t.exact + EXCLUDED.exact, results = t.results + EXCLUDED.results,
            played = t.played + EXCLUDED.played, model_exact = t.model_exact + EXCLUDED.model_exact,
            model_results = t.model_results + EXCLUDED.model_results
        RETURNING 1)
    SELECT pg_catalog.count(*)::integer INTO n_scores FROM fresh;

    -- 2. XIs: every team scored in the line-ups and not had by the bots
    WITH fresh AS (
        INSERT INTO public.btm_bot_xi_done (fixture_id, team_id)
        SELECT b.fixture_id, b.team_id FROM public.btm_xi_model b JOIN site.matches m ON m.fixture_id = b.fixture_id
        WHERE b.scored AND NOT EXISTS (SELECT 1 FROM public.btm_bot_xi_done d WHERE d.fixture_id = b.fixture_id AND d.team_id = b.team_id)
        ON CONFLICT DO NOTHING RETURNING fixture_id, team_id),
    picks AS (
        SELECT bt.bot, b.season, b.comp, b.round, b.team_id,
               public.btm_xi_hits(public.btm_bot_xi(bt.bot, f.fixture_id, f.team_id, m.kickoff), b.started) AS correct,
               b.points AS model
        FROM fresh f JOIN public.btm_xi_model b ON b.fixture_id = f.fixture_id AND b.team_id = f.team_id
        JOIN site.matches m ON m.fixture_id = f.fixture_id
        CROSS JOIN public.btm_bots bt),
    by_round AS (
        SELECT k.bot, k.season, k.comp, k.round, pg_catalog.sum(k.correct)::integer AS xi_correct, pg_catalog.count(*)::integer AS xi_played,
               pg_catalog.sum(k.model)::integer AS xi_model, pg_catalog.array_agg(DISTINCT k.team_id ORDER BY k.team_id) AS teams
        FROM picks k WHERE k.correct IS NOT NULL GROUP BY 1, 2, 3, 4),
    rounds AS (
        INSERT INTO public.btm_bot_rounds AS t (bot, season, comp, round, xi_correct, xi_played, xi_model, teams)
        SELECT * FROM by_round
        ON CONFLICT (bot, season, comp, round) DO UPDATE SET xi_correct = t.xi_correct + EXCLUDED.xi_correct,
            xi_played = t.xi_played + EXCLUDED.xi_played, xi_model = t.xi_model + EXCLUDED.xi_model,
            teams = public.btm_team_union(t.teams, EXCLUDED.teams)
        RETURNING 1),
    by_season AS (
        SELECT r.bot, r.season, pg_catalog.sum(r.xi_correct)::integer AS xi_correct, pg_catalog.sum(r.xi_played)::integer AS xi_played,
               pg_catalog.sum(r.xi_model)::integer AS xi_model
        FROM by_round r GROUP BY 1, 2),
    season_teams AS (
        SELECT r.bot, r.season, pg_catalog.array_agg(DISTINCT x ORDER BY x) AS teams
        FROM by_round r, pg_catalog.unnest(r.teams) x GROUP BY 1, 2),
    seasons AS (
        INSERT INTO public.btm_bot_seasons AS t (bot, season, xi_correct, xi_played, xi_model, teams)
        SELECT s.bot, s.season, s.xi_correct, s.xi_played, s.xi_model, coalesce(tt.teams, '{}'::integer[])
        FROM by_season s LEFT JOIN season_teams tt ON tt.bot = s.bot AND tt.season = s.season
        ON CONFLICT (bot, season) DO UPDATE SET xi_correct = t.xi_correct + EXCLUDED.xi_correct,
            xi_played = t.xi_played + EXCLUDED.xi_played, xi_model = t.xi_model + EXCLUDED.xi_model,
            teams = public.btm_team_union(t.teams, EXCLUDED.teams)
        RETURNING 1)
    SELECT pg_catalog.count(*)::integer INTO n_xis FROM fresh;
    RETURN n_scores + n_xis;
END; $$;

-- 5. The rating, with the bonus for leagues --------------------------------------------------------
DROP FUNCTION IF EXISTS public.btm_rating(integer, integer, integer, integer, integer, integer, numeric, numeric, numeric);
CREATE OR REPLACE FUNCTION public.btm_rating(p_xi_correct integer, p_xi_played integer, p_results integer, p_exact integer,
                                             p_played integer, p_teams integer, p_leagues integer,
                                             p_px numeric, p_pr numeric, p_pe numeric)
RETURNS numeric LANGUAGE sql IMMUTABLE SET search_path = '' AS $$
    SELECT pg_catalog.round(100 * (
               (coalesce(p_xi_correct, 0) + 33 * p_px) / (11 * coalesce(p_xi_played, 0) + 33)
             + (coalesce(p_results, 0) + 10 * p_pr) / (coalesce(p_played, 0) + 10)
             + (coalesce(p_exact, 0) + 10 * p_pe) / (coalesce(p_played, 0) + 10)) / 3
             * (1 + LEAST(0.10, 0.01 * GREATEST(coalesce(p_teams, 0) - 1, 0))
                  + LEAST(0.06, 0.02 * GREATEST(coalesce(p_leagues, 0) - 1, 0))), 1);
$$;

-- The averages a season's (p_round null: every league) or a league's round's ratings are pulled
-- toward: the players' (the model's starting figures before anyone has played)
DROP FUNCTION IF EXISTS public.btm_board_avg(smallint, integer);
CREATE OR REPLACE FUNCTION public.btm_board_avg(p_season smallint, p_round integer, p_comp integer)
RETURNS TABLE (px numeric, pr numeric, pe numeric) LANGUAGE sql STABLE SET search_path = '' AS $$
    WITH xi AS (
        SELECT t.correct, t.played FROM public.btm_xi_seasons t WHERE p_round IS NULL AND t.season = p_season
        UNION ALL
        SELECT t.correct, t.played FROM public.btm_xi_rounds t
        WHERE p_round IS NOT NULL AND t.season = p_season AND t.comp = p_comp AND t.round = p_round),
    sc AS (
        SELECT t.exact, t.results, t.played FROM public.btm_seasons t WHERE p_round IS NULL AND t.season = p_season
        UNION ALL
        SELECT t.exact, t.results, t.played FROM public.btm_rounds t
        WHERE p_round IS NOT NULL AND t.season = p_season AND t.comp = p_comp AND t.round = p_round),
    -- the model's own accuracy in the same season or round, or the starting figures without it
    m AS (
        SELECT coalesce((SELECT pg_catalog.sum(b.points)::numeric / NULLIF(11 * pg_catalog.count(*), 0)
                         FROM public.btm_xi_model b WHERE b.scored AND b.season = p_season
                           AND (p_round IS NULL OR (b.comp = p_comp AND b.round = p_round))), 0.70) AS mx,
               coalesce((SELECT pg_catalog.count(*) FILTER (WHERE b.points >= 1)::numeric / NULLIF(pg_catalog.count(b.points), 0)
                         FROM public.btm_model b WHERE b.season = p_season
                           AND (p_round IS NULL OR (b.comp = p_comp AND b.round = p_round))), 0.50) AS mr,
               coalesce((SELECT pg_catalog.count(*) FILTER (WHERE b.points = 3)::numeric / NULLIF(pg_catalog.count(b.points), 0)
                         FROM public.btm_model b WHERE b.season = p_season
                           AND (p_round IS NULL OR (b.comp = p_comp AND b.round = p_round))), 0.10) AS me)
    -- the players' figures with the model's counted as 10 XIs and 50 score picks
    SELECT (coalesce((SELECT pg_catalog.sum(x.correct) FROM xi x), 0) + 110 * m.mx)
             / (11 * coalesce((SELECT pg_catalog.sum(x.played) FROM xi x), 0) + 110),
           (coalesce((SELECT pg_catalog.sum(s.results) FROM sc s), 0) + 50 * m.mr)
             / (coalesce((SELECT pg_catalog.sum(s.played) FROM sc s), 0) + 50),
           (coalesce((SELECT pg_catalog.sum(s.exact) FROM sc s), 0) + 50 * m.me)
             / (coalesce((SELECT pg_catalog.sum(s.played) FROM sc s), 0) + 50)
    FROM m;
$$;

-- Every player's figures and rating (no names): a season over every league (p_round null), or one
-- league's round. leagues: how many leagues the player has had a pick scored in
DROP FUNCTION IF EXISTS public.btm_board_rows(smallint, integer);
CREATE OR REPLACE FUNCTION public.btm_board_rows(p_season smallint, p_round integer, p_comp integer)
RETURNS TABLE (user_id uuid, rating numeric, xi_correct integer, xi_played integer, xi_model integer,
               exact integer, results integer, played integer, model_exact integer, model_results integer, teams integer,
               leagues integer)
LANGUAGE sql STABLE SET search_path = '' AS $$
    WITH xi AS (
        SELECT t.user_id, t.correct, t.model, t.played, t.teams FROM public.btm_xi_seasons t
        WHERE p_round IS NULL AND t.season = p_season
        UNION ALL
        SELECT t.user_id, t.correct, t.model, t.played, t.teams FROM public.btm_xi_rounds t
        WHERE p_round IS NOT NULL AND t.season = p_season AND t.comp = p_comp AND t.round = p_round),
    sc AS (
        SELECT t.user_id, t.exact, t.results, t.played, t.model_exact, t.model_results FROM public.btm_seasons t
        WHERE p_round IS NULL AND t.season = p_season
        UNION ALL
        SELECT t.user_id, t.exact, t.results, t.played, t.model_exact, t.model_results FROM public.btm_rounds t
        WHERE p_round IS NOT NULL AND t.season = p_season AND t.comp = p_comp AND t.round = p_round),
    lg AS (
        SELECT u.user_id, pg_catalog.count(DISTINCT u.comp)::integer AS n FROM (
            SELECT t.user_id, t.comp FROM public.btm_rounds t
            WHERE t.season = p_season AND t.played > 0 AND (p_round IS NULL OR (t.comp = p_comp AND t.round = p_round))
            UNION ALL
            SELECT t.user_id, t.comp FROM public.btm_xi_rounds t
            WHERE t.season = p_season AND t.played > 0 AND (p_round IS NULL OR (t.comp = p_comp AND t.round = p_round))) u
        GROUP BY 1),
    who AS (SELECT x.user_id FROM xi x UNION SELECT s.user_id FROM sc s)
    SELECT w.user_id,
           public.btm_rating(x.correct, x.played, s.results, s.exact, s.played, pg_catalog.cardinality(x.teams),
                             coalesce(l.n, 1), a.px, a.pr, a.pe),
           coalesce(x.correct, 0), coalesce(x.played, 0), coalesce(x.model, 0),
           coalesce(s.exact, 0), coalesce(s.results, 0), coalesce(s.played, 0),
           coalesce(s.model_exact, 0), coalesce(s.model_results, 0),
           coalesce(pg_catalog.cardinality(x.teams), 0), coalesce(l.n, 1)
    FROM who w CROSS JOIN public.btm_board_avg(p_season, p_round, p_comp) a
    LEFT JOIN xi x ON x.user_id = w.user_id
    LEFT JOIN sc s ON s.user_id = w.user_id
    LEFT JOIN lg l ON l.user_id = w.user_id;
$$;

-- The Premier League's, as before, for the emails (a season is every league either way)
CREATE OR REPLACE FUNCTION public.btm_board_rows(p_season smallint, p_round integer)
RETURNS TABLE (user_id uuid, rating numeric, xi_correct integer, xi_played integer, xi_model integer,
               exact integer, results integer, played integer, model_exact integer, model_results integer, teams integer,
               leagues integer)
LANGUAGE sql STABLE SET search_path = '' AS $$
    SELECT * FROM public.btm_board_rows(p_season, p_round, 39);
$$;

-- 6. The leaderboard and the private leagues' tables -------------------------------------------------
DROP FUNCTION IF EXISTS public.btm_board(integer);
CREATE OR REPLACE FUNCTION public.btm_board(p_round integer DEFAULT NULL, p_comp integer DEFAULT 39) RETURNS jsonb
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    v_me uuid := auth.uid();
    v_season smallint := public.btm_season_of(pg_catalog.now());
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF v_me IS NULL OR coalesce((auth.jwt()->>'is_anonymous')::boolean, false) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Sign in to play');
    END IF;
    IF NOT public.btm_comp_ok(p_comp) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Not a league in the game');
    END IF;
    RETURN (
        WITH named AS (
            SELECT r.*, p.display_name,
                   pg_catalog.rank() OVER (ORDER BY r.rating DESC, r.xi_correct DESC, r.results DESC) AS pos
            FROM public.btm_board_rows(v_season, p_round, p_comp) r JOIN public.btm_players p ON p.user_id = r.user_id),
        mxi AS (
            SELECT coalesce(pg_catalog.sum(b.points), 0)::integer AS correct, pg_catalog.count(*)::integer AS played,
                   pg_catalog.count(DISTINCT b.team_id)::integer AS teams
            FROM public.btm_xi_model b WHERE b.scored AND b.season = v_season
              AND (p_round IS NULL OR (b.comp = p_comp AND b.round = p_round))),
        msc AS (
            SELECT pg_catalog.count(*) FILTER (WHERE b.points = 3)::integer AS exact,
                   pg_catalog.count(*) FILTER (WHERE b.points >= 1)::integer AS results,
                   pg_catalog.count(b.points)::integer AS played
            FROM public.btm_model b WHERE b.season = v_season
              AND (p_round IS NULL OR (b.comp = p_comp AND b.round = p_round))),
        mlg AS (
            SELECT pg_catalog.count(DISTINCT u.comp)::integer AS n FROM (
                SELECT b.comp FROM public.btm_xi_model b WHERE b.scored AND b.season = v_season
                  AND (p_round IS NULL OR (b.comp = p_comp AND b.round = p_round))
                UNION ALL
                SELECT b.comp FROM public.btm_model b WHERE b.points IS NOT NULL AND b.season = v_season
                  AND (p_round IS NULL OR (b.comp = p_comp AND b.round = p_round))) u),
        bots AS (
            SELECT bt.name, bt.line, t.*
            FROM public.btm_bots bt JOIN (
                SELECT s.bot, s.exact, s.results, s.played, s.model_exact, s.model_results, s.xi_correct, s.xi_played, s.xi_model, s.teams
                FROM public.btm_bot_seasons s WHERE p_round IS NULL AND s.season = v_season
                UNION ALL
                SELECT s.bot, s.exact, s.results, s.played, s.model_exact, s.model_results, s.xi_correct, s.xi_played, s.xi_model, s.teams
                FROM public.btm_bot_rounds s WHERE p_round IS NOT NULL AND s.season = v_season AND s.comp = p_comp AND s.round = p_round) t
              ON t.bot = bt.bot),
        blg AS (
            SELECT s.bot, pg_catalog.count(DISTINCT s.comp)::integer AS n FROM public.btm_bot_rounds s
            WHERE s.season = v_season AND (s.played > 0 OR s.xi_played > 0)
              AND (p_round IS NULL OR (s.comp = p_comp AND s.round = p_round))
            GROUP BY 1)
        SELECT pg_catalog.jsonb_build_object('ok', true, 'season', v_season, 'round', p_round, 'comp', p_comp,
            'players', (SELECT pg_catalog.count(*) FROM named),
            -- [position, name, rating, starters right, XIs, the model's starters on them, exact,
            --  right results, score picks, the model's exact, the model's results, teams, is it me, leagues]
            'top', coalesce((SELECT pg_catalog.jsonb_agg(pg_catalog.jsonb_build_array(n.pos, n.display_name, n.rating,
                        n.xi_correct, n.xi_played, n.xi_model, n.exact, n.results, n.played, n.model_exact,
                        n.model_results, n.teams, n.user_id = v_me, n.leagues) ORDER BY n.pos, n.display_name)
                    FROM (SELECT * FROM named ORDER BY pos, display_name LIMIT 50) n), '[]'::jsonb),
            'me', (SELECT pg_catalog.jsonb_build_array(n.pos, n.display_name, n.rating, n.xi_correct, n.xi_played,
                        n.xi_model, n.exact, n.results, n.played, n.model_exact, n.model_results, n.teams, true, n.leagues)
                   FROM named n WHERE n.user_id = v_me),
            -- [starters right, XIs, exact, right results, matches, teams, rating, leagues]: the model is
            -- rated by the same formula and averages as everyone, and takes no place
            'model', (SELECT pg_catalog.jsonb_build_array(x.correct, x.played, s.exact, s.results, s.played, x.teams,
                          public.btm_rating(x.correct, x.played, s.results, s.exact, s.played, x.teams, greatest(l.n, 1), a.px, a.pr, a.pe),
                          greatest(l.n, 1))
                      FROM mxi x, msc s, mlg l, public.btm_board_avg(v_season, p_round, p_comp) a),
            -- [name, line, rating, starters right, XIs, the model's starters on them, exact, right
            --  results, matches, the model's exact, the model's results, teams, leagues]: rated as players are
            'bots', coalesce((SELECT pg_catalog.jsonb_agg(pg_catalog.jsonb_build_array(b.name, b.line,
                        public.btm_rating(b.xi_correct, b.xi_played, b.results, b.exact, b.played, pg_catalog.cardinality(b.teams),
                                          coalesce(g.n, 1), a.px, a.pr, a.pe),
                        b.xi_correct, b.xi_played, b.xi_model, b.exact, b.results, b.played, b.model_exact, b.model_results,
                        pg_catalog.cardinality(b.teams), coalesce(g.n, 1)) ORDER BY b.name)
                    FROM bots b LEFT JOIN blg g ON g.bot = b.bot
                    CROSS JOIN public.btm_board_avg(v_season, p_round, p_comp) a), '[]'::jsonb)));
END; $$;

DROP FUNCTION IF EXISTS public.btm_league_table(bigint, integer);
CREATE OR REPLACE FUNCTION public.btm_league_table(p_league bigint, p_round integer DEFAULT NULL, p_comp integer DEFAULT 39) RETURNS jsonb
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    v_me uuid := auth.uid();
    v_season smallint := public.btm_season_of(pg_catalog.now());
    l public.btm_leagues;
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF v_me IS NULL OR coalesce((auth.jwt()->>'is_anonymous')::boolean, false) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Sign in to play');
    END IF;
    IF NOT public.btm_comp_ok(p_comp) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Not a league in the game');
    END IF;
    SELECT x.* INTO l FROM public.btm_leagues x
        JOIN public.btm_league_members m ON m.league_id = x.league_id AND m.user_id = v_me
        WHERE x.league_id = p_league;
    IF NOT FOUND THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Not a league you are in');
    END IF;
    RETURN (
        WITH members AS (
            SELECT m.user_id, p.display_name FROM public.btm_league_members m
            LEFT JOIN public.btm_players p ON p.user_id = m.user_id
            WHERE m.league_id = l.league_id),
        rows AS (
            SELECT r.* FROM public.btm_board_rows(v_season, p_round, p_comp) r
            WHERE r.user_id IN (SELECT w.user_id FROM members w)),
        named AS (
            SELECT w.user_id, coalesce(w.display_name, 'New player') AS display_name, r.rating,
                   coalesce(r.xi_correct, 0) AS xi_correct, coalesce(r.xi_played, 0) AS xi_played, coalesce(r.xi_model, 0) AS xi_model,
                   coalesce(r.exact, 0) AS exact, coalesce(r.results, 0) AS results, coalesce(r.played, 0) AS played,
                   coalesce(r.model_exact, 0) AS model_exact, coalesce(r.model_results, 0) AS model_results, coalesce(r.teams, 0) AS teams,
                   coalesce(r.leagues, 0) AS leagues,
                   CASE WHEN r.user_id IS NULL THEN NULL
                        ELSE pg_catalog.rank() OVER (ORDER BY r.user_id IS NULL, r.rating DESC, r.xi_correct DESC, r.results DESC) END AS pos
            FROM members w LEFT JOIN rows r ON r.user_id = w.user_id)
        SELECT pg_catalog.jsonb_build_object('ok', true, 'season', v_season, 'round', p_round, 'comp', p_comp,
            'league', l.league_id, 'name', l.name, 'code', l.code, 'mine', l.made_by IS NOT DISTINCT FROM v_me,
            'members', (SELECT pg_catalog.count(*) FROM named),
            -- as the board's rows: [position (null: no picks yet), name, rating, starters right, XIs,
            --  the model's starters on them, exact, right results, score picks, the model's exact,
            --  the model's results, teams, is it me, leagues]
            'top', coalesce((SELECT pg_catalog.jsonb_agg(pg_catalog.jsonb_build_array(n.pos, n.display_name, n.rating,
                        n.xi_correct, n.xi_played, n.xi_model, n.exact, n.results, n.played, n.model_exact,
                        n.model_results, n.teams, n.user_id = v_me, n.leagues) ORDER BY n.pos NULLS LAST, n.display_name)
                    FROM named n), '[]'::jsonb)));
END; $$;

-- 7. Who may call what --------------------------------------------------------------------------------
REVOKE ALL ON FUNCTION public.btm_comp_ok(integer) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_rating(integer, integer, integer, integer, integer, integer, integer, numeric, numeric, numeric) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_board_avg(smallint, integer, integer) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_board_rows(smallint, integer, integer) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_board_rows(smallint, integer) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_round(integer, integer) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_xi_round(integer, integer) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_board(integer, integer) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_league_table(bigint, integer, integer) FROM PUBLIC;
DO $$ DECLARE r text; BEGIN
    FOREACH r IN ARRAY ARRAY['anon', 'authenticated', 'service_role'] LOOP
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
            EXECUTE format('REVOKE ALL ON FUNCTION public.btm_comp_ok(integer), '
                'public.btm_rating(integer, integer, integer, integer, integer, integer, integer, numeric, numeric, numeric), '
                'public.btm_board_avg(smallint, integer, integer), public.btm_board_rows(smallint, integer, integer), '
                'public.btm_board_rows(smallint, integer) FROM %I', r);
        END IF;
    END LOOP;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        REVOKE ALL ON FUNCTION public.btm_round(integer, integer), public.btm_xi_round(integer, integer),
            public.btm_board(integer, integer), public.btm_league_table(bigint, integer, integer) FROM anon;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        GRANT EXECUTE ON FUNCTION public.btm_round(integer, integer), public.btm_xi_round(integer, integer),
            public.btm_board(integer, integer), public.btm_league_table(bigint, integer, integer) TO authenticated;
    END IF;
END; $$;

COMMIT;

NOTIFY pgrst, 'reload schema';      -- the Data API sees the new arguments straight away
