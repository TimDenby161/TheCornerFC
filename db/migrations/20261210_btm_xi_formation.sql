-- Repeatable. Applied 2026-12-10 to staging; not yet to production.
-- Beat the Model line-ups (T-135, owner's decision 2026-12-10: "save it with the XI"): a player
-- picks an XI on a pitch in a formation of their choice (the club's usual one first) and drags each
-- player into a position. The formation is saved with the XI ('4-3-3', back to front, the keeper
-- not counted), and the 11 ids are kept in the order given: the keeper, then each line from the
-- back, left to right, so the XI is drawn the same on every device and beside the model's after
-- the match. Scoring is unchanged (a point a correct starter, wherever he was placed): every reader
-- of btm_xi_picks.players uses it as a set (btm_xi_hits). An XI saved without a formation (before
-- this, or by the page before it sends one) is placed by the page by position group.
-- btm_xi_pick gains p_formation with a default, so the site's call with three arguments still
-- works until the new page is deployed. Size: a few bytes a pick. Also in db/schema.sql.
BEGIN;

ALTER TABLE public.btm_xi_picks ADD COLUMN IF NOT EXISTS formation text;
ALTER TABLE public.btm_xi_picks DROP CONSTRAINT IF EXISTS btm_xi_picks_formation_check;
ALTER TABLE public.btm_xi_picks ADD CONSTRAINT btm_xi_picks_formation_check
    CHECK (formation IS NULL OR formation ~ '^[1-6](-[1-6]){1,4}$');

DROP FUNCTION IF EXISTS public.btm_xi_pick(integer, integer, integer[]);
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

-- The round as before, with each XI's formation beside it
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
            WHERE m.league_id = 39 AND public.btm_season_of(m.kickoff) = v_season
              AND pg_catalog.substring(m.data->>3, '(\d+)\s*$')::integer = v_round), '[]'::jsonb));
END; $$;

REVOKE ALL ON FUNCTION public.btm_xi_pick(integer, integer, integer[], text) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_xi_round(integer) FROM PUBLIC;
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        REVOKE ALL ON FUNCTION public.btm_xi_round(integer), public.btm_xi_pick(integer, integer, integer[], text) FROM anon;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        GRANT EXECUTE ON FUNCTION public.btm_xi_round(integer), public.btm_xi_pick(integer, integer, integer[], text) TO authenticated;
    END IF;
END; $$;

COMMIT;

NOTIFY pgrst, 'reload schema';      -- the Data API sees the new argument straight away
