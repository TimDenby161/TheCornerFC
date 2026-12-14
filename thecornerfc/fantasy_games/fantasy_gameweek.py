"""Fantasy gameweek snapshots: each captured fantasy version's expected FPL points for the next
gameweek, per FPL player, stored in fantasy_prediction_snapshots before the deadline, so
`python -m thecornerfc evaluate fantasy` can score them against FPL's final points.

Built from what fantasy_snapshots has just stored (the latest snapshot of each team-fixture), not
by running the model again: no league history is read twice. Each player is rescored with FPL's
position, as the site does, and a double gameweek's fixtures are summed (fantasy.fpl_predictions).
A gameweek is written only when every one of its fixtures has both sides' snapshots; a part would
score some players on one match of two. Evidence only, and kept small: the components stay in
fantasy_fixture_snapshots. An unchanged gameweek keeps its first row (content hash).
"""
from datetime import datetime, timezone
import json
import logging

from .. import config
from . import fantasy as fm, fantasy_snapshots as fs, fpl

log = logging.getLogger(__name__)

TABLE = 'fantasy_prediction_snapshots'
FPL_POSITIONS = {'GKP': 'G', 'DEF': 'D', 'MID': 'M', 'FWD': 'F'}
KEPT = ('api_player_id', 'fixtures', 'expected_points', 'exp_minutes')    # per player, beside fpl_player_id


def rescored(p, position, doc):
    """A fantasy_snapshots prediction scored as position (G/D/M/F): FPL scores a player by its own
    position, not ours. p itself when they agree or position is None."""
    if not position or position == p['position']:
        return p
    params = doc['params']
    lam = p['lambda_against']
    save_mean = max(params['save_intercept'] + params['save_slope'] * lam, 0.1) if doc['saves'] else None
    mins = {k: p[k] for k in ('p_start', 'p_play', 'p60', 'exp_minutes')}
    return dict(p, **fm.expected_points(position, mins, p.get('exp_np_goals', p['exp_goals']), p['exp_assists'], lam,
                                        p.get('save_mean', save_mean), fm.player_extras(params, stored=p)))


def next_gameweek(conn, now):
    """From the latest FPL capture before now, if its gameweek's deadline is still ahead:
    {capture_id, season, event_id, deadline, pairs: [(API home, API away)] (None for a club
    without an API id), players: {API player: (FPL id, position letter)}}. None otherwise."""
    cap = conn.execute("""select capture_id, season, event_id, fixtures from fpl_captures where captured_at < %s
                          order by captured_at desc, capture_id desc limit 1""", [now]).fetchone()
    if not cap:
        return None
    capture_id, season, event, fixtures = cap
    # the deadline evaluate fantasy holds a snapshot to: the latest observed for the gameweek
    row = conn.execute("""select deadline from fpl_gameweek_deadlines where season = %s and event_id = %s""",
                       [season, event]).fetchone()
    if not row or row[0] <= now:
        return None
    teams = dict(conn.execute("""select fpl_id, api_id from fpl_id_map_current
                                 where kind = 'team' and season = %s and api_id is not null""", [season]).fetchall())
    pairs = [(teams.get(f.get('fpl_team_h')), teams.get(f.get('fpl_team_a'))) for f in fixtures
             if f.get('event_id') == event]
    players = {}
    for fpl_id, position, api in conn.execute(
            """select s.fpl_player_id, s.position, m.api_id from fpl_player_states s
               join fpl_id_map_current m on m.kind = 'player' and m.season = %s and m.fpl_id = s.fpl_player_id
               where s.capture_id = %s and m.api_id is not null order by s.fpl_player_id""", [season, capture_id]):
        players.setdefault(api, (fpl_id, FPL_POSITIONS.get(position)))
    return {'capture_id': capture_id, 'season': season, 'event_id': event, 'deadline': row[0],
            'pairs': pairs, 'players': players}


def latest_fixture_snapshots(conn, version_id, now, pairs):
    """{(API home, API away): {team: predictions}} from each team-fixture's latest snapshot of a
    version, for the Premier League fixtures in pairs still to kick off (only those are read)."""
    pairs = [p for p in pairs if None not in p]
    out = {}
    for home, away, team, predictions in conn.execute(
            f"""select distinct on (s.fixture_id, s.team_id) f.home_team_id, f.away_team_id, s.team_id, s.predictions
                from {fs.TABLE} s join fixtures f using (fixture_id)
                where s.model_version_id = %s and s.source = 'prospective' and f.league_id = %s and f.kickoff > %s
                  and (f.home_team_id, f.away_team_id) in (select * from unnest(%s::int[], %s::int[]))
                order by s.fixture_id, s.team_id, s.captured_at desc, s.snapshot_id desc""",
            [version_id, fs.PL, now, [h for h, _ in pairs], [a for _, a in pairs]]):
        out.setdefault((home, away), {})[team] = predictions
    return out


def gameweek_snapshot(gw, doc, version_id, fixtures, captured):
    """(fpl.make_prediction_snapshot values, None), or (None, why not). fixtures:
    latest_fixture_snapshots() for this version."""
    if not gw['pairs']:
        return None, 'no fixtures in the gameweek'
    rows = []
    for home, away in gw['pairs']:
        sides = fixtures.get((home, away), {}) if home and away else {}
        if home is None or away is None or set(sides) != {home, away}:
            return None, f'no snapshot for both sides of {home} v {away}'
        for team, predictions in sides.items():
            for p in predictions:
                found = gw['players'].get(p['player_id'])
                if found:          # not in FPL: left the club, or never there
                    rows.append(rescored(p, found[1], doc))
    predictions = [{'fpl_player_id': p['fpl_player_id'], **{k: p[k] for k in KEPT}}
                   for p in fm.fpl_predictions(rows, {api: v[0] for api, v in gw['players'].items()})]
    if not predictions:
        return None, 'no player with an FPL id'
    inputs = {'fpl_capture_id': gw['capture_id'], 'fixtures': sorted([list(p) for p in gw['pairs']])}
    return fpl.make_prediction_snapshot(season=gw['season'], event_id=gw['event_id'], deadline=gw['deadline'],
                                        predictions=predictions, inputs=inputs, version_id=version_id,
                                        captured_at=captured, source='prospective',
                                        input_capture_id=gw['capture_id']), None


def capture(conn, now=None):
    """Append each captured version's snapshot of the next gameweek; commits. Returns how many
    versions were written, or None when there is nothing to write for."""
    config.require_db_write('capture fantasy gameweek snapshots')
    now = now or datetime.now(timezone.utc)
    if conn.execute('select to_regclass(%s)', [f'public.{TABLE}']).fetchone()[0] is None:
        log.warning('Fantasy gameweek snapshots: %s does not exist yet; skipped', TABLE)
        return None
    gw = next_gameweek(conn, now)
    if gw is None:
        log.info('Fantasy gameweek snapshots: no FPL capture for a gameweek still ahead')
        return None
    written = 0
    for path in fs.CAPTURED:
        doc = fs.load_params(path)
        version = fs.register_version(conn, doc)     # the id the fixture snapshots were stored under
        values, why = gameweek_snapshot(gw, doc, version, latest_fixture_snapshots(conn, version, now, gw['pairs']), now)
        if values is None:
            log.info('Fantasy gameweek snapshots (%s): GW%d skipped: %s', doc['version_name'], gw['event_id'], why)
            continue
        fpl.append_prediction_snapshots(conn, [values])
        written += 1
        log.info('Fantasy gameweek snapshots (%s): GW%d, %d players', doc['version_name'], gw['event_id'],
                 len(json.loads(values['predictions'])))
    conn.commit()
    return written


def capture_safely(conn, now=None):
    """capture(), but a failure is logged and rolled back instead of failing the run."""
    try:
        return capture(conn, now)
    except Exception:
        conn.rollback()
        log.exception('Fantasy gameweek snapshots failed (evidence only; the run continues)')
        return None
