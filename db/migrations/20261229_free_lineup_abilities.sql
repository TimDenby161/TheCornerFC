-- Repeatable. Applied to staging and production 2026-12-29.
-- The round's free match shows all 22 Abilities (owner, 2026-12-29: "open all 22 ratings in the free
-- match"). The page had shown visitors the rank over a player's last 20 games there, which isn't the
-- number on his own page (98 against 90); with that gone, anyone outside the free players had none.
--   site_lineups(fixture)  as 20261222's, with one more key, "ability": {player: number} for the one free
--                          match (site.free_lineup_fixture) when the visitor isn't entitled, else null.
--                          One number each, for the position he is picked in: his other ranks, his page
--                          and every other match stay the subscribers'.
-- The site works with or without it (without: a dash for each player outside the free ones), so it can
-- be applied before or after the site's release.
-- Cost: 22 rows of site.players by their key, only for the free match and a visitor who isn't entitled
-- (the page keeps the signed-out answer 10 minutes). Nothing stored. Also in db/schema.sql.
BEGIN;

CREATE OR REPLACE FUNCTION public.site_lineups(p_fixture integer) RETURNS public."application/json"
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    -- the predicted XI of a match that hasn't kicked off is for the entitled (whole), and so is
    -- each player's rank in the line-ups of one that has (paid)
    paid boolean := site.entitled();
    whole boolean := paid
        OR coalesce((SELECT f.kickoff <= pg_catalog.now() FROM public.fixtures f WHERE f.fixture_id = p_fixture), true);
    free boolean := false;
BEGIN
    -- ... and one match a Premier League round is free for everyone (site.free_lineup_fixture);
    -- the ranks in a played match's line-ups (paid) stay the entitled's
    IF NOT whole THEN
        free := p_fixture IS NOT DISTINCT FROM site.free_lineup_fixture();
        whole := free;
    END IF;
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "no-cache"}]', true);
    RETURN (
        -- each position's role group (models/positions.py GROUPS), and the group beside it
        WITH groups(role, grp, near) AS (VALUES
            ('GK','GK',NULL), ('CB','CB',NULL), ('LB','FB','WB'), ('RB','FB','WB'), ('LWB','WB','FB'), ('RWB','WB','FB'),
            ('DM','DM',NULL), ('CM','CM',NULL), ('AM','AM',NULL), ('LW','W',NULL), ('RW','W',NULL), ('LM','W',NULL), ('RM','W',NULL), ('ST','ST',NULL))
        SELECT pg_catalog.json_build_object(
            'id', p_fixture,
            -- the predicted XI, in team-sheet order: keeper, defence right to left, midfield, attack
            'locked', NOT whole,
            'xi', CASE WHEN whole THEN (SELECT pg_catalog.json_object_agg(t.team_id, t.players) FROM (
                       SELECT pl.team_id, pg_catalog.json_agg(
                                  pg_catalog.json_build_array(pl.player_id, p.name, pl.position, pl.player_rank::float8,
                                      chances.probability)
                                  ORDER BY coalesce(pg_catalog.array_position(roles.sheet, pl.position), 99),
                                           coalesce(pl.player_rank, 0) DESC, pl.player_id) AS players
                       FROM public.predicted_lineups pl JOIN public.players p USING (player_id)
                       LEFT JOIN (
                           SELECT latest.team_id, (e.v->>'player')::integer AS player_id,
                                  (e.v->>'start_probability')::float8 AS probability
                           FROM (SELECT DISTINCT ON (s.team_id) s.team_id, s.players
                                 FROM public.lineup_prediction_snapshots s
                                 JOIN public.fixtures f ON f.fixture_id = s.fixture_id
                                 WHERE paid AND s.fixture_id = p_fixture AND s.source = 'prospective'
                                   AND f.kickoff > pg_catalog.now() AND s.effective_at = f.kickoff
                                 ORDER BY s.team_id, s.captured_at DESC, s.snapshot_id DESC) latest
                           CROSS JOIN LATERAL pg_catalog.jsonb_array_elements(latest.players) e(v)
                           WHERE (e.v->>'predicted_starter')::boolean
                       ) chances ON chances.team_id = pl.team_id AND chances.player_id = pl.player_id
                       WHERE pl.fixture_id = p_fixture GROUP BY pl.team_id) t) END,
            -- the free match, for a visitor who isn't entitled: each predicted starter's Ability in the
            -- position he is picked in, as a subscriber sees it (Lineups.RankIn on the site: his rank in
            -- that position or the full-back/wing-back one beside it when he plays there, else his Ability)
            'ability', CASE WHEN free THEN (SELECT pg_catalog.json_object_agg(pl.player_id, coalesce(
                           CASE WHEN EXISTS (SELECT 1 FROM groups g WHERE g.role = ANY (sp.plays) AND g.grp IN (slot.grp, slot.near))
                                THEN coalesce((sp.pos_ranks->>slot.grp)::float8, (sp.pos_ranks->>slot.near)::float8) END,
                           (sp.data->>3)::float8))
                       FROM public.predicted_lineups pl
                       JOIN site.players sp ON sp.player_id = pl.player_id
                       LEFT JOIN groups slot ON slot.role = pl.position
                       WHERE pl.fixture_id = p_fixture) END,
            -- the XI that started a finished match on the site, each player with his rank going into it
            'actual', (SELECT pg_catalog.json_object_agg(t.team_id, t.players) FROM (
                       SELECT x.team_id, pg_catalog.json_agg(
                                  pg_catalog.json_build_array(x.player_id, p.name, x.role, CASE WHEN paid THEN coalesce(r.player_rank, p.current_rank)::float8 END)
                                  ORDER BY coalesce(pg_catalog.array_position(roles.sheet, x.role), 99),
                                           coalesce(r.player_rank, p.current_rank, 0) DESC, x.player_id) AS players
                       FROM (SELECT DISTINCT ON (s.team_id, s.player_id) s.team_id, s.player_id, s.role
                             FROM (SELECT fp.team_id, fp.player_id,
                                          coalesce(fp.role, CASE fp.position WHEN 'G' THEN 'GK' WHEN 'D' THEN 'CB'
                                                                             WHEN 'M' THEN 'CM' WHEN 'F' THEN 'ST' END) AS role, 1 AS src
                                   FROM public.fixture_players fp WHERE fp.fixture_id = p_fixture AND fp.started
                                   UNION ALL
                                   SELECT fl.team_id, fl.player_id, fl.role, 2 FROM public.fixture_lineups fl WHERE fl.fixture_id = p_fixture) s
                             ORDER BY s.team_id, s.player_id, s.src) x
                       JOIN public.fixtures f ON f.fixture_id = p_fixture
                       JOIN public.players p ON p.player_id = x.player_id
                       LEFT JOIN public.fixture_player_ranks r ON r.fixture_id = p_fixture AND r.player_id = x.player_id
                       WHERE f.status_short IN ('FT', 'AET', 'PEN') AND f.kickoff > pg_catalog.now() - interval '21 days'
                       GROUP BY x.team_id) t),
            -- the XI the model predicted for it: its last capture before the team sheet was first seen
            'prematch', (SELECT pg_catalog.json_object_agg(t.team_id, t.players) FROM (
                       SELECT s.team_id, (SELECT pg_catalog.json_agg(pg_catalog.json_build_array(
                                                     (e.v->>'player')::int, coalesce(n.name, ''), e.v->>'role', CASE WHEN paid THEN (e.v->>'player_rating')::float8 END)
                                                 ORDER BY e.i)
                                          FROM pg_catalog.jsonb_array_elements(s.players) WITH ORDINALITY e(v, i)
                                          LEFT JOIN public.players n ON n.player_id = (e.v->>'player')::int
                                          WHERE (e.v->>'predicted_starter')::boolean) AS players
                       FROM (SELECT DISTINCT ON (s.team_id) s.team_id, s.players
                             FROM public.lineup_prediction_snapshots s JOIN public.fixtures f ON f.fixture_id = s.fixture_id
                             WHERE s.fixture_id = p_fixture AND s.source = 'prospective'
                               AND f.status_short IN ('FT', 'AET', 'PEN') AND f.kickoff > pg_catalog.now() - interval '21 days'
                               AND s.captured_at < coalesce((SELECT min(o.captured_at) FROM public.official_lineup_snapshots o
                                                             WHERE o.fixture_id = s.fixture_id AND o.team_id = s.team_id
                                                               AND o.effective_at = s.effective_at), 'infinity'::timestamptz)
                             ORDER BY s.team_id, s.captured_at DESC, s.snapshot_id DESC) s) t
                       WHERE t.players IS NOT NULL))
        FROM (SELECT ARRAY['GK','RB','RWB','CB','LB','LWB','DM','CM','RM','LM','AM','RW','LW','ST'] AS sheet) roles
    );
END; $$;

REVOKE ALL ON FUNCTION public.site_lineups(integer) FROM PUBLIC;
DO $$ DECLARE r text; BEGIN
    FOREACH r IN ARRAY ARRAY['anon','authenticated'] LOOP
        IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname=r) THEN
            EXECUTE format('GRANT EXECUTE ON FUNCTION public.site_lineups(integer) TO %I', r);
        END IF;
    END LOOP;
END; $$;

COMMIT;

NOTIFY pgrst, 'reload schema';
