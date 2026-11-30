-- Repeatable. Applied 2026-11-30 to staging; production waiting.
-- Beat the Model's bots (owner's decision 2026-11-30): three characters on the leaderboard, each
-- marked "bot" and said what it does, so nobody takes them for people. Each plays every Premier
-- League match and every XI by a fixed rule (results and line-ups from before kick-off only), and is
-- scored exactly as a player is (btm_rating, the same formula as the leaderboard's). They sit among
-- the players in rating order but take no place: a player's place counts players only.
--
--   Coin Flip Colin    scores: 1-0, 1-1 or 0-1 at random; XIs: 11 of the club's current squad
--                      (team_squads, refreshed nightly) at random. The "random" is fixed by the match
--                      (md5 of its id). The squad list holds no result, so nothing leaks.
--   Home Banker Hal    scores: 1-0 to the home side; XIs: the team's starting XI in its previous
--                      finished match (the latest of its last five with 11 starters known).
--   Draw Merchant Dee  scores: 1-1; XIs: the 11 who have started most for the team in the year
--                      before kick-off.
--
--   btm_bots              the three: key, name, the line shown under the name.
--   btm_bot_rounds        each bot's figures in a round, as a player's (scores and XIs together).
--   btm_bot_seasons       the same for the season. Both added to as matches are scored.
--   btm_bot_done          the matches whose scores the bots have been scored for.
--   btm_bot_xi_done       the teams whose XIs the bots have been scored for.
--
--   btm_rating(...)       the leaderboard's rating, from a row's figures and the averages (now one
--                         function; btm_board_rows is rewritten to use it, with the same answers).
--   btm_board_avg(...)    the averages a season's or round's ratings are pulled toward (players only).
--   btm_bot_pick(bot, fixture)                a bot's score for a match.
--   btm_bot_xi(bot, fixture, team, kickoff)   a bot's XI for a team.
--   btm_bot_score()       for the jobs (every match-day run, after btm_xi_score): scores every
--                         match the model's score has been marked for, and every XI scored, that the
--                         bots haven't had yet. The first run scores the season so far (round 12 on).
--   btm_board(p_round)    as before, now with 'bots': [name, line, rating, starters right, XIs,
--                         the model's starters on them, exact, results, matches, the model's exact,
--                         the model's results, teams].
--   btm_set_name(p_name)  as before; the bots' names can't be taken.
-- Size: a few rows a round. Reads per match-day run with nothing new: two small anti-joins.
-- Nothing here is reachable by the public key. Also in db/schema.sql.
BEGIN;

CREATE TABLE IF NOT EXISTS public.btm_bots (
    bot text PRIMARY KEY,
    name text NOT NULL UNIQUE,
    line text NOT NULL
);
INSERT INTO public.btm_bots (bot, name, line) VALUES
    ('coin', 'Coin Flip Colin', 'Picks every score at random, and 11 of the current squad at random.'),
    ('home', 'Home Banker Hal', 'Backs the home side 1-0 every time, and picks the team''s last starting XI.'),
    ('draw', 'Draw Merchant Dee', 'Calls 1-1 every time, and picks the 11 who''ve started most this year.')
ON CONFLICT (bot) DO UPDATE SET name = EXCLUDED.name, line = EXCLUDED.line;

CREATE TABLE IF NOT EXISTS public.btm_bot_rounds (
    bot text NOT NULL REFERENCES public.btm_bots (bot),
    season smallint NOT NULL,
    round smallint NOT NULL,
    exact integer NOT NULL DEFAULT 0,
    results integer NOT NULL DEFAULT 0,
    played integer NOT NULL DEFAULT 0,
    model_exact integer NOT NULL DEFAULT 0,
    model_results integer NOT NULL DEFAULT 0,
    xi_correct integer NOT NULL DEFAULT 0,
    xi_played integer NOT NULL DEFAULT 0,
    xi_model integer NOT NULL DEFAULT 0,
    teams integer[] NOT NULL DEFAULT '{}',
    PRIMARY KEY (bot, season, round)
);
CREATE TABLE IF NOT EXISTS public.btm_bot_seasons (
    bot text NOT NULL REFERENCES public.btm_bots (bot),
    season smallint NOT NULL,
    exact integer NOT NULL DEFAULT 0,
    results integer NOT NULL DEFAULT 0,
    played integer NOT NULL DEFAULT 0,
    model_exact integer NOT NULL DEFAULT 0,
    model_results integer NOT NULL DEFAULT 0,
    xi_correct integer NOT NULL DEFAULT 0,
    xi_played integer NOT NULL DEFAULT 0,
    xi_model integer NOT NULL DEFAULT 0,
    teams integer[] NOT NULL DEFAULT '{}',
    PRIMARY KEY (bot, season)
);
CREATE TABLE IF NOT EXISTS public.btm_bot_done (
    fixture_id integer PRIMARY KEY,
    done_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS public.btm_bot_xi_done (
    fixture_id integer NOT NULL,
    team_id integer NOT NULL,
    done_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (fixture_id, team_id)
);

ALTER TABLE public.btm_bots ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.btm_bot_rounds ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.btm_bot_seasons ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.btm_bot_done ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.btm_bot_xi_done ENABLE ROW LEVEL SECURITY;

-- The leaderboard's rating (see 20261130_btm_board.sql): the mean of three accuracies, each pulled
-- toward the average as if there were also 3 average XIs and 10 average score picks, times up to
-- +10% for different teams picked an XI for
CREATE OR REPLACE FUNCTION public.btm_rating(p_xi_correct integer, p_xi_played integer, p_results integer, p_exact integer,
                                             p_played integer, p_teams integer, p_px numeric, p_pr numeric, p_pe numeric)
RETURNS numeric LANGUAGE sql IMMUTABLE SET search_path = '' AS $$
    SELECT pg_catalog.round(100 * (
               (coalesce(p_xi_correct, 0) + 33 * p_px) / (11 * coalesce(p_xi_played, 0) + 33)
             + (coalesce(p_results, 0) + 10 * p_pr) / (coalesce(p_played, 0) + 10)
             + (coalesce(p_exact, 0) + 10 * p_pe) / (coalesce(p_played, 0) + 10)) / 3
             * (1 + LEAST(0.10, 0.01 * GREATEST(coalesce(p_teams, 0) - 1, 0))), 1);
$$;

-- The averages a season's (p_round null) or round's ratings are pulled toward: the players' (the
-- model's starting figures before anyone has played)
CREATE OR REPLACE FUNCTION public.btm_board_avg(p_season smallint, p_round integer)
RETURNS TABLE (px numeric, pr numeric, pe numeric) LANGUAGE sql STABLE SET search_path = '' AS $$
    SELECT coalesce((SELECT pg_catalog.sum(x.correct)::numeric / NULLIF(11 * pg_catalog.sum(x.played), 0)
                     FROM (SELECT t.correct, t.played FROM public.btm_xi_seasons t WHERE p_round IS NULL AND t.season = p_season
                           UNION ALL
                           SELECT t.correct, t.played FROM public.btm_xi_rounds t
                           WHERE p_round IS NOT NULL AND t.season = p_season AND t.round = p_round) x), 0.70),
           coalesce((SELECT pg_catalog.sum(s.results)::numeric / NULLIF(pg_catalog.sum(s.played), 0)
                     FROM (SELECT t.results, t.played FROM public.btm_seasons t WHERE p_round IS NULL AND t.season = p_season
                           UNION ALL
                           SELECT t.results, t.played FROM public.btm_rounds t
                           WHERE p_round IS NOT NULL AND t.season = p_season AND t.round = p_round) s), 0.50),
           coalesce((SELECT pg_catalog.sum(s.exact)::numeric / NULLIF(pg_catalog.sum(s.played), 0)
                     FROM (SELECT t.exact, t.played FROM public.btm_seasons t WHERE p_round IS NULL AND t.season = p_season
                           UNION ALL
                           SELECT t.exact, t.played FROM public.btm_rounds t
                           WHERE p_round IS NOT NULL AND t.season = p_season AND t.round = p_round) s), 0.10);
$$;

-- Every player's figures and rating (as in 20261130_btm_board.sql, now through btm_rating and
-- btm_board_avg: the same answers)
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
    who AS (SELECT x.user_id FROM xi x UNION SELECT s.user_id FROM sc s)
    SELECT w.user_id,
           public.btm_rating(x.correct, x.played, s.results, s.exact, s.played, pg_catalog.cardinality(x.teams), a.px, a.pr, a.pe),
           coalesce(x.correct, 0), coalesce(x.played, 0), coalesce(x.model, 0),
           coalesce(s.exact, 0), coalesce(s.results, 0), coalesce(s.played, 0),
           coalesce(s.model_exact, 0), coalesce(s.model_results, 0),
           coalesce(pg_catalog.cardinality(x.teams), 0)
    FROM who w CROSS JOIN public.btm_board_avg(p_season, p_round) a
    LEFT JOIN xi x ON x.user_id = w.user_id
    LEFT JOIN sc s ON s.user_id = w.user_id;
$$;

-- A bot's score for a match
CREATE OR REPLACE FUNCTION public.btm_bot_pick(p_bot text, p_fixture integer)
RETURNS TABLE (home integer, away integer) LANGUAGE sql IMMUTABLE SET search_path = '' AS $$
    SELECT CASE p_bot WHEN 'home' THEN 1 WHEN 'draw' THEN 1
                      ELSE (ARRAY[1, 1, 0])[1 + pg_catalog.get_byte(pg_catalog.decode(pg_catalog.md5('coin-' || p_fixture), 'hex'), 0) % 3] END,
           CASE p_bot WHEN 'home' THEN 0 WHEN 'draw' THEN 1
                      ELSE (ARRAY[0, 1, 1])[1 + pg_catalog.get_byte(pg_catalog.decode(pg_catalog.md5('coin-' || p_fixture), 'hex'), 0) % 3] END;
$$;

-- A bot's XI for a team: only what was known before kick-off (the squad is the club's list)
CREATE OR REPLACE FUNCTION public.btm_bot_xi(p_bot text, p_fixture integer, p_team integer, p_kickoff timestamptz)
RETURNS integer[] LANGUAGE sql STABLE SET search_path = '' AS $$
    SELECT CASE p_bot
        WHEN 'home' THEN (
            SELECT p.ids FROM (
                SELECT f.kickoff, public.btm_xi_started(f.fixture_id, p_team) AS ids
                FROM public.fixtures f
                WHERE (f.home_team_id = p_team OR f.away_team_id = p_team) AND f.kickoff < p_kickoff
                  AND f.status_short IN ('FT', 'AET', 'PEN')
                ORDER BY f.kickoff DESC LIMIT 5) p
            WHERE p.ids IS NOT NULL ORDER BY p.kickoff DESC LIMIT 1)
        WHEN 'draw' THEN (
            SELECT pg_catalog.array_agg(q.player_id ORDER BY q.player_id) FROM (
                SELECT fp.player_id FROM public.fixture_players fp JOIN public.fixtures f ON f.fixture_id = fp.fixture_id
                WHERE fp.team_id = p_team AND fp.started AND f.kickoff < p_kickoff AND f.kickoff > p_kickoff - interval '365 days'
                GROUP BY fp.player_id ORDER BY pg_catalog.count(*) DESC, fp.player_id LIMIT 11) q)
        ELSE (
            SELECT pg_catalog.array_agg(q.player_id ORDER BY q.player_id) FROM (
                SELECT s.player_id FROM public.team_squads s WHERE s.team_id = p_team
                ORDER BY pg_catalog.md5(p_fixture || '-' || s.player_id) LIMIT 11) q)
        END;
$$;

-- For the jobs (every match-day run, after btm_xi_score). Returns how many matches and XIs it scored.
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
        SELECT bt.bot, b.season, b.round,
               public.btm_points(p.home, p.away, (m.data->>7)::integer, (m.data->>8)::integer) AS points, b.points AS model
        FROM fresh f JOIN public.btm_model b ON b.fixture_id = f.fixture_id
        JOIN site.matches m ON m.fixture_id = f.fixture_id
        CROSS JOIN public.btm_bots bt CROSS JOIN LATERAL public.btm_bot_pick(bt.bot, f.fixture_id) p),
    by_round AS (
        SELECT k.bot, k.season, k.round,
               pg_catalog.count(*) FILTER (WHERE k.points = 3)::integer AS exact,
               pg_catalog.count(*) FILTER (WHERE k.points >= 1)::integer AS results,
               pg_catalog.count(*)::integer AS played,
               pg_catalog.count(*) FILTER (WHERE k.model = 3)::integer AS model_exact,
               pg_catalog.count(*) FILTER (WHERE k.model >= 1)::integer AS model_results
        FROM picks k WHERE k.points IS NOT NULL GROUP BY 1, 2, 3),
    rounds AS (
        INSERT INTO public.btm_bot_rounds AS t (bot, season, round, exact, results, played, model_exact, model_results)
        SELECT * FROM by_round
        ON CONFLICT (bot, season, round) DO UPDATE SET exact = t.exact + EXCLUDED.exact, results = t.results + EXCLUDED.results,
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
        SELECT bt.bot, b.season, b.round, b.team_id,
               public.btm_xi_hits(public.btm_bot_xi(bt.bot, f.fixture_id, f.team_id, m.kickoff), b.started) AS correct,
               b.points AS model
        FROM fresh f JOIN public.btm_xi_model b ON b.fixture_id = f.fixture_id AND b.team_id = f.team_id
        JOIN site.matches m ON m.fixture_id = f.fixture_id
        CROSS JOIN public.btm_bots bt),
    by_round AS (
        SELECT k.bot, k.season, k.round, pg_catalog.sum(k.correct)::integer AS xi_correct, pg_catalog.count(*)::integer AS xi_played,
               pg_catalog.sum(k.model)::integer AS xi_model, pg_catalog.array_agg(DISTINCT k.team_id ORDER BY k.team_id) AS teams
        FROM picks k WHERE k.correct IS NOT NULL GROUP BY 1, 2, 3),
    rounds AS (
        INSERT INTO public.btm_bot_rounds AS t (bot, season, round, xi_correct, xi_played, xi_model, teams)
        SELECT * FROM by_round
        ON CONFLICT (bot, season, round) DO UPDATE SET xi_correct = t.xi_correct + EXCLUDED.xi_correct,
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
            -- [starters right, XIs, exact, right results, matches, teams]
            'model', (SELECT pg_catalog.jsonb_build_array(x.correct, x.played, s.exact, s.results, s.played, x.teams)
                      FROM mxi x, msc s),
            -- [name, line, rating, starters right, XIs, the model's starters on them, exact, right
            --  results, matches, the model's exact, the model's results, teams]: rated as players are
            'bots', coalesce((SELECT pg_catalog.jsonb_agg(pg_catalog.jsonb_build_array(b.name, b.line,
                        public.btm_rating(b.xi_correct, b.xi_played, b.results, b.exact, b.played, pg_catalog.cardinality(b.teams), a.px, a.pr, a.pe),
                        b.xi_correct, b.xi_played, b.xi_model, b.exact, b.results, b.played, b.model_exact, b.model_results,
                        pg_catalog.cardinality(b.teams)) ORDER BY b.name)
                    FROM bots b CROSS JOIN public.btm_board_avg(v_season, p_round) a), '[]'::jsonb)));
END; $$;

-- As in 20261123_beat_the_model.sql, and the bots' names can't be taken
CREATE OR REPLACE FUNCTION public.btm_set_name(p_name text) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    v_me uuid := auth.uid();
    v_name text := pg_catalog.btrim(p_name);
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF v_me IS NULL OR coalesce((auth.jwt()->>'is_anonymous')::boolean, false) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Sign in to play');
    END IF;
    IF v_name IS NULL OR v_name !~ '^[A-Za-z0-9][A-Za-z0-9 ._-]{1,18}[A-Za-z0-9._-]$' THEN
        RETURN pg_catalog.jsonb_build_object('ok', false,
            'error', '3 to 20 letters or numbers (spaces, dots, dashes and underscores allowed)');
    END IF;
    IF EXISTS (SELECT 1 FROM public.btm_players p WHERE pg_catalog.lower(p.display_name) = pg_catalog.lower(v_name)
               AND p.user_id <> v_me)
       OR EXISTS (SELECT 1 FROM public.btm_bots b WHERE pg_catalog.lower(b.name) = pg_catalog.lower(v_name)) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'That name is taken');
    END IF;
    INSERT INTO public.btm_players (user_id, display_name) VALUES (v_me, v_name)
    ON CONFLICT (user_id) DO UPDATE SET display_name = EXCLUDED.display_name;
    RETURN pg_catalog.jsonb_build_object('ok', true, 'name', v_name);
EXCEPTION WHEN unique_violation THEN
    RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'That name is taken');
END; $$;

-- Shut to the public key, signed-in callers and the service key: the board and the name are reached
-- through btm_board and btm_set_name, granted as before
DO $$ DECLARE r text; BEGIN
    FOREACH r IN ARRAY ARRAY['anon', 'authenticated', 'service_role'] LOOP
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
            EXECUTE format('REVOKE ALL ON public.btm_bots, public.btm_bot_rounds, public.btm_bot_seasons, public.btm_bot_done, public.btm_bot_xi_done FROM %I', r);
            EXECUTE format('REVOKE ALL ON FUNCTION public.btm_rating(integer, integer, integer, integer, integer, integer, numeric, numeric, numeric), public.btm_board_avg(smallint, integer), public.btm_board_rows(smallint, integer), public.btm_bot_pick(text, integer), public.btm_bot_xi(text, integer, integer, timestamptz), public.btm_bot_score() FROM %I', r);
        END IF;
    END LOOP;
END; $$;
REVOKE ALL ON FUNCTION public.btm_rating(integer, integer, integer, integer, integer, integer, numeric, numeric, numeric) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_board_avg(smallint, integer) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_board_rows(smallint, integer) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_bot_pick(text, integer) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_bot_xi(text, integer, integer, timestamptz) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_bot_score() FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_board(integer) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_set_name(text) FROM PUBLIC;
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        REVOKE ALL ON FUNCTION public.btm_board(integer), public.btm_set_name(text) FROM anon;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        GRANT EXECUTE ON FUNCTION public.btm_board(integer), public.btm_set_name(text) TO authenticated;
    END IF;
END; $$;

COMMIT;
