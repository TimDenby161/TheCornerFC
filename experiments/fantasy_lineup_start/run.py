"""Fantasy playing time with the line-up model's chance of starting blended in (DESIGN.md).
Offline: reads the frozen v1.2 extract and writes results.json. Never touches the database."""
from collections import defaultdict, deque
import gzip
import hashlib
import importlib.util
import json
import math
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import numpy as np
from thecornerfc.fantasy_games import fantasy as fm
from thecornerfc.models import player_ratings as pr

ROOT = Path(__file__).parent
_spec = importlib.util.spec_from_file_location('v12run', ROOT.parent / 'fantasy_v1_2' / 'run.py')
v12 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(v12)
v1 = v12.v1
WEIGHTS = (0.25, 0.5, 0.75, 1.0)
SAVE_PSEUDO = 20                 # v1.2's
SEED, DRAWS, EPS = 20261223, 2000, 1e-3


def logit(p):
    p = min(max(p, EPS), 1 - EPS)
    return math.log(p / (1 - p))


def blend(fantasy, lineup, w):
    return fm.logistic(w * logit(lineup) + (1 - w) * logit(fantasy))


def lineup_chances(d, rows):
    """{(fixture, player): the line-up model's chance}, from matches before each fixture only."""
    fixtures = {f[0]: f for f in d['fixtures']}
    out = defaultdict(set)
    for fid, team, pid, _ in d['injuries']:
        out[(fid, team)].add(pid)
    lines = defaultdict(dict)
    for raw in d['players']:
        l = dict(zip(v12.LINE, raw))
        lines[(l['fid'], l['team'])][l['pid']] = (l['minutes'] or 0, bool(l['started']) and (l['minutes'] or 0) > 0)
    wanted = defaultdict(list)
    for r in rows:
        wanted[(r['fid'], r['team'])].append(r)
    logs, chances = defaultdict(lambda: deque(maxlen=pr.START_HISTORY)), {}
    played = sorted((v1.ts(f[3]), fid) for fid, f in fixtures.items() if f[4] in v1.FINISHED and f[7] is not None)
    for kickoff, fid in played:
        for team in fixtures[fid][5:7]:
            hist = list(logs[team])
            known = {p for _, xi, _ in hist for p, (m, _) in xi.items() if m > 0}
            for r in wanted.get((fid, team), []):
                if r['pid'] in known and not r['injury']:
                    chances[(fid, r['pid'])] = pr.start_probability(pr.start_features(hist, r['pid'], kickoff))
            if lines.get((fid, team)):
                logs[team].append((kickoff, lines[(fid, team)], out[(fid, team)]))
    return chances


def predict(rows, params, base, chances, w):
    """v1.2's predictions with the blended chance of starting, through production's own functions."""
    groups = defaultdict(list)
    for i, r in enumerate(rows):
        groups[(r['fid'], r['team'])].append(i)
    order = iter([i for idx in groups.values() for i in idx])      # predict_team asks once a player, in order
    original = fm.minutes_expectation

    def blended(p_start, *rest):
        i = next(order)
        assert abs(p_start - base[i]['p_start']) < 1e-9
        c = chances.get((rows[i]['fid'], rows[i]['pid']))
        return original(p_start if c is None else blend(p_start, c, w), *rest)
    fm.minutes_expectation = blended
    try:
        return v12.predict(rows, params)
    finally:
        fm.minutes_expectation = original


def paired(new, old, clusters, rng):
    keys, inv = np.unique(clusters, return_inverse=True)
    diff = new - old
    sums, ns = np.bincount(inv, diff), np.bincount(inv)
    pick = rng.integers(0, len(keys), (DRAWS, len(keys)))
    boot = sums[pick].sum(1) / ns[pick].sum(1)
    return {'n': len(diff), 'base': float(old.mean()), 'new': float(new.mean()), 'diff': float(diff.mean()),
            'lo': float(np.percentile(boot, 2.5)), 'hi': float(np.percentile(boot, 97.5))}


def losses(rows, preds):
    col = lambda k: np.array([p[k] for p in preds], float)
    mins = np.array([r['minutes'] for r in rows], float)
    pts = np.array([r['actual_full'] for r in rows], float)
    ll = lambda p, y: -np.log(np.where(y, np.clip(p, 1e-6, 1), np.clip(1 - p, 1e-6, 1)))
    return {'minutes_mse': (col('exp_minutes') - mins) ** 2, 'points_mse': (col('expected_points') - pts) ** 2,
            'start_log_loss': ll(col('p_start'), np.array([r['started'] for r in rows], bool)),
            'play_log_loss': ll(col('p_play'), mins > 0), 'points_mae': abs(col('expected_points') - pts)}


def compare(rows, new, base):
    rng = np.random.default_rng(SEED)
    clusters = np.array([f"{r['season']}|{r['round']}" for r in rows])
    a, b = losses(rows, new), losses(rows, base)
    res = {k: paired(a[k], b[k], clusters, rng) for k in a}
    hour = np.array([r['minutes'] >= 60 for r in rows])
    for k in ('points_mse', 'points_mae'):
        res[k + '_played_an_hour'] = paired(a[k][hour], b[k][hour], clusters[hour], rng)
    return res


def main():
    raw = gzip.decompress(v12.INPUTS.read_bytes())
    d = json.loads(raw)
    rows, teams, _ = v1.replay(d)
    for x in (*rows, *teams):
        x['split'] = v1.split_of(x['kickoff'])
    rows = [r for r in rows if r['split'] and r['lam_for'] is not None]
    extra = v12.augment(d, rows, teams)
    params = v12.fit(rows, teams, [r['split'] == 'train' for r in rows], SAVE_PSEUDO, extra)
    chances = lineup_chances(d, rows)
    val, test = ([r for r in rows if r['split'] == s] for s in ('validation', 'test'))
    base = v12.predict(val, params)
    selection = {str(w): float(losses(val, predict(val, params, base, chances, w))['minutes_mse'].mean()) for w in WEIGHTS}
    w = float(min(selection, key=selection.get))
    base_test = v12.predict(test, params)
    res = compare(test, predict(test, params, base_test, chances, w), base_test)
    out = {'input_sha256': hashlib.sha256(raw).hexdigest(), 'code_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
           'validation_minutes_mse': {'base': float(losses(val, base)['minutes_mse'].mean()), **selection}, 'chosen_w': w,
           'blended_share_of_test': sum((r['fid'], r['pid']) in chances for r in test) / len(test), 'test': res,
           'criteria': {'minutes_better': res['minutes_mse']['hi'] < 0, 'points_no_worse': res['points_mse']['diff'] <= 0}}
    out['passed'] = all(out['criteria'].values())
    (ROOT / 'results.json').write_text(json.dumps(out, indent=1) + '\n')
    print(json.dumps(out, indent=1))


if __name__ == '__main__':
    main()
