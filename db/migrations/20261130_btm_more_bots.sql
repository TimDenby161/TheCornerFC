-- Repeatable. Applied 2026-11-30 to staging; production waiting.
-- Six more labelled bots on Beat the Model's leaderboard (owner, 2026-11-30: "make 6 labeled bots").
-- Like Coin Flip Colin, Home Banker Hal and Draw Merchant Dee (20261130_btm_bots.sql), each is tagged
-- "bot" with a line saying its rule, plays every match and XI by that rule, is rated as players are
-- and takes no place. Their rules use results and line-ups from before kick-off only; Yasmin and Vic
-- pick from the club's current squad list (team_squads, refreshed nightly), which holds no result.
--
--   Form Frank       scores: backs the side with more points from its last five finished games 2-1
--                    (1-1 if level); XIs: the 11 who started most in those five games.
--   Big Six Barry    scores: backs Arsenal, Chelsea, Liverpool, Manchester City, Manchester United or
--                    Tottenham 2-0 against anyone else (1-1 when both or neither are); XIs: the 11
--                    who started most in the team's last ten games.
--   Goal-Fest Gary   scores: 2-2; XIs: the team's XI from two games ago.
--   Away Day Ali     scores: 0-1 (the away side 1-0); XIs: the 11 with the most minutes in the year
--                    before kick-off.
--   Youth Yasmin     scores: 2-1 to the home side; XIs: the 11 youngest in the current squad.
--   Veteran Vic      scores: 0-0; XIs: the 11 oldest in the current squad.
--
-- btm_bot_pick and btm_bot_xi are rewritten with the new rules (Colin's, Hal's and Dee's are
-- unchanged); btm_bot_pick now reads the match's clubs and kick-off, so it is STABLE rather than
-- IMMUTABLE. btm_bot_score() needs no change: it scores every bot in btm_bots. The six new bots are
-- scored here for the matches and XIs the first three already have (only when they have no figures
-- yet, so running this twice adds nothing). Nothing here is reachable by the public key. Also in
-- db/schema.sql.
BEGIN;

INSERT INTO public.btm_bots (bot, name, line) VALUES
    ('form', 'Form Frank', 'Backs the side with more points from its last five games, 2-1, and picks the 11 who started most in those five.'),
    ('big', 'Big Six Barry', 'Backs Arsenal, Chelsea, Liverpool, City, United or Spurs 2-0 against anyone else, and picks the 11 who started most in the last ten.'),
    ('goals', 'Goal-Fest Gary', 'Calls 2-2 every time, and picks the XI from two games ago.'),
    ('away', 'Away Day Ali', 'Backs the away side 1-0 every time, and picks the 11 with the most minutes this year.'),
    ('young', 'Youth Yasmin', 'Calls a 2-1 home win every time, and picks the 11 youngest in the current squad.'),
    ('old', 'Veteran Vic', 'Calls 0-0 every time, and picks the 11 oldest in the current squad.')
ON CONFLICT (bot) DO UPDATE SET name = EXCLUDED.name, line = EXCLUDED.line;

-- A team's points from its last five finished games before a kick-off (3 a win, 1 a draw)
CREATE OR REPLACE FUNCTION public.btm_bot_form(p_team integer, p_kickoff timestamptz) RETURNS integer
LANGUAGE sql STABLE SET search_path = '' AS $$
    SELECT coalesce(pg_catalog.sum(CASE WHEN x.gf > x.ga THEN 3 WHEN x.gf = x.ga THEN 1 ELSE 0 END), 0)::integer
    FROM (SELECT CASE WHEN f.home_team_id = p_team THEN f.home_goals ELSE f.away_goals END AS gf,
                 CASE WHEN f.home_team_id = p_team THEN f.away_goals ELSE f.home_goals END AS ga
          FROM public.fixtures f
          WHERE (f.home_team_id = p_team OR f.away_team_id = p_team) AND f.kickoff < p_kickoff
            AND f.status_short IN ('FT', 'AET', 'PEN') AND f.home_goals IS NOT NULL AND f.away_goals IS NOT NULL
          ORDER BY f.kickoff DESC LIMIT 5) x;
$$;

-- A bot's score for a match
CREATE OR REPLACE FUNCTION public.btm_bot_pick(p_bot text, p_fixture integer)
RETURNS TABLE (home integer, away integer) LANGUAGE sql STABLE SET search_path = '' AS $$
    WITH c AS (SELECT pg_catalog.get_byte(pg_catalog.decode(pg_catalog.md5('coin-' || p_fixture), 'hex'), 0) % 3 AS r),
    m AS (SELECT f.home_team_id AS h, f.away_team_id AS a, f.kickoff AS k FROM public.fixtures f WHERE f.fixture_id = p_fixture),
    x AS (
        SELECT CASE WHEN p_bot = 'form' THEN public.btm_bot_form(m.h, m.k) END AS fh,
               CASE WHEN p_bot = 'form' THEN public.btm_bot_form(m.a, m.k) END AS fa,
               m.h = ANY (ARRAY[33, 40, 42, 47, 49, 50]) AS bh,
               m.a = ANY (ARRAY[33, 40, 42, 47, 49, 50]) AS ba
        FROM m)
    SELECT CASE p_bot
               WHEN 'home' THEN 1 WHEN 'draw' THEN 1 WHEN 'goals' THEN 2 WHEN 'away' THEN 0
               WHEN 'young' THEN 2 WHEN 'old' THEN 0
               WHEN 'form' THEN CASE WHEN x.fh > x.fa THEN 2 ELSE 1 END
               WHEN 'big' THEN CASE WHEN x.bh AND NOT x.ba THEN 2 WHEN x.ba AND NOT x.bh THEN 0 ELSE 1 END
               ELSE (ARRAY[1, 1, 0])[1 + c.r] END,
           CASE p_bot
               WHEN 'home' THEN 0 WHEN 'draw' THEN 1 WHEN 'goals' THEN 2 WHEN 'away' THEN 1
               WHEN 'young' THEN 1 WHEN 'old' THEN 0
               WHEN 'form' THEN CASE WHEN x.fa > x.fh THEN 2 ELSE 1 END
               WHEN 'big' THEN CASE WHEN x.ba AND NOT x.bh THEN 2 WHEN x.bh AND NOT x.ba THEN 0 ELSE 1 END
               ELSE (ARRAY[0, 1, 1])[1 + c.r] END
    FROM c LEFT JOIN x ON true;
$$;

-- A bot's XI for a team: only line-ups from before kick-off, or the club's squad list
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
        WHEN 'goals' THEN (
            SELECT p.ids FROM (
                SELECT f.kickoff, public.btm_xi_started(f.fixture_id, p_team) AS ids
                FROM public.fixtures f
                WHERE (f.home_team_id = p_team OR f.away_team_id = p_team) AND f.kickoff < p_kickoff
                  AND f.status_short IN ('FT', 'AET', 'PEN')
                ORDER BY f.kickoff DESC LIMIT 6) p
            WHERE p.ids IS NOT NULL ORDER BY p.kickoff DESC OFFSET 1 LIMIT 1)
        WHEN 'draw' THEN (
            SELECT pg_catalog.array_agg(q.player_id ORDER BY q.player_id) FROM (
                SELECT fp.player_id FROM public.fixture_players fp JOIN public.fixtures f ON f.fixture_id = fp.fixture_id
                WHERE fp.team_id = p_team AND fp.started AND f.kickoff < p_kickoff AND f.kickoff > p_kickoff - interval '365 days'
                GROUP BY fp.player_id ORDER BY pg_catalog.count(*) DESC, fp.player_id LIMIT 11) q)
        WHEN 'away' THEN (
            SELECT pg_catalog.array_agg(q.player_id ORDER BY q.player_id) FROM (
                SELECT fp.player_id FROM public.fixture_players fp JOIN public.fixtures f ON f.fixture_id = fp.fixture_id
                WHERE fp.team_id = p_team AND f.kickoff < p_kickoff AND f.kickoff > p_kickoff - interval '365 days'
                GROUP BY fp.player_id ORDER BY pg_catalog.sum(fp.minutes) DESC, fp.player_id LIMIT 11) q)
        WHEN 'form' THEN (
            SELECT pg_catalog.array_agg(q.player_id ORDER BY q.player_id) FROM (
                SELECT fp.player_id FROM public.fixture_players fp
                WHERE fp.team_id = p_team AND fp.started AND fp.fixture_id IN (
                    SELECT f.fixture_id FROM public.fixtures f
                    WHERE (f.home_team_id = p_team OR f.away_team_id = p_team) AND f.kickoff < p_kickoff
                      AND f.status_short IN ('FT', 'AET', 'PEN')
                    ORDER BY f.kickoff DESC LIMIT 5)
                GROUP BY fp.player_id ORDER BY pg_catalog.count(*) DESC, fp.player_id LIMIT 11) q)
        WHEN 'big' THEN (
            SELECT pg_catalog.array_agg(q.player_id ORDER BY q.player_id) FROM (
                SELECT fp.player_id FROM public.fixture_players fp
                WHERE fp.team_id = p_team AND fp.started AND fp.fixture_id IN (
                    SELECT f.fixture_id FROM public.fixtures f
                    WHERE (f.home_team_id = p_team OR f.away_team_id = p_team) AND f.kickoff < p_kickoff
                      AND f.status_short IN ('FT', 'AET', 'PEN')
                    ORDER BY f.kickoff DESC LIMIT 10)
                GROUP BY fp.player_id ORDER BY pg_catalog.count(*) DESC, fp.player_id LIMIT 11) q)
        WHEN 'young' THEN (
            SELECT pg_catalog.array_agg(q.player_id ORDER BY q.player_id) FROM (
                SELECT s.player_id FROM public.team_squads s JOIN public.players p ON p.player_id = s.player_id
                WHERE s.team_id = p_team AND p.birth_date IS NOT NULL
                ORDER BY p.birth_date DESC, s.player_id LIMIT 11) q)
        WHEN 'old' THEN (
            SELECT pg_catalog.array_agg(q.player_id ORDER BY q.player_id) FROM (
                SELECT s.player_id FROM public.team_squads s JOIN public.players p ON p.player_id = s.player_id
                WHERE s.team_id = p_team AND p.birth_date IS NOT NULL
                ORDER BY p.birth_date, s.player_id LIMIT 11) q)
        ELSE (
            SELECT pg_catalog.array_agg(q.player_id ORDER BY q.player_id) FROM (
                SELECT s.player_id FROM public.team_squads s WHERE s.team_id = p_team
                ORDER BY pg_catalog.md5(p_fixture || '-' || s.player_id) LIMIT 11) q)
        END;
$$;

-- Score the six new bots for what the first three already have (once: only while they have no figures)
DO $$
DECLARE
    v_new text[] := ARRAY['form', 'big', 'goals', 'away', 'young', 'old'];
BEGIN
    IF EXISTS (SELECT 1 FROM public.btm_bot_seasons s WHERE s.bot = ANY (v_new))
       OR EXISTS (SELECT 1 FROM public.btm_bot_rounds r WHERE r.bot = ANY (v_new)) THEN
        RETURN;
    END IF;

    -- score picks, for every match already done for the bots
    WITH picks AS (
        SELECT bt.bot, b.season, b.round,
               public.btm_points(p.home, p.away, (m.data->>7)::integer, (m.data->>8)::integer) AS points, b.points AS model
        FROM public.btm_bot_done d JOIN public.btm_model b ON b.fixture_id = d.fixture_id
        JOIN site.matches m ON m.fixture_id = d.fixture_id
        CROSS JOIN public.btm_bots bt CROSS JOIN LATERAL public.btm_bot_pick(bt.bot, d.fixture_id) p
        WHERE bt.bot = ANY (v_new)),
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
        RETURNING 1)
    INSERT INTO public.btm_bot_seasons AS t (bot, season, exact, results, played, model_exact, model_results)
    SELECT r.bot, r.season, pg_catalog.sum(r.exact), pg_catalog.sum(r.results), pg_catalog.sum(r.played),
           pg_catalog.sum(r.model_exact), pg_catalog.sum(r.model_results)
    FROM by_round r GROUP BY 1, 2
    ON CONFLICT (bot, season) DO UPDATE SET exact = t.exact + EXCLUDED.exact, results = t.results + EXCLUDED.results,
        played = t.played + EXCLUDED.played, model_exact = t.model_exact + EXCLUDED.model_exact,
        model_results = t.model_results + EXCLUDED.model_results;

    -- XIs, for every team already done for the bots
    WITH picks AS (
        SELECT bt.bot, b.season, b.round, b.team_id,
               public.btm_xi_hits(public.btm_bot_xi(bt.bot, d.fixture_id, d.team_id, m.kickoff), b.started) AS correct,
               b.points AS model
        FROM public.btm_bot_xi_done d JOIN public.btm_xi_model b ON b.fixture_id = d.fixture_id AND b.team_id = d.team_id
        JOIN site.matches m ON m.fixture_id = d.fixture_id
        CROSS JOIN public.btm_bots bt
        WHERE bt.bot = ANY (v_new)),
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
        FROM by_round r, pg_catalog.unnest(r.teams) x GROUP BY 1, 2)
    INSERT INTO public.btm_bot_seasons AS t (bot, season, xi_correct, xi_played, xi_model, teams)
    SELECT s.bot, s.season, s.xi_correct, s.xi_played, s.xi_model, coalesce(tt.teams, '{}'::integer[])
    FROM by_season s LEFT JOIN season_teams tt ON tt.bot = s.bot AND tt.season = s.season
    ON CONFLICT (bot, season) DO UPDATE SET xi_correct = t.xi_correct + EXCLUDED.xi_correct,
        xi_played = t.xi_played + EXCLUDED.xi_played, xi_model = t.xi_model + EXCLUDED.xi_model,
        teams = public.btm_team_union(t.teams, EXCLUDED.teams);
END; $$;

DO $$ DECLARE r text; BEGIN
    FOREACH r IN ARRAY ARRAY['anon', 'authenticated', 'service_role'] LOOP
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
            EXECUTE format('REVOKE ALL ON FUNCTION public.btm_bot_form(integer, timestamptz), public.btm_bot_pick(text, integer), public.btm_bot_xi(text, integer, integer, timestamptz) FROM %I', r);
        END IF;
    END LOOP;
END; $$;
REVOKE ALL ON FUNCTION public.btm_bot_form(integer, timestamptz) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_bot_pick(text, integer) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_bot_xi(text, integer, integer, timestamptz) FROM PUBLIC;

COMMIT;
