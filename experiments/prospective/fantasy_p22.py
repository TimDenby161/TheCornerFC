"""Prospective evaluation of fantasy playing time with the line-up model's chance of starting
blended in, against fantasy v1.7 alone (PROTOCOLS.md, P22).

Read-only: one READ ONLY / REPEATABLE READ transaction, no API calls, nothing written to the
database or read by production. Blinded by default: without --unblind the output is accrual only.
--unblind refuses until the registered target; --interim overrides that and labels the output a
protocol deviation that cannot support a decision.

The blend is worked out here from two snapshots already stored before each gameweek's deadline:
fantasy v1.7's (fantasy_fixture_snapshots) and the line-up model's (lineup_prediction_snapshots).
"""
import argparse
from collections import defaultdict
from datetime import datetime, timedelta, timezone
import json
import math
from pathlib import Path
import random
import sys

ROOT = Path(__file__).parent
sys.path[:0] = [str(ROOT), str(ROOT.parents[1])]
from fantasy_p21 import dt, event_of, log_loss, paired
from thecornerfc.fantasy_games import fantasy as fm

# Registered in PROTOCOLS.md (P22); change only by a dated amendment there.
TARGET_ROUNDS = 8
WEIGHT = 0.75                       # chosen on 2023/24 by experiments/fantasy_lineup_start (MC-0113)
BASE, LINEUP = 'fantasy-v1.7', 'start-model-lineup'
FIRST_ROUND_AFTER = datetime(2026, 12, 24, tzinfo=timezone.utc)
DEADLINE_BEFORE = timedelta(minutes=90)
SEED, EPS = 20261223, 1e-3


def extract():
    from dotenv import dotenv_values
    import psycopg
    with psycopg.connect(dotenv_values('.env')['DATABASE_URL'].strip(), connect_timeout=15,
                         options='-c default_transaction_read_only=on') as c:
        c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
        rounds = c.execute('''select season, round, min(kickoff) from fixtures where league_id = 39 and season >= 2026
                              group by 1, 2 having min(kickoff) >= %s''', [FIRST_ROUND_AFTER]).fetchall()
        first = {(s, r): k for s, r, k in rounds}
        fixtures = [f for f in c.execute('''select fixture_id, season, round from fixtures
                                            where league_id = 39 and season >= 2026 and status_short = 'FT' ''').fetchall()
                    if (f[1], f[2]) in first]
        fids = [f[0] for f in fixtures]
        cutoffs = [first[(f[1], f[2])] - DEADLINE_BEFORE for f in fixtures]

        def latest(table, version, column):          # each team-fixture's last snapshot before its cutoff
            return c.execute(f'''select distinct on (s.fixture_id, s.team_id) s.fixture_id, s.team_id, {column}
                                 from {table} s join model_versions mv using (model_version_id)
                                 join unnest(%s::int[], %s::timestamptz[]) w(fixture_id, cutoff) on w.fixture_id = s.fixture_id
                                 where mv.version_name = %s and s.source = 'prospective'
                                   and s.captured_at < w.cutoff and s.created_at < w.cutoff
                                 order by s.fixture_id, s.team_id, s.captured_at desc, s.snapshot_id desc''',
                             [fids, cutoffs, version]).fetchall()
        fantasy = latest('fantasy_fixture_snapshots', BASE, 's.predictions')
        lineups = latest('lineup_prediction_snapshots', LINEUP, "s.selection_inputs->'scored_candidates'")
        lines = c.execute('select fixture_id, team_id, player_id, minutes, started from fixture_players where fixture_id = any(%s)',
                          [fids]).fetchall()
        sides = c.execute('''select season, round, team, count(*) from (
                                 select season, round, home_team_id team from fixtures where league_id = 39 and season >= 2026
                                 union all select season, round, away_team_id from fixtures where league_id = 39 and season >= 2026) t
                             group by 1, 2, 3''').fetchall()
        idmap = c.execute('''select season, api_id, fpl_id from fpl_id_map_current
                             where kind = 'player' and api_id is not null and season >= 2026''').fetchall()
        points = c.execute('''select distinct on (rc.season, rc.event_id, r.fpl_player_id) rc.season, rc.event_id,
                                     r.fpl_player_id, r.total_points
                              from fpl_player_results r join fpl_result_captures rc using (result_capture_id)
                              where rc.season >= 2026 and rc.data_checked
                              order by rc.season, rc.event_id, r.fpl_player_id, rc.captured_at desc''').fetchall()
    return fixtures, fantasy, lineups, lines, sides, idmap, points


def logit(p):
    p = min(max(p, EPS), 1 - EPS)
    return math.log(p / (1 - p))


def new_minutes(p, chance, params, w=WEIGHT):
    """His stored minutes with the blended chance of starting. Fantasy's own when the line-up model
    lists no chance for him, or fantasy has him out."""
    old = {k: p[k] for k in ('p_start', 'p_play', 'p60', 'exp_minutes')}
    start = p['p_start']
    if chance is None or start < EPS or start > 1 - 1e-9:
        return old
    blended = fm.logistic(w * logit(chance) + (1 - w) * logit(start))
    bench = p['p_play'] - start
    on = bench / (1 - start)                 # chance of coming on when not starting: unchanged
    start_p60 = (p['p60'] - bench * params['sub_p60']) / start
    return fm.minutes_expectation(blended, on, p['start_minutes'], start_p60, p['sub_minutes'], params['sub_p60'])


def blend_team(predictions, chances, doc, w=WEIGHT):
    """[(stored prediction, blended minutes, blended expected points)] for one team-fixture. Goals and
    assists are shared out again by the new minutes, each team total kept."""
    params = doc['params']
    mins = [new_minutes(p, chances.get(p['player_id']), params, w) for p in predictions]
    ratio = [m['exp_minutes'] / p['exp_minutes'] if p['exp_minutes'] > 0 else 0.0 for p, m in zip(predictions, mins)]

    def shared(key):
        old = [p[key] for p in predictions]
        return fm.allocate(sum(old), [v * r for v, r in zip(old, ratio)])
    np_goals, assists = shared('exp_np_goals'), shared('exp_assists')
    parts = {k: shared(k) for k in fm.PENALTY_PARTS}
    out = []
    for i, (p, m) in enumerate(zip(predictions, mins)):
        stored = dict(p, **{k: parts[k][i] for k in parts})
        new = fm.expected_points(p['position'], m, np_goals[i], assists[i], p['lambda_against'], p.get('save_mean'),
                                 fm.player_extras(params, stored=stored))
        out.append((p, m, new['expected_points']))
    return out


def build(data, doc):
    fixtures, fantasy, lineups, lines, sides, idmap, points = data
    chances = {(f, t): {c['player']: c.get('start_probability') for c in cs or []} for f, t, cs in lineups}
    outcome = {(l[0], l[1], l[2]): (l[3] or 0, bool(l[4]) and (l[3] or 0) > 0) for l in lines}
    known = {(l[0], l[1]) for l in lines}
    single = {(s, r, t) for s, r, t, n in sides if n == 1}
    to_fpl = {(s, a): f for s, a, f in idmap}
    actual = {(s, e, f): p for s, e, f, p in points}
    where = {f[0]: (f[1], f[2]) for f in fixtures}
    rows = []
    for fid, team, predictions in fantasy:
        if (fid, team) not in chances or (fid, team) not in known:
            continue                         # both snapshots, and the match's player lines, are needed
        season, name = where[fid]
        for p, m, xp in blend_team(predictions, chances[(fid, team)], doc):
            minutes, started = outcome.get((fid, team, p['player_id']), (0, False))
            fpl = to_fpl.get((season, p['player_id']))
            rows.append({'round': (season, name), 'minutes': minutes, 'started': started,
                         'new': m, 'old': p, 'new_xp': xp, 'old_xp': p['expected_points'],
                         'points': actual.get((season, event_of(name), fpl)) if (season, name, team) in single else None})
    return rows


def analyse(rows):
    rng = random.Random(SEED)
    minutes = lambda r: (r['new']['exp_minutes'] - r['minutes']) ** 2 - (r['old']['exp_minutes'] - r['minutes']) ** 2
    square = lambda r: (r['new_xp'] - r['points']) ** 2 - (r['old_xp'] - r['points']) ** 2
    miss = lambda r: abs(r['new_xp'] - r['points']) - abs(r['old_xp'] - r['points'])
    chance = lambda key, hit: lambda r: log_loss(r['new'][key], hit(r)) - log_loss(r['old'][key], hit(r))
    scored = [r for r in rows if r['points'] is not None]
    hour = [r for r in scored if r['minutes'] >= 60]
    res = {'minutes_mse': paired(rows, minutes, rng), 'points_mse': paired(scored, square, rng),
           'start_log_loss': paired(rows, chance('p_start', lambda r: r['started']), rng),
           'play_log_loss': paired(rows, chance('p_play', lambda r: r['minutes'] > 0), rng),
           'points_mae': paired(scored, miss, rng), 'points_mae_played_an_hour': paired(hour, miss, rng)}
    res['criteria'] = {'minutes_better': bool(res['minutes_mse'] and res['minutes_mse']['hi'] < 0),
                       'points_no_worse': bool(res['points_mse'] and res['points_mse']['diff'] <= 0)}
    res['criteria']['supported'] = all(res['criteria'].values())
    return res


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--unblind', action='store_true', help='Outcome metrics, once the target is reached')
    parser.add_argument('--interim', action='store_true', help='Allow --unblind early; labelled a protocol deviation')
    args = parser.parse_args()
    doc = json.loads((ROOT.parents[1] / 'thecornerfc/fantasy_games/fantasy_params_v1_7.json').read_text())
    rows = build(extract(), doc)
    by = defaultdict(int)
    for r in rows:
        by[r['round']] += 1
    status = {'rounds': len(by), 'player_rows': len(rows), 'rows_with_points': sum(r['points'] is not None for r in rows),
              'target_rounds': TARGET_ROUNDS, 'target_reached': len(by) >= TARGET_ROUNDS}
    print(json.dumps(status, indent=1))
    (ROOT / 'status_P22.json').write_text(json.dumps(status, indent=2) + '\n')
    if not args.unblind:
        return
    if not status['target_reached'] and not args.interim:
        sys.exit('P22 target not reached; refusing to unblind (use --interim for a labelled protocol deviation)')
    out = {'status': status, 'deviation': None if status['target_reached'] else 'interim look before target',
           'result': analyse(rows)}
    name = 'results_P22.json' if status['target_reached'] else 'interim_P22.json'
    (ROOT / name).write_text(json.dumps(out, indent=2, default=str) + '\n')
    print(json.dumps(out['result']['criteria'], indent=1))


if __name__ == '__main__':
    main()
