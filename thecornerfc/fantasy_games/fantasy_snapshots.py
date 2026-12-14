"""Prospective fantasy snapshots: every component of every Premier League player's expected
points for upcoming fixtures, stored in fantasy_fixture_snapshots before kickoff, together with
the availability and benchmark values known then, so each model can be judged later on gameweeks
it had not seen (experiments/prospective/PROTOCOLS.md: P8 for v1.1, P9 for v1.3, P10 for v1.4, P11 for v1.5,
P12 for v1.6, P20 for v1.7, P21 for v1.8).

Calculations are fantasy.py's (the backtests run the same functions); the parameters are frozen
in fantasy_params.json (v1.1, experiments/fantasy_v1/run.py), fantasy_params_v1_3.json (v1.3,
experiments/fantasy_dc/run.py), fantasy_params_v1_4.json (v1.4, experiments/fantasy_v1_4/run.py) and
fantasy_params_v1_5.json (v1.5, experiments/fantasy_v1_5/run.py) and fantasy_params_v1_6.json
(v1.6: v1.5 plus FPL's injury status, experiments/fantasy_v1_6/) and fantasy_params_v1_7.json
(v1.7: API-Football's lists as an availability factor, experiments/fantasy_v1_7/) and
fantasy_params_v1_8.json (v1.8: players back from injury, experiments/fantasy_v1_8/).
Each version's rows carry its model_version_id. Evidence only: nothing reads it, and
a failure here never fails the nightly or match-day run (capture_safely).
"""
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
import hashlib
import json
import logging
from pathlib import Path

from ..models import availability
from .. import config
from . import fantasy as fm
from ..pipeline.cache import WEEK, cached_rows
from ..evidence.model_versions import ModelType, current_code_sha, register_model_version, source_digests, snapshot_times

log = logging.getLogger(__name__)

PL = 39
HORIZON = timedelta(days=8)       # fixtures this far ahead get a snapshot each run
HISTORY_SEASON = 2020             # league history read, as in the backtest
PARAMS_PATH = Path(__file__).with_name('fantasy_params.json')
CAPTURED = (PARAMS_PATH, Path(__file__).with_name('fantasy_params_v1_3.json'),
            Path(__file__).with_name('fantasy_params_v1_4.json'),
            Path(__file__).with_name('fantasy_params_v1_5.json'),
            Path(__file__).with_name('fantasy_params_v1_6.json'),
            Path(__file__).with_name('fantasy_params_v1_7.json'),
            Path(__file__).with_name('fantasy_params_v1_8.json'))                    # each run snapshots all seven
TABLE = 'fantasy_fixture_snapshots'
BENCHMARK_MATCHES = 5


def load_params(path=PARAMS_PATH):
    return json.loads(path.read_text(encoding='utf-8'))


def register_version(conn, doc):
    start, end = (datetime.fromisoformat(t) for t in doc['fitted_on'])
    return register_model_version(
        conn, ModelType.FANTASY, doc['version_name'], code_sha=current_code_sha(),
        configuration={'params': doc['params'], 'saves': doc['saves'], 'input_sha256': doc['input_sha256'],
                       'horizon_days': HORIZON.days,
                       'source_digests': source_digests(('fantasy.py', 'fantasy_snapshots.py', 'availability.py'))},
        training_window=(start, end), notes=doc['notes'])


def _pl_lines(conn):
    """Every finished Premier League player line since HISTORY_SEASON, oldest first."""
    return league_lines(conn, 'fantasy_pl_lines', '= %s', PL, HISTORY_SEASON)


def league_lines(conn, name, league_op, leagues, since):
    """Every finished player line of leagues (league_op: '= %s' for one id, '= any(%s)' for a list)
    since a season, oldest first, cached as name. History's input."""
    return cached_rows(conn, name, f"""
        select {WEEK.format('f.kickoff')} as part, f.fixture_id, f.kickoff, f.season, fp.team_id,
               f.home_team_id, f.home_goals, f.away_goals, fp.player_id, fp.minutes, fp.started,
               fp.position, fp.role, coalesce(fp.goals, 0) as goals, coalesce(fp.assists, 0) as assists,
               coalesce(fp.shots_on, 0) as shots_on, coalesce(fp.key_passes, 0) as key_passes,
               coalesce(fp.saves, 0) as saves, coalesce(fp.penalties_saved, 0) as penalties_saved,
               coalesce(fp.yellow_cards, 0) as yellow, coalesce(fp.red_cards, 0) as red,
               coalesce(fp.tackles, 0), coalesce(fp.blocks, 0), coalesce(fp.interceptions, 0),
               coalesce(fp.dribbles_won, 0), coalesce(fp.passes, 0), coalesce(fp.passes_accurate, 0),
               coalesce(fp.shots, 0), coalesce(fp.fouls_committed, 0), coalesce(fp.penalties_committed, 0),
               p.home_xg::float8, p.away_xg::float8,
               coalesce(fp.penalties_scored, 0), coalesce(fp.penalties_missed, 0),
               coalesce(fp.penalties_won, 0), coalesce(fp.fouls_drawn, 0)
        from fixture_players fp join fixtures f using (fixture_id)
        left join fixture_predictions p on p.fixture_id = f.fixture_id
        where f.league_id {league_op} and f.season >= %s and f.status_short = any(%s) and f.home_goals is not null""",
        [leagues, since, list(config.FINISHED_STATUSES)], order_by='kickoff, fixture_id, player_id')


PENALTY_STATS = ('pens_scored', 'pens_missed', 'pens_won', 'fouls_drawn')     # v1.5
EXTRA_STATS = ('tackles', 'blocks', 'interceptions', 'dribbles_won', 'passes', 'passes_accurate', 'shots',
               'fouls', 'penalties_committed')


class History:
    """League history before now, arranged as fantasy.player_features and the benchmarks need it.
    lines: _pl_lines() rows; the trailing v1.2 columns (EXTRA_STATS, home / away xG) and v1.5's
    (PENALTY_STATS) may be absent."""

    def __init__(self, lines):
        matches = defaultdict(lambda: defaultdict(dict))     # team -> fixture -> player -> line
        self.kickoffs, self.season_of, self.lam_against = {}, {}, {}
        counts = defaultdict(Counter)
        for (fid, kickoff, season, team, home, hg, ag, pid, minutes, started, position, role,
             goals, assists, shots_on, key_passes, saves, pens, yellow, red, *extra) in lines:
            stats = dict(zip(EXTRA_STATS, extra))
            n = len(EXTRA_STATS) + 2
            pen = dict(zip(PENALTY_STATS, extra[n:n + len(PENALTY_STATS)])) if len(extra) > n else {}
            matches[team][fid][pid] = dict(minutes=minutes, started=bool(started), role=role, goals=goals,
                                           assists=assists, shots_on=shots_on, key_passes=key_passes,
                                           saves=saves, pens=pens, yellow=yellow, red=red,
                                           conceded=ag if team == home else hg,
                                           base_bps=fm.bps('M', minutes, key_passes=key_passes, shots_on=shots_on,
                                                           **stats)['base'],
                                           cbit=sum(stats.get(k) or 0 for k in ('tackles', 'blocks', 'interceptions')),
                                           shots=stats.get('shots') or 0, **pen)
            if len(extra) > len(EXTRA_STATS):
                hx, ax = extra[len(EXTRA_STATS):len(EXTRA_STATS) + 2]
                self.lam_against[(fid, team)] = ax if team == home else hx
            self.kickoffs[fid], self.season_of[fid] = kickoff, season
            if minutes > 0 and position in fm.GOAL_POINTS:
                counts[(pid, season)][position] += 1
        self.labels = defaultdict(dict)
        for (pid, season), c in counts.items():
            self.labels[pid][season] = c.most_common(1)[0][0]
        self.team_matches = {t: sorted(ms.items(), key=lambda m: (self.kickoffs[m[0]], m[0]))
                             for t, ms in matches.items()}
        self.appearances, self.points = defaultdict(list), {}
        season_pts = defaultdict(lambda: [0.0, 0])
        for team, ms in self.team_matches.items():
            for fid, players in ms:
                totals = tuple(sum(l[c] for l in players.values()) for c in ('goals', 'shots_on', 'assists', 'key_passes'))
                team_pens = sum(l.get('pens_scored', 0) for l in players.values())
                for pid, l in players.items():
                    if l['minutes'] <= 0:
                        continue
                    self.appearances[pid].append((self.kickoffs[fid], l['started'], l['minutes'], l['role'], l['goals'],
                                                  l['shots_on'], l['assists'], l['key_passes'], *totals,
                                                  l['base_bps'], l['yellow'], l['red'], l['cbit'],
                                                  *((team, l['pens_scored'], l['pens_missed'], l['pens_won'], l['shots'],
                                                     l['fouls_drawn'], team_pens) if 'pens_scored' in l else ())))
                    pos = self.label(pid, self.season_of[fid])
                    pts = fm.actual_points(pos, l['minutes'], l['goals'], l['assists'], l['conceded'], l['saves'],
                                           l['pens'], l['yellow'], l['red'])['total']
                    self.points[(fid, pid)] = pts
                    sp = season_pts[(pid, self.season_of[fid])]
                    sp[0] += pts
                    sp[1] += 1
        self.season_pts = dict(season_pts)
        for v in self.appearances.values():
            v.sort(key=lambda a: a[0])

    def label(self, pid, season):
        seasons = self.labels.get(pid, {})
        for s in sorted(seasons, reverse=True):
            if s <= season:
                return seasons[s]
        return min(seasons.items())[1] if seasons else None

    def team_recent(self, team, kickoff):
        return [(fid, players) for fid, players in self.team_matches.get(team, [])
                if kickoff - fm.WINDOW <= self.kickoffs[fid] < kickoff]

    def save_history(self, team, kickoff):
        """[(team saves, lambda against)] over its league matches in fm.WINDOW before kickoff."""
        return [(sum(l['saves'] for l in players.values()), self.lam_against.get((fid, team)))
                for fid, players in self.team_recent(team, kickoff)]

    def benchmarks(self, pid, season, team_recent):
        cur, prev = self.season_pts.get((pid, season), (0.0, 0)), self.season_pts.get((pid, season - 1), (0.0, 0))
        last = team_recent[-BENCHMARK_MATCHES:]
        return {'ppg': cur[0] / cur[1] if cur[1] else prev[0] / prev[1] if prev[1] else 0.0,
                'recent5': sum(self.points.get((fid, pid), 0) for fid, _ in last) / len(last) if last else 0.0,
                'recent5_minutes': sum(p[pid]['minutes'] if pid in p else 0 for _, p in last) / len(last) if last else 0.0}


def fpl_dc_record(conn, season, now):
    """v1.4's input: {API player: (FPL minutes, FPL defensive-contribution count)} this season, from
    each gameweek's latest final (data_checked) FPL results captured before now."""
    return {api: (int(m), int(c)) for api, m, c in conn.execute(
        """select m.api_id, sum(r.minutes), sum(coalesce((r.stats->>'defensive_contribution')::int, 0))
           from (select distinct on (event_id) result_capture_id from fpl_result_captures
                 where season = %s and data_checked and captured_at < %s
                 order by event_id, captured_at desc, result_capture_id desc) c
           join fpl_player_results r using (result_capture_id)
           join fpl_id_map_current m on m.kind = 'player' and m.season = %s and m.fpl_id = r.fpl_player_id
           where m.api_id is not null and r.minutes > 0 group by m.api_id""", [season, now, season])}


def past_lists(conn, leagues, now):
    """v1.8's input: {(fixture, player): API list type} for the leagues' fixtures in the minutes
    model's window before now (read once per run; the lists are re-saved after each match)."""
    return {(fid, pid): kind for fid, pid, kind in conn.execute(
        """select i.fixture_id, i.player_id, i.type from injuries i join fixtures f using (fixture_id)
           where f.league_id = any(%s) and f.kickoff < %s and f.kickoff >= %s""",
        [list(leagues), now, now - fm.WINDOW]).fetchall()}


def fpl_penalty_order(conn, now):
    """v1.5's input: {API player: FPL penalties_order (1 = first choice)} from the latest FPL capture
    before now. Empty before FPL capture stores it (db/migrations/20260930_fpl_penalty_order.sql)."""
    has = conn.execute("""select 1 from information_schema.columns
                          where table_name = 'fpl_player_states' and column_name = 'penalties_order'""").fetchone()
    if not has:
        return {}
    return {api: order for api, order in conn.execute(
        """select m.api_id, s.penalties_order
           from (select capture_id, season from fpl_captures where captured_at < %s
                 order by captured_at desc, capture_id desc limit 1) c
           join fpl_player_states s using (capture_id)
           join fpl_id_map_current m on m.kind = 'player' and m.season = c.season and m.fpl_id = s.fpl_player_id
           where m.api_id is not null and s.penalties_order is not null""", [now])}


def fpl_status(conn, now):
    """v1.6's input from the latest FPL capture before now: ({API player: (status, chance of playing
    next round, news)} for players FPL flags, the gameweek that chance refers to, {(API home, API
    away): gameweek}). Empty before any capture."""
    cap = conn.execute("""select capture_id, season, event_id, fixtures from fpl_captures where captured_at < %s
                          order by captured_at desc, capture_id desc limit 1""", [now]).fetchone()
    if not cap:
        return {}, None, {}
    capture_id, season, event, fixtures = cap
    states = {}
    for api, status, chance, news in conn.execute(
            """select m.api_id, s.status, s.chance_next_round, s.news from fpl_player_states s
               join fpl_id_map_current m on m.kind = 'player' and m.season = %s and m.fpl_id = s.fpl_player_id
               where s.capture_id = %s and m.api_id is not null and s.status <> 'a'
               order by s.fpl_player_id""", [season, capture_id]):
        states.setdefault(api, (status, chance, news))
    teams = dict(conn.execute("""select fpl_id, api_id from fpl_id_map_current
                                 where kind = 'team' and season = %s and api_id is not null""", [season]).fetchall())
    events = {(teams[f['fpl_team_h']], teams[f['fpl_team_a']]): f['event_id'] for f in fixtures
              if f.get('event_id') and f.get('fpl_team_h') in teams and f.get('fpl_team_a') in teams}
    return states, event, events


def team_snapshot(history, fixture, team, is_home, injuries, doc, fpl_dc=None, fpl_pen_order=None, fpl_avail=None,
                  manual=frozenset(), lists=None, ahead=1):
    """(predictions, inputs) for one side of an upcoming fixture, from history before kickoff.
    fpl_dc: fpl_dc_record() for v1.4; fpl_pen_order: fpl_penalty_order() for v1.5; fpl_avail:
    (fpl_status() states, the next gameweek, this fixture's gameweek) for v1.6; manual: the players
    with one of our own manual absences, for v1.7; lists: past_lists() and ahead: this fixture's place
    among the team's upcoming ones (1 = next), for v1.8."""
    fid, kickoff, season, home_xg, away_xg, latest_club = fixture
    lam_for, lam_against = (home_xg, away_xg) if is_home else (away_xg, home_xg)
    recent = history.team_recent(team, kickoff)
    team_recent = [{p: (l['started'], l['minutes']) for p, l in players.items()} for _, players in recent]
    players, bench = [], {}
    returning = lambda pid: fm.return_k([(lists.get((f, pid)), pid in ps and (ps[pid]['minutes'] or 0) > 0)
                                         for f, ps in reversed(recent)], ahead) if lists is not None else None
    for pid in fm.universe(team, team_recent, latest_club):
        position = history.label(pid, season)
        if position is None:
            continue
        feats = fm.player_features(pid, kickoff, team_recent, [a for a in history.appearances[pid] if a[0] < kickoff],
                                   team=team)
        players.append(dict(feats, player_id=pid, position=position, injury=injuries.get(pid), manual=pid in manual,
                            return_k=returning(pid),
                            fpl_dc=(fpl_dc or {}).get(pid), fpl_pen_order=(fpl_pen_order or {}).get(pid),
                            fpl_state=fpl_avail[0].get(pid) if fpl_avail else None,
                            fpl_available=fm.fpl_availability(fpl_avail[0].get(pid), kickoff, *fpl_avail[1:])
                            if fpl_avail else 1.0))
        bench[str(pid)] = history.benchmarks(pid, season, recent)
    params = doc['params']
    factor = (fm.save_multiplier(history.save_history(team, kickoff), params['save_intercept'], params['save_slope'],
                                 params['save_pseudo_matches']) if 'save_pseudo_matches' in params else 1.0)
    comps = fm.predict_team(players, lam_for, lam_against, params, saves=doc['saves'], save_factor=factor)
    predictions = [dict(player_id=p['player_id'], position=p['position'],
                        **{k: round(v, 6) for k, v in c.items()}) for p, c in zip(players, comps)]
    inputs = {'lambda_for': lam_for, 'lambda_against': lam_against, 'is_home': is_home,
              'team_matches_in_window': len(recent),
              'availability': {str(p['player_id']): p['injury'] for p in players if p['injury']},
              **({'penalty_takers': {str(p['player_id']): {'order': p['fpl_pen_order'], 'history': p['pen_hist']}
                                     for p in players if p['fpl_pen_order'] or p.get('pen_hist')}}
                 if 'penalties' in params else {}),
              **({'fpl_availability': {str(p['player_id']): {'status': p['fpl_state'][0], 'chance': p['fpl_state'][1],
                                                             'news': p['fpl_state'][2], 'available': p['fpl_available']}
                                       for p in players if p['fpl_state']}}
                 if params.get('fpl_availability') else {}),
              **({'manual_absences': sorted(p['player_id'] for p in players if p['manual'])}
                 if params.get('api_availability') else {}),
              **({'returning': {str(p['player_id']): p['return_k'] for p in players if p['return_k']}}
                 if 'return_offsets' in params else {}),
              'benchmarks': bench}
    return predictions, inputs


def make_snapshot(*, fixture_id, team_id, kickoff, version_id, captured_at, predictions, inputs):
    if captured_at.tzinfo is None:
        raise ValueError('Capture time must be timezone-aware')
    values = dict(fixture_id=fixture_id, team_id=team_id, model_version_id=version_id,
                  source='prospective' if captured_at < kickoff else 'late_observation',
                  **snapshot_times(captured_at=captured_at, effective_at=kickoff),
                  seconds_to_kickoff=(kickoff - captured_at).total_seconds(),
                  predictions=predictions, inputs=inputs)
    # Observation time alone is not a new state: identical inputs and outputs keep the first row
    identity = {k: v for k, v in values.items() if k not in ('captured_at', 'seconds_to_kickoff')}
    values['content_hash'] = hashlib.sha256(json.dumps(identity, sort_keys=True, separators=(',', ':'),
                                                       allow_nan=False).encode()).hexdigest()
    values['predictions'] = json.dumps(predictions, allow_nan=False)
    values['inputs'] = json.dumps(inputs, allow_nan=False)
    return values


def append_snapshots(conn, rows):
    if not rows:
        return
    config.require_db_write('append fantasy snapshots')
    columns = tuple(rows[0])
    placeholders = ','.join(f'%({k})s' + ('::jsonb' if k in ('predictions', 'inputs') else '') for k in columns)
    with conn.cursor() as cur:
        cur.executemany(f'''INSERT INTO {TABLE} ({','.join(columns)}) VALUES ({placeholders})
            ON CONFLICT (fixture_id,team_id,model_version_id,source,content_hash) DO NOTHING''', rows)


def build(conn, fixture_ids=None, now=None, doc=None, horizon=HORIZON, history=None, leagues=(PL,), fpl=True):
    """(params doc, [(fixture_id, team_id, kickoff, predictions, inputs)]) for every upcoming Premier
    League fixture within HORIZON (or only fixture_ids). SELECT only. history: a History to reuse
    when building several versions. leagues and fpl=False let efl_fantasy.py run the same model on
    other leagues (with their own history), without FPL's inputs."""
    now = now or datetime.now(timezone.utc)
    doc = doc or load_params()
    upcoming = conn.execute(
        """select f.fixture_id, f.kickoff, f.season, f.home_team_id, f.away_team_id,
                  p.home_xg::float8, p.away_xg::float8
           from fixtures f join fixture_predictions p using (fixture_id)
           where f.league_id = any(%s) and f.status_short in ('NS', 'TBD') and f.kickoff > %s and f.kickoff <= %s
             and p.home_xg is not null and p.away_xg is not null
             and (%s::int[] is null or f.fixture_id = any(%s::int[])) order by f.kickoff""",
        [list(leagues), now, now + horizon, fixture_ids, fixture_ids]).fetchall()
    if not upcoming:
        return doc, []
    history = history or History(_pl_lines(conn))
    candidates = sorted({p for f in upcoming for t in f[3:5] for _, players in history.team_recent(t, f[1])
                         for p in players})
    latest_club = dict(conn.execute(
        """select distinct on (fp.player_id) fp.player_id, fp.team_id
           from fixture_players fp join fixtures f using (fixture_id)
           where fp.player_id = any(%s) and fp.minutes > 0 and f.kickoff < %s
           order by fp.player_id, f.kickoff desc, f.fixture_id desc""", [candidates, now]).fetchall())
    avail = availability.load(conn, [(f[0], f[1], f[3], f[4], True) for f in upcoming], observed_at=now)
    own = fpl and 'own_pseudo_90s' in doc['params'].get('dc', {})
    fpl_dc = {season: fpl_dc_record(conn, season, now) for season in {f[2] for f in upcoming}} if own else {}
    pen_order = fpl_penalty_order(conn, now) if fpl and 'penalties' in doc['params'] else None
    fpl_states = fpl_status(conn, now) if fpl and doc['params'].get('fpl_availability') else None
    lists = past_lists(conn, leagues, now) if 'return_offsets' in doc['params'] else None
    ahead = defaultdict(int)
    out = []
    for fid, kickoff, season, home, away, hx, ax in upcoming:
        for team, is_home in ((home, True), (away, False)):
            ahead[team] += 1                     # upcoming is in kickoff order
            injuries = {p: fm.injury_type(v.get('evidence')) for p, v in avail.get((fid, team), {}).items()}
            manual = {p for p, v in avail.get((fid, team), {}).items() if fm.manual_absence(v.get('evidence'))}
            predictions, inputs = team_snapshot(history, (fid, kickoff, season, hx, ax, latest_club),
                                                team, is_home, injuries, doc, fpl_dc.get(season), pen_order,
                                                (fpl_states[0], fpl_states[1], fpl_states[2].get((home, away)))
                                                if fpl_states else None, manual, lists, ahead[team])
            if predictions:
                out.append((fid, team, kickoff, predictions, inputs))
    return doc, out


def capture(conn, fixture_ids=None):
    """Build and append snapshots; commits. Returns the number of team-fixtures, or None when the
    table has not been created yet."""
    config.require_db_write('capture fantasy snapshots')
    if conn.execute('select to_regclass(%s)', [f'public.{TABLE}']).fetchone()[0] is None:
        log.warning('Fantasy snapshots: %s does not exist yet (apply db/migrations/'
                    '20260927_fantasy_fixture_snapshots.sql); skipped', TABLE)
        return None
    history, total = None, 0
    for path in CAPTURED:
        doc = load_params(path)
        history = history or History(_pl_lines(conn))
        doc, teams = build(conn, fixture_ids, doc=doc, history=history)
        if not teams:
            log.info('Fantasy snapshots: no upcoming Premier League fixtures')
            return 0
        version = register_version(conn, doc)
        captured = datetime.now(timezone.utc)
        append_snapshots(conn, [make_snapshot(fixture_id=fid, team_id=team, kickoff=kickoff, version_id=version,
                                              captured_at=captured, predictions=predictions, inputs=inputs)
                                for fid, team, kickoff, predictions, inputs in teams])
        conn.commit()
        log.info('Fantasy snapshots (%s): %d team-fixtures captured', doc['version_name'], len(teams))
        total += len(teams)
    return total


def capture_safely(conn, fixture_ids=None):
    """capture(), but a failure is logged and rolled back instead of failing the run: the
    snapshots are evaluation evidence, not part of the published pipeline."""
    try:
        return capture(conn, fixture_ids)
    except Exception:
        conn.rollback()
        log.exception('Fantasy snapshots failed (evidence only; the run continues)')
        return None
