-- Repeatable. Applied to staging 2026-12-22; production waiting for the owner.
-- One predicted XI free each Premier League round (owner, 2026-12-22: give one XI away each round so
-- a visitor can try the line-ups before the trial). The free match is the round's biggest: of the
-- next Premier League round's matches still to kick off that have a predicted XI for both clubs, the
-- one whose two predicted elevens have the highest average player rank added together (ties: the
-- earlier kick-off, then the lower fixture id). It changes only as the predicted elevens change.
--   site.free_lineup_fixture()  that match's fixture id, or null (no round with predictions ahead)
--   site_free_xi()              {"fixture": id or null}, for the page to know which match is free
--   site_lineups(fixture)       as before, with "locked": false and the XI for that one match too
-- Cost: two small reads of fixtures and predicted_lineups (one round, about 220 rows), only when a
-- visitor who isn't entitled asks for a match not yet kicked off, and once per 10 minutes for the page.
-- site_lineups is 20261217's (each starter's chance) with the free match added. Also in db/schema.sql.
BEGIN;

CREATE OR REPLACE FUNCTION site.free_lineup_fixture() RETURNS integer
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
    WITH nxt AS (
        SELECT f.season, f.round FROM public.fixtures f
        WHERE f.league_id = 39 AND f.kickoff > pg_catalog.now()
          AND EXISTS (SELECT 1 FROM public.predicted_lineups pl WHERE pl.fixture_id = f.fixture_id)
        ORDER BY f.kickoff, f.fixture_id LIMIT 1),
    round_matches AS (
        SELECT f.fixture_id, f.kickoff FROM public.fixtures f JOIN nxt ON f.season = nxt.season AND f.round IS NOT DISTINCT FROM nxt.round
        WHERE f.league_id = 39 AND f.kickoff > pg_catalog.now()),
    sides AS (
        SELECT pl.fixture_id, pl.team_id, pg_catalog.avg(pl.player_rank) AS strength
        FROM public.predicted_lineups pl JOIN round_matches rm ON rm.fixture_id = pl.fixture_id
        GROUP BY pl.fixture_id, pl.team_id)
    SELECT rm.fixture_id FROM round_matches rm JOIN sides s ON s.fixture_id = rm.fixture_id
    GROUP BY rm.fixture_id, rm.kickoff
    HAVING pg_catalog.count(*) = 2
    ORDER BY pg_catalog.sum(coalesce(s.strength, 0)) DESC, rm.kickoff, rm.fixture_id
    LIMIT 1
$$;
REVOKE ALL ON FUNCTION site.free_lineup_fixture() FROM PUBLIC;

CREATE OR REPLACE FUNCTION public.site_free_xi() RETURNS public."application/json"
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "no-cache"}]', true);
    RETURN pg_catalog.json_build_object('fixture', site.free_lineup_fixture());
END; $$;

CREATE OR REPLACE FUNCTION public.site_lineups(p_fixture integer) RETURNS public."application/json"
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    -- the predicted XI of a match that hasn't kicked off is for the entitled (whole), and so is
    -- each player's rank in the line-ups of one that has (paid)
    paid boolean := site.entitled();
    whole boolean := paid
        OR coalesce((SELECT f.kickoff <= pg_catalog.now() FROM public.fixtures f WHERE f.fixture_id = p_fixture), true);
BEGIN
    -- ... and one match a Premier League round is free for everyone (site.free_lineup_fixture);
    -- the ranks in a played match's line-ups (paid) stay the entitled's
    IF NOT whole THEN
        whole := p_fixture IS NOT DISTINCT FROM site.free_lineup_fixture();
    END IF;
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "no-cache"}]', true);
    RETURN (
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

REVOKE ALL ON FUNCTION public.site_free_xi() FROM PUBLIC;
REVOKE ALL ON FUNCTION public.site_lineups(integer) FROM PUBLIC;
DO $$ DECLARE r text; BEGIN
    FOREACH r IN ARRAY ARRAY['anon','authenticated'] LOOP
        IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname=r) THEN
            EXECUTE format('REVOKE ALL ON FUNCTION site.free_lineup_fixture() FROM %I', r);
            EXECUTE format('GRANT EXECUTE ON FUNCTION public.site_free_xi() TO %I', r);
            EXECUTE format('GRANT EXECUTE ON FUNCTION public.site_lineups(integer) TO %I', r);
        END IF;
    END LOOP;
END; $$;

COMMIT;

NOTIFY pgrst, 'reload schema';
