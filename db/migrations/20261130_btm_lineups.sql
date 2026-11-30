-- Repeatable. Applied 2026-11-30 to staging; production waiting.
-- Beat the Model line-ups (T-117, owner's decisions 2026-11-30): signed-in accounts predict the
-- starting XI of as many of a Premier League round's teams as they like, 11 players each, from the
-- club's squad. Picks can be changed until they close, 90 minutes before kick-off (before the clubs
-- name their teams). The model plays too, with its predicted XI, which every player sees once picks
-- close (subscribers see it all week on the club pages, as before). Each XI scores 1 point per
-- correct starter; the table ranks players by starters beaten the model by: the sum, over their XIs,
-- of their correct starters minus the model's for the same team. Display names are Beat the Model's
-- (btm_players): one name for both games.
--
--   btm_xi_picks    one row per player, match and team: the 11 player ids. Never marked: a pick's
--                   points are worked out when read, from the frozen XIs below.
--   btm_xi_model    per match and team, frozen by btm_xi_score() at the first run after picks close:
--                   the model's XI (its last prospective capture before the close, else the current
--                   predicted XI; fewer than 11 when the model named fewer, and scored as it stands), then, once the match is finished, the XI that started and the
--                   model's points. scored marks it added to the totals.
--   btm_xi_rounds   each player's starters beaten the model by, correct starters, the model's
--                   correct starters on the same XIs, and XIs played, in a round.
--   btm_xi_seasons  the same for the season. Both are added to as XIs are scored, never rebuilt.
--
--   btm_xi_round(p_round)   a round's matches, each side with the caller's XI, the model's XI once
--                           picks have closed, and the XI that started once the match is finished.
--   btm_xi_squad(p_team)    a club's current squad (team_squads), each player with his position
--                           group, by group then name. Public: the club pages show squads already,
--                           and nothing in it is paid (no ranks, no model order). The site keeps one
--                           copy per club.
--   btm_xi_pick(p_fixture, p_team, p_players)   saves or replaces the caller's XI before the close.
--   btm_xi_table(p_round)   the top 50 of the season (p_round null) or of a round, and the caller's
--                           own row, by starters beaten the model by, then correct starters.
--   btm_xi_score()          for the jobs only (every match-day run, after btm_score): freezes the
--                           model's XI of each team whose picks have closed, then scores each frozen
--                           team whose match is finished and whose starting XI is known: one update
--                           of that team's row and one addition per player who picked it. With
--                           nothing to do it is three small reads. A rerun adds nothing twice.
--
-- The XI that started is the latest official line-up captured (official_lineup_snapshots, its
-- starters), else the match's player rows (fixture_players.started). A team needs 11 to be scored.
-- Size: about 200 bytes a pick; a player who picks every XI makes 760 a season (about 150 KB).
-- Leaving the site removes a player's rows (ON DELETE CASCADE). Nothing here is reachable by the
-- public key except btm_xi_squad, and an anonymous sign-in counts as signed out. Also in db/schema.sql.
BEGIN;

CREATE TABLE IF NOT EXISTS public.btm_xi_picks (
    user_id uuid NOT NULL REFERENCES auth.users (id) ON DELETE CASCADE,
    fixture_id integer NOT NULL,
    team_id integer NOT NULL,
    players integer[] NOT NULL CHECK (pg_catalog.cardinality(players) = 11),
    picked_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, fixture_id, team_id)
);
CREATE INDEX IF NOT EXISTS btm_xi_picks_team_idx ON public.btm_xi_picks (fixture_id, team_id);

CREATE TABLE IF NOT EXISTS public.btm_xi_model (
    fixture_id integer NOT NULL,
    team_id integer NOT NULL,
    season smallint NOT NULL,
    round smallint NOT NULL,
    players integer[] NOT NULL,
    taken_at timestamptz NOT NULL DEFAULT now(),
    started integer[],
    points smallint,
    scored boolean NOT NULL DEFAULT false,
    PRIMARY KEY (fixture_id, team_id)
);
CREATE INDEX IF NOT EXISTS btm_xi_model_unscored_idx ON public.btm_xi_model (fixture_id) WHERE NOT scored;
CREATE INDEX IF NOT EXISTS btm_xi_model_round_idx ON public.btm_xi_model (season, round);

CREATE TABLE IF NOT EXISTS public.btm_xi_rounds (
    season smallint NOT NULL,
    round smallint NOT NULL,
    user_id uuid NOT NULL REFERENCES auth.users (id) ON DELETE CASCADE,
    margin integer NOT NULL DEFAULT 0,
    correct integer NOT NULL DEFAULT 0,
    model integer NOT NULL DEFAULT 0,
    played integer NOT NULL DEFAULT 0,
    PRIMARY KEY (season, round, user_id)
);

CREATE TABLE IF NOT EXISTS public.btm_xi_seasons (
    season smallint NOT NULL,
    user_id uuid NOT NULL REFERENCES auth.users (id) ON DELETE CASCADE,
    margin integer NOT NULL DEFAULT 0,
    correct integer NOT NULL DEFAULT 0,
    model integer NOT NULL DEFAULT 0,
    played integer NOT NULL DEFAULT 0,
    PRIMARY KEY (season, user_id)
);

ALTER TABLE public.btm_xi_picks ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.btm_xi_model ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.btm_xi_rounds ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.btm_xi_seasons ENABLE ROW LEVEL SECURITY;

-- When picks for a match close: 90 minutes before kick-off
CREATE OR REPLACE FUNCTION public.btm_xi_close(p_kickoff timestamptz) RETURNS timestamptz
LANGUAGE sql IMMUTABLE SET search_path = '' AS $$
    SELECT p_kickoff - interval '90 minutes';
$$;

-- How many of a pick's players are in an XI
CREATE OR REPLACE FUNCTION public.btm_xi_hits(p_pick integer[], p_xi integer[]) RETURNS smallint
LANGUAGE sql IMMUTABLE SET search_path = '' AS $$
    SELECT CASE WHEN p_pick IS NULL OR p_xi IS NULL THEN NULL
                ELSE (SELECT pg_catalog.count(DISTINCT x)::smallint FROM pg_catalog.unnest(p_pick) x WHERE x = ANY (p_xi)) END;
$$;

-- The XI that started a match for a team: its latest official line-up's starters, else the match's
-- player rows, whichever first has 11. Null when neither does.
CREATE OR REPLACE FUNCTION public.btm_xi_started(p_fixture integer, p_team integer) RETURNS integer[]
LANGUAGE sql STABLE SET search_path = '' AS $$
    -- (each source counts only with 11: a short official list falls back to the player rows)
    SELECT coalesce(
        (SELECT CASE WHEN pg_catalog.cardinality(o.ids) = 11 THEN o.ids END FROM (
            SELECT pg_catalog.array_agg((e.v->>'player')::integer ORDER BY (e.v->>'player')::integer) AS ids
            FROM (SELECT l.players FROM public.official_lineup_snapshots l
                  WHERE l.fixture_id = p_fixture AND l.team_id = p_team
                  ORDER BY l.captured_at DESC, l.snapshot_id DESC LIMIT 1) l,
                 pg_catalog.jsonb_array_elements(l.players) e(v)
            WHERE (e.v->>'starter')::boolean) o),
        (SELECT CASE WHEN pg_catalog.cardinality(f.ids) = 11 THEN f.ids END FROM (
            SELECT pg_catalog.array_agg(fp.player_id ORDER BY fp.player_id) AS ids FROM public.fixture_players fp
            WHERE fp.fixture_id = p_fixture AND fp.team_id = p_team AND fp.started) f));
$$;

-- The model's XI for a team as picks close: its last prospective capture before the close, else
-- the current predicted XI
CREATE OR REPLACE FUNCTION public.btm_xi_model_now(p_fixture integer, p_team integer, p_close timestamptz) RETURNS integer[]
LANGUAGE sql STABLE SET search_path = '' AS $$
    SELECT coalesce(
        (SELECT pg_catalog.array_agg((e.v->>'player')::integer ORDER BY (e.v->>'player')::integer)
         FROM (SELECT s.players FROM public.lineup_prediction_snapshots s
               WHERE s.fixture_id = p_fixture AND s.team_id = p_team AND s.source = 'prospective'
                 AND s.captured_at < p_close
               ORDER BY s.captured_at DESC, s.snapshot_id DESC LIMIT 1) l,
              pg_catalog.jsonb_array_elements(l.players) e(v)
         WHERE (e.v->>'predicted_starter')::boolean),
        (SELECT pg_catalog.array_agg(pl.player_id ORDER BY pl.player_id) FROM public.predicted_lineups pl
         WHERE pl.fixture_id = p_fixture AND pl.team_id = p_team));
$$;

-- Player ids as [[id, name], ...] in the order given
CREATE OR REPLACE FUNCTION public.btm_xi_named(p_ids integer[]) RETURNS jsonb
LANGUAGE sql STABLE SET search_path = '' AS $$
    SELECT CASE WHEN p_ids IS NULL THEN NULL ELSE coalesce(
        (SELECT pg_catalog.jsonb_agg(pg_catalog.jsonb_build_array(i.id, coalesce(p.name, '')) ORDER BY i.n)
         FROM pg_catalog.unnest(p_ids) WITH ORDINALITY i(id, n) LEFT JOIN public.players p ON p.player_id = i.id),
        '[]'::jsonb) END;
$$;

CREATE OR REPLACE FUNCTION public.btm_xi_round(p_round integer DEFAULT NULL) RETURNS jsonb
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
    IF v_round IS NULL THEN
        -- as btm_round: the round holding the earliest unfinished match, among rounds of 5 or more
        SELECT r.round INTO v_round FROM (
            SELECT pg_catalog.substring(m.data->>3, '(\d+)\s*$')::integer AS round,
                   pg_catalog.count(*) AS n,
                   pg_catalog.min(m.kickoff) FILTER (WHERE (m.status IS NULL OR m.status NOT IN
                       ('FT', 'AET', 'PEN', 'PST', 'CANC', 'ABD', 'AWD', 'WO'))
                       AND m.kickoff > pg_catalog.now() - interval '1 day') AS first_open
            FROM site.matches m
            WHERE m.league_id = 39 AND public.btm_season_of(m.kickoff) = v_season
            GROUP BY 1) r
        WHERE r.round IS NOT NULL AND r.n >= 5 AND r.first_open IS NOT NULL
        ORDER BY r.first_open LIMIT 1;
    END IF;
    RETURN pg_catalog.jsonb_build_object('ok', true, 'season', v_season, 'round', v_round,
        'name', (SELECT p.display_name FROM public.btm_players p WHERE p.user_id = v_me),
        'matches', coalesce((
            SELECT pg_catalog.jsonb_agg(pg_catalog.jsonb_build_object(
                'id', m.fixture_id, 'kickoff', m.kickoff, 'close', public.btm_xi_close(m.kickoff),
                'home', m.home_id, 'away', m.away_id, 'status', m.status,
                'sides', (SELECT pg_catalog.jsonb_object_agg(t.team_id::text, pg_catalog.jsonb_build_object(
                    'pick', public.btm_xi_named(k.players),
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
            WHERE m.league_id = 39 AND public.btm_season_of(m.kickoff) = v_season
              AND pg_catalog.substring(m.data->>3, '(\d+)\s*$')::integer = v_round), '[]'::jsonb));
END; $$;

CREATE OR REPLACE FUNCTION public.btm_xi_squad(p_team integer) RETURNS jsonb
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
    -- [[id, name, group], ...]: group G, D, M or F from the player's latest season's position
    SELECT coalesce(pg_catalog.jsonb_agg(pg_catalog.jsonb_build_array(q.player_id, q.name, q.grp)
                                         ORDER BY pg_catalog.strpos('GDMF', q.grp), q.name), '[]'::jsonb)
    FROM (SELECT s.player_id, p.name,
                 coalesce((SELECT CASE pg_catalog.left(ps.position, 1) WHEN 'G' THEN 'G' WHEN 'D' THEN 'D'
                                                                       WHEN 'A' THEN 'F' WHEN 'F' THEN 'F' ELSE 'M' END
                           FROM public.player_seasons ps WHERE ps.player_id = s.player_id AND ps.position IS NOT NULL
                           ORDER BY ps.season DESC, (ps.team_id = p_team) DESC, ps.minutes DESC NULLS LAST LIMIT 1), 'M') AS grp
          FROM public.team_squads s JOIN public.players p ON p.player_id = s.player_id
          WHERE s.team_id = p_team) q;
$$;

CREATE OR REPLACE FUNCTION public.btm_xi_pick(p_fixture integer, p_team integer, p_players integer[]) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    v_me uuid := auth.uid();
    m site.matches;
    v_ids integer[];
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF v_me IS NULL OR coalesce((auth.jwt()->>'is_anonymous')::boolean, false) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Sign in to play');
    END IF;
    SELECT * INTO m FROM site.matches x WHERE x.fixture_id = p_fixture AND x.league_id = 39;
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
    SELECT pg_catalog.array_agg(DISTINCT x ORDER BY x) INTO v_ids FROM pg_catalog.unnest(p_players) x WHERE x IS NOT NULL;
    IF pg_catalog.cardinality(v_ids) IS DISTINCT FROM 11 THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Pick 11 different players');
    END IF;
    IF (SELECT pg_catalog.count(*) FROM public.team_squads s WHERE s.team_id = p_team AND s.player_id = ANY (v_ids)) <> 11 THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Pick players from the club''s squad');
    END IF;
    INSERT INTO public.btm_xi_picks AS k (user_id, fixture_id, team_id, players) VALUES (v_me, p_fixture, p_team, v_ids)
    ON CONFLICT (user_id, fixture_id, team_id) DO UPDATE SET players = EXCLUDED.players, picked_at = pg_catalog.now();
    RETURN pg_catalog.jsonb_build_object('ok', true, 'pick', public.btm_xi_named(v_ids));
END; $$;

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
            FROM public.btm_xi_rounds t WHERE p_round IS NOT NULL AND t.season = v_season AND t.round = p_round),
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

-- For the jobs (every match-day run, after btm_score). Returns how many XIs it added to the totals.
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

    -- 2. Record the XI that started each frozen team of a finished match and the model's points,
    -- and add each pick of those teams to its player's round and season: one statement, so a team
    -- is marked and its picks added together, and a rerun finds nothing new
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
        SELECT k.user_id, f.season, f.round, public.btm_xi_hits(k.players, f.started) AS correct, f.points AS model
        FROM marked f JOIN public.btm_xi_picks k ON k.fixture_id = f.fixture_id AND k.team_id = f.team_id),
    by_round AS (
        SELECT p.season, p.round, p.user_id, pg_catalog.sum(p.correct - p.model)::integer AS margin,
               pg_catalog.sum(p.correct)::integer AS correct, pg_catalog.sum(p.model)::integer AS model,
               pg_catalog.count(*)::integer AS played
        FROM picks p GROUP BY 1, 2, 3),
    rounds AS (
        INSERT INTO public.btm_xi_rounds AS t (season, round, user_id, margin, correct, model, played)
        SELECT * FROM by_round
        ON CONFLICT (season, round, user_id) DO UPDATE SET margin = t.margin + EXCLUDED.margin,
            correct = t.correct + EXCLUDED.correct, model = t.model + EXCLUDED.model, played = t.played + EXCLUDED.played
        RETURNING 1),
    seasons AS (
        INSERT INTO public.btm_xi_seasons AS t (season, user_id, margin, correct, model, played)
        SELECT r.season, r.user_id, pg_catalog.sum(r.margin), pg_catalog.sum(r.correct), pg_catalog.sum(r.model),
               pg_catalog.sum(r.played)
        FROM by_round r GROUP BY 1, 2
        ON CONFLICT (season, user_id) DO UPDATE SET margin = t.margin + EXCLUDED.margin,
            correct = t.correct + EXCLUDED.correct, model = t.model + EXCLUDED.model, played = t.played + EXCLUDED.played
        RETURNING 1)
    -- (rounds and seasons run whether read or not: data-changing WITH parts always do)
    SELECT pg_catalog.count(*)::integer INTO added FROM marked;
    RETURN added;
END; $$;

-- Shut to the public key, signed-in callers and the service key, apart from the functions players
-- use (btm_xi_score is for the jobs, which connect as the database owner); the squad list is public
DO $$ DECLARE r text; BEGIN
    FOREACH r IN ARRAY ARRAY['anon', 'authenticated', 'service_role'] LOOP
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
            EXECUTE format('REVOKE ALL ON public.btm_xi_picks, public.btm_xi_model, public.btm_xi_rounds, public.btm_xi_seasons FROM %I', r);
            EXECUTE format('REVOKE ALL ON FUNCTION public.btm_xi_score() FROM %I', r);
            EXECUTE format('REVOKE ALL ON FUNCTION public.btm_xi_close(timestamptz), public.btm_xi_hits(integer[], integer[]), public.btm_xi_started(integer, integer), public.btm_xi_model_now(integer, integer, timestamptz), public.btm_xi_named(integer[]) FROM %I', r);
        END IF;
    END LOOP;
END; $$;
REVOKE ALL ON FUNCTION public.btm_xi_score() FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_xi_close(timestamptz) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_xi_hits(integer[], integer[]) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_xi_started(integer, integer) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_xi_model_now(integer, integer, timestamptz) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_xi_named(integer[]) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_xi_round(integer) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_xi_squad(integer) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_xi_pick(integer, integer, integer[]) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_xi_table(integer) FROM PUBLIC;
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        REVOKE ALL ON FUNCTION public.btm_xi_round(integer), public.btm_xi_pick(integer, integer, integer[]),
                               public.btm_xi_table(integer) FROM anon;
        GRANT EXECUTE ON FUNCTION public.btm_xi_squad(integer) TO anon;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        GRANT EXECUTE ON FUNCTION public.btm_xi_round(integer), public.btm_xi_pick(integer, integer, integer[]),
                                  public.btm_xi_table(integer), public.btm_xi_squad(integer) TO authenticated;
    END IF;
END; $$;

COMMIT;
