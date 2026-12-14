"""Prospective evaluation of fantasy v1.8 (offsets for players back from injury) against v1.7
(PROTOCOLS.md, P21).

Read-only: one READ ONLY / REPEATABLE READ transaction, no API calls, nothing written to the
database or read by production. Blinded by default: without --unblind the output is accrual only.
--unblind refuses until the registered target; --interim overrides that and labels the output a
protocol deviation that cannot support a decision.

Cohort: rows v1.8's inputs mark as returning (k = 1 to 3). Target: whether each snapshot player
played (minutes > 0), started and his minutes, from fixture_players; a player with no match line
played 0. Expected points are also scored against FPL's points for the gameweek, for players with
an FPL id whose team has one fixture in that round.
"""
import argparse
from collections import defaultdict
from datetime import datetime, timedelta
import json
import math
import random
import sys
from pathlib import Path

ROOT = Path(__file__).parent
# Registered in PROTOCOLS.md (P21); change only by a dated amendment there.
TARGET_ROUNDS, TARGET_COHORT = 8, 150
OLD, NEW = 'fantasy-v1.7', 'fantasy-v1.8'
DEADLINE_BEFORE = timedelta(minutes=90)
SEED, DRAWS = 20261214, 2000
EPS = 1e-6


def dt(v):
    return v if isinstance(v, datetime) else datetime.fromisoformat(str(v))


def extract():
    from dotenv import dotenv_values
    import psycopg
    with psycopg.connect(dotenv_values('.env')['DATABASE_URL'].strip(), connect_timeout=15,
                         options='-c default_transaction_read_only=on') as c:
        c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
        if c.execute("select to_regclass('public.fantasy_fixture_snapshots')").fetchone()[0] is None:
            return None
        snaps = c.execute('''select s.fixture_id, s.team_id, s.captured_at, s.created_at, s.effective_at, s.predictions,
                                    s.inputs, mv.version_name, f.season, f.round
                             from fantasy_fixture_snapshots s join fixtures f using (fixture_id)
                             join model_versions mv using (model_version_id)
                             where mv.version_name = any(%s) and f.league_id = 39
                               and s.source = 'prospective' and s.captured_at < s.effective_at
                               and s.created_at < s.effective_at and f.status_short = 'FT' ''', [[OLD, NEW]]).fetchall()
        fids = sorted({s[0] for s in snaps})
        lines = c.execute('select fixture_id, team_id, player_id, minutes, started from fixture_players where fixture_id = any(%s)',
                          [fids]).fetchall()
        rounds = c.execute('''select season, round, min(kickoff) from fixtures where league_id = 39
                              and (season, round) in (select season, round from fixtures where fixture_id = any(%s))
                              group by 1, 2''', [fids]).fetchall()
        team_fixtures = c.execute('''select season, round, team, count(*) from (
                                         select season, round, home_team_id team from fixtures where league_id = 39
                                         union all select season, round, away_team_id from fixtures where league_id = 39) t
                                     where (season, round) in (select season, round from fixtures where fixture_id = any(%s))
                                     group by 1, 2, 3''', [fids]).fetchall()
        seasons = sorted({s[8] for s in snaps})
        idmap = c.execute('''select season, api_id, fpl_id from fpl_id_map_current
                             where kind = 'player' and api_id is not null and season = any(%s)''', [seasons]).fetchall()
        points = c.execute('''select distinct on (rc.season, rc.event_id, r.fpl_player_id) rc.season, rc.event_id,
                                     r.fpl_player_id, r.total_points
                              from fpl_player_results r join fpl_result_captures rc using (result_capture_id)
                              where rc.season = any(%s) and rc.data_checked
                              order by rc.season, rc.event_id, r.fpl_player_id, rc.captured_at desc''', [seasons]).fetchall()
    return snaps, lines, rounds, team_fixtures, idmap, points


def returning_k(inputs, pid):
    """k (1 to 3) when v1.8's stored inputs mark the player as returning from injury, else None."""
    k = inputs.get('returning', {}).get(str(pid))
    return int(k) if k is not None else None


def event_of(round_name):
    try:
        return int(str(round_name).rsplit('-', 1)[1])
    except (IndexError, ValueError):
        return None


def build(snaps, lines, rounds, team_fixtures, idmap, points, view='kickoff'):
    first = {(s, r): dt(k) for s, r, k in rounds}
    first_new = {}
    for s in snaps:
        if s[7] == NEW:
            key = (s[8], s[9])
            first_new[key] = min(first_new.get(key, dt(s[2])), dt(s[2]))
    chosen = {}
    for s in snaps:
        fid, team, captured, created, kickoff, version = s[0], s[1], dt(s[2]), dt(s[3]), dt(s[4]), s[7]
        cutoff = kickoff if view == 'kickoff' else first[(s[8], s[9])] - DEADLINE_BEFORE
        key = (fid, team, version)
        if max(captured, created) < cutoff and (key not in chosen or captured > dt(chosen[key][2])):
            chosen[key] = s
    outcome = {(l[0], l[1], l[2]): (l[3] > 0, bool(l[4]) and l[3] > 0, l[3] or 0) for l in lines}
    n_fixtures = {(s, r, t): n for s, r, t, n in team_fixtures}
    to_fpl = {(s, a): f for s, a, f in idmap}
    actual = {(s, e, f): p for s, e, f, p in points}
    rows = []
    for (fid, team, version), s in chosen.items():
        rkey = (s[8], s[9])
        if version != NEW or (fid, team, OLD) not in chosen:
            continue
        if rkey not in first_new or first_new[rkey] >= first[rkey]:
            continue                          # only rounds whose first v1.8 capture precedes the round
        old = {p['player_id']: p for p in chosen[(fid, team, OLD)][5]}
        event = event_of(s[9])
        single = n_fixtures.get((s[8], s[9], team)) == 1
        for p in s[5]:
            pid = p['player_id']
            if pid not in old:
                continue
            played, started, mins = outcome.get((fid, team, pid), (False, False, 0))
            fpl = to_fpl.get((s[8], pid))
            pts = actual.get((s[8], event, fpl)) if fpl is not None and single and event is not None else None
            rows.append({'round': rkey, 'played': played, 'started': started, 'minutes': mins,
                         'new_play': p['p_play'], 'old_play': old[pid]['p_play'],
                         'new_start': p['p_start'], 'old_start': old[pid]['p_start'],
                         'new_min': p['exp_minutes'], 'old_min': old[pid]['exp_minutes'],
                         'new_xp': p['expected_points'], 'old_xp': old[pid]['expected_points'], 'points': pts,
                         'k': returning_k(s[6], pid)})
    return rows


def log_loss(p, y):
    p = min(max(p, EPS), 1 - EPS)
    return -math.log(p if y else 1 - p)


def paired(rows, loss, rng):
    if not rows:
        return None
    by = defaultdict(list)
    for r in rows:
        by[r['round']].append(loss(r))
    keys = sorted(by)
    boot = []
    for _ in range(DRAWS):
        pick = [by[rng.choice(keys)] for _ in keys]
        boot.append(sum(map(sum, pick)) / sum(map(len, pick)))
    boot.sort()
    return {'n': len(rows), 'diff': sum(map(sum, by.values())) / len(rows),
            'lo': boot[int(.025 * DRAWS)], 'hi': boot[int(.975 * DRAWS) - 1]}


def per_k(rows):
    by = defaultdict(list)
    for r in rows:
        if r['k']:
            by[r['k']].append(r)
    return {k: {'n': len(rs), 'played': sum(r['played'] for r in rs) / len(rs),
                'v1_7_mean_p_play': sum(r['old_play'] for r in rs) / len(rs),
                'v1_8_mean_p_play': sum(r['new_play'] for r in rs) / len(rs),
                'mean_minutes': sum(r['minutes'] for r in rs) / len(rs),
                'v1_7_mean_exp_minutes': sum(r['old_min'] for r in rs) / len(rs),
                'v1_8_mean_exp_minutes': sum(r['new_min'] for r in rs) / len(rs)} for k, rs in sorted(by.items())}


def cohort(r):
    return r['k'] is not None


def analyse(rows):
    rng = random.Random(SEED)
    play = lambda r: log_loss(r['new_play'], r['played']) - log_loss(r['old_play'], r['played'])
    start = lambda r: log_loss(r['new_start'], r['started']) - log_loss(r['old_start'], r['started'])
    minutes_se = lambda r: (r['new_min'] - r['minutes']) ** 2 - (r['old_min'] - r['minutes']) ** 2
    points = lambda r: (r['new_xp'] - r['points']) ** 2 - (r['old_xp'] - r['points']) ** 2
    back = [r for r in rows if cohort(r)]
    scored = [r for r in back if r['points'] is not None]
    res = {'play_cohort': paired(back, play, rng), 'play_all': paired(rows, play, rng),
           'start_cohort': paired(back, start, rng), 'minutes_mse_cohort': paired(back, minutes_se, rng),
           'points_mse_cohort': paired(scored, points, rng), 'per_k': per_k(rows)}
    res['criteria'] = {'cohort_play_better': bool(res['play_cohort'] and res['play_cohort']['hi'] < 0),
                       'minutes_mse_not_worse': bool(res['minutes_mse_cohort'] and res['minutes_mse_cohort']['diff'] <= 0)}
    res['criteria']['supported'] = all(res['criteria'].values())
    return res


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--unblind', action='store_true', help='Outcome metrics, once the target is reached')
    parser.add_argument('--interim', action='store_true', help='Allow --unblind early; labelled a protocol deviation')
    args = parser.parse_args()
    data = extract()
    if data is None:
        print(json.dumps({'P21': 'fantasy_fixture_snapshots does not exist yet'}))
        return
    rows = build(*data)
    status = {'rounds': len({r['round'] for r in rows}), 'player_rows': len(rows),
              'cohort_rows': sum(cohort(r) for r in rows),
              'target_rounds': TARGET_ROUNDS, 'target_cohort': TARGET_COHORT}
    status['target_reached'] = status['rounds'] >= TARGET_ROUNDS and status['cohort_rows'] >= TARGET_COHORT
    print(json.dumps(status, indent=1))
    (ROOT / 'status_P21.json').write_text(json.dumps(status, indent=2) + '\n')
    if not args.unblind:
        return
    if not status['target_reached'] and not args.interim:
        sys.exit('P21 target not reached; refusing to unblind (use --interim for a labelled protocol deviation)')
    out = {'status': status, 'deviation': None if status['target_reached'] else 'interim look before target',
           'kickoff_view': analyse(rows)}
    deadline = build(*data, view='deadline')
    if deadline:
        out['deadline_view'] = analyse(deadline)
    name = 'results_P21.json' if status['target_reached'] else 'interim_P21.json'
    (ROOT / name).write_text(json.dumps(out, indent=2, default=str) + '\n')
    print(json.dumps(out['kickoff_view']['criteria'], indent=1))


if __name__ == '__main__':
    main()
