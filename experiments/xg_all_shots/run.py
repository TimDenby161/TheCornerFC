"""Finishing from expected goals, counting all shots: production's player xG (split by shots on
target) against the side's xG split by total shots. See DESIGN.md. Written before any result was
read; never edited after. Reads ../club_level_speed/inputs.json.gz and
../player_extras/inputs.json.gz (read-only extracts)."""
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
import gc
import gzip
import hashlib
import importlib.util
import json
import sys

import numpy as np

ROOT = Path(__file__).parent
REPO = ROOT.parents[1]
sys.path.insert(0, str(REPO))
from thecornerfc.models import player_ratings as pr  # noqa: E402


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, REPO / path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


pcs = _load('pcs_run', 'experiments/player_club_strength/run.py')     # its replay, unchanged
ev = _load('padj_run', 'experiments/possession_adjusted/run.py')      # its evaluator's helpers, unchanged

INPUTS = REPO / 'experiments/club_level_speed/inputs.json.gz'
EXTRAS = REPO / 'experiments/player_extras/inputs.json.gz'
VAL_START, TEST_START = pcs.VAL_START, pcs.TEST_START
MIN_GAIN = 0.005           # 0.5% of production's MSE on the primary rows
GROUPS = ('ST', 'W', 'AM')
NST = len(pr.STATS) - 3    # stat columns in an extract appearance row, from column 8
COL = {k: 8 + i for i, k in enumerate(pr.STATS[3:])}
ARMS = ('production', 'all_shots', 'all_shots_counted')
NAMED = {1100: 'Haaland', 184: 'Kane', 278: 'Mbappe', 306: 'Salah', 386828: 'Lamine Yamal'}
K_MIN_SHOTS = 25
MODE = {'count': False, 'K': None}


def shots_all(data, extras):
    """Total shots per extract appearance: max(shots, shots on target); missing counts as none."""
    i = extras['columns'].index('shots')
    got = {(r[0], r[1], r[2]): r[i] for r in extras['apps']}
    out, missing = [], 0
    for a in data['apps']:
        k = (a[0], a[1], a[2])
        if k not in got:
            missing += 1
        out.append(float(max(got.get(k) or 0, a[COL['shots_on']] or 0)))
    return out, missing


def production_xg(data):
    """Production's own player_xg on replay-shaped rows: the same numbers the live job builds."""
    fx = {f[0]: f for f in data['fixtures']}
    rows = []
    for a in data['apps']:
        f = fx[a[0]]
        rows.append(tuple(a[:8]) + (f[3], f[2], 'FT') + tuple(a[8:]) + (f[12] if a[1] == f[4] else f[13],))
    return [r[-2] for r in pr.player_xg(rows)]


def all_shots_xg(data, shots):
    """The side's xG split by total shots, c and R from training rows; K for the counted arm."""
    fx = {f[0]: f for f in data['fixtures']}
    side = defaultdict(float)
    for a, s in zip(data['apps'], shots):
        side[(a[0], a[1])] += s

    def own_xg(a):
        f = fx[a[0]]
        return f[13] if a[1] == f[4] else f[12]

    def share(a, s):
        t = side[(a[0], a[1])]
        return own_xg(a) * s / t if t > 0 else 0.

    train = [(a, s) for a, s in zip(data['apps'], shots) if fx[a[0]][1][:10] < VAL_START]
    c = sum(a[COL['goals']] or 0 for a, s in train if own_xg(a) is not None) / \
        sum(share(a, s) for a, s in train if own_xg(a) is not None)
    R = sum(a[COL['goals']] or 0 for a, _ in train) / sum(s for _, s in train)
    xs = [c * share(a, s) if own_xg(a) is not None else R * s for a, s in zip(data['apps'], shots)]
    seasons = defaultdict(lambda: [0., 0., 0.])
    for a, s, x in zip(data['apps'], shots, xs):
        f = fx[a[0]]
        if f[1][:10] < VAL_START and own_xg(a) is not None:
            v = seasons[(a[2], f[3])]
            v[0] += a[COL['goals']] or 0; v[1] += x; v[2] += s
    arr = np.array([v for v in seasons.values() if v[2] >= K_MIN_SHOTS])
    p = arr[:, 0].sum() / arr[:, 2].sum()
    rate = (arr[:, 0] - arr[:, 1]) / arr[:, 2]
    mean = np.average(rate, weights=arr[:, 2])
    obs = np.average((rate - mean) ** 2, weights=arr[:, 2])
    true = obs - p * (1 - p) * len(arr) / arr[:, 2].sum()
    k = 1000. if true <= 0 else float(min(max(p * (1 - p) / true, 10.), 1000.))
    return xs, {'c': c, 'R': R, 'K': k, 'p': float(p), 'seasons': int(len(arr)),
                'true_sd': float(np.sqrt(max(true, 0)))}


_row_xg, _row_stats, _add_season, _metrics = pr._row_xg, pr._row_stats, pr._add_season, pr.metrics


def row_xg(stats):
    # the arm's xG is the first column after the stats (then total shots, then the opponent's xG)
    return (stats[NST] or 0.) if len(stats) > NST else _row_xg(stats)


def row_stats(r):
    d = _row_stats(r)
    d['shots_all'] = r['stats'][NST + 1] if len(r['stats']) > NST + 1 else 0.
    return d


def add_season(entry, row, rating=None):
    _add_season(entry, row, rating)
    entry['sums']['shots_all'] = entry['sums'].get('shots_all', 0.) + (row[12 + NST] if len(row) > 13 + NST else 0.)


def metrics(s):
    m = _metrics(s)
    if m is None or not MODE['count']:
        return m
    x, n = s.get('pxg', 0.), s.get('shots_all', 0.)
    m['xg_fin'] = (x + (s['goals'] - x) * n / (n + MODE['K'])) * 90 / s['minutes']
    return m


def main():
    raw_a, raw_e = INPUTS.read_bytes(), EXTRAS.read_bytes()
    data = json.loads(gzip.decompress(raw_a))
    extras = json.loads(gzip.decompress(raw_e))
    original = data['apps']
    shots, missing = shots_all(data, extras)
    xg_prod = production_xg(data)
    xg_new, consts = all_shots_xg(data, shots)
    del extras; gc.collect()
    consts.update({'missing_from_extras': missing, 'appearances': len(original),
                   'with_more_shots_than_on_target': int(sum(s > (a[COL['shots_on']] or 0) for a, s in zip(original, shots))),
                   'production': {'XG_SCALE': pr.XG_SCALE, 'GOALS_PER_SHOT_ON': pr.GOALS_PER_SHOT_ON, 'K': pr.FINISHING_K}})
    print('constants', consts, flush=True)
    pr._row_xg, pr._row_stats, pr._add_season, pr.metrics = row_xg, row_stats, add_season, metrics
    ab, mdiff, rows, matches, keys, mkeys, named = {}, {}, None, None, None, None, {}
    for arm in ARMS:
        xs = xg_prod if arm == 'production' else xg_new
        MODE.update(count=arm == 'all_shots_counted', K=consts['K'])
        data['apps'] = [list(a) + [x, s] for a, x, s in zip(original, xs, shots)]
        print('replaying', arm, flush=True)
        candidates, match_rows, _, _ = pcs.replay(data)
        latest = {}
        for r in candidates:
            if r['player'] in NAMED and (r['player'] not in latest or r['date'] >= latest[r['player']][0]):
                latest[r['player']] = (r['date'], r['values'][0])
        named[arm] = {NAMED[p]: {'date': d, 'ability': float(v)} for p, (d, v) in latest.items()}
        arm_rows = [r for r in candidates if r['performance'] is not None]
        k = [(r['player'], r['team'], r['date'], r['position']) for r in arm_rows]
        assert keys is None or k == keys, 'arms must score the same rows'
        mk = [m['fixture'] for m in match_rows]
        assert mkeys is None or mk == mkeys, 'arms must score the same matches'
        keys, mkeys = k, mk
        ab[arm] = np.array([r['values'][0] for r in arm_rows])
        mdiff[arm] = [float(np.mean([v[2][0] for v in m['home']]) - np.mean([v[2][0] for v in m['away']])) for m in match_rows]
        if rows is None:
            rows, matches = arm_rows, match_rows
        del candidates, match_rows, arm_rows; gc.collect()
    pr._row_xg, pr._row_stats, pr._add_season, pr.metrics = _row_xg, _row_stats, _add_season, _metrics
    MODE.update(count=False)
    data['apps'] = original
    dates = np.array([r['date'] for r in rows])
    train, val, test = dates < VAL_START, (dates >= VAL_START) & (dates < TEST_START), dates >= TEST_START
    pos = np.array([r['position'] for r in rows])
    sel = np.isin(pos, GROUPS)
    y = np.array([r['performance'] for r in rows])
    controls = ev.features(rows, sorted({r['league'] for r in rows if r['date'] < VAL_START}))
    test_rows = [r for r, t in zip(rows, test) if t]
    weeks = np.array([ev.week(r['date']) for r in test_rows])
    tsel, tpos = sel[test], pos[test]
    out = {'generated_at': datetime.now(timezone.utc).isoformat(), 'environment': data.get('environment'),
           'data_extracted_at': data['extracted_at'],
           'input_sha256': hashlib.sha256(hashlib.sha256(raw_a).digest() + hashlib.sha256(raw_e).digest()).hexdigest(),
           'code_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
           'replay_code_sha256': pcs.CODE_SHA256,
           'model_source_sha256': hashlib.sha256((REPO / 'thecornerfc/models/player_ratings.py').read_bytes()).hexdigest(),
           'arms': list(ARMS), 'constants': consts,
           'n': {'train': int(train.sum()), 'validation': int(val.sum()), 'test': int(test.sum()),
                 'test_primary': int(tsel.sum())}, 'named_latest_ability': named, 'players': {}}
    losses, val_scores = {}, {}
    for arm in ARMS:
        val_scores[arm], losses[arm] = ev.fit(np.column_stack((controls, ab[arm])), y, train, val, test, sel)
        out['players'][arm] = {'validation_mse_primary': val_scores[arm],
                               'test_mse_primary': float(losses[arm][tsel].mean()), 'test_mse_all': float(losses[arm].mean())}
    for arm in ARMS[1:]:
        d = losses[arm] - losses['production']
        o = out['players'][arm]
        o['delta_all'] = {'mean': float(d.mean()), **ev.interval(d, weeks)}
        o['delta_primary'] = {'mean': float(d[tsel].mean()), 'relative': float(d[tsel].mean() / losses['production'][tsel].mean()),
                              **ev.interval(d[tsel], weeks[tsel])}
        for g in sorted(set(tpos)):
            m = tpos == g
            o['delta_' + g] = {'n': int(m.sum()), 'relative': float(d[m].mean() / losses['production'][m].mean()),
                               **ev.interval(d[m], weeks[m])}
        moved = ab[arm][test] - ab['production'][test]
        o['ability_shift'] = {g: {'mean': float(moved[tpos == g].mean()), 'mean_abs': float(np.abs(moved[tpos == g]).mean())}
                              for g in GROUPS}
    chosen = min(ARMS[1:], key=lambda a: val_scores[a])
    c = out['players'][chosen]
    passes = bool(c['delta_primary']['relative'] <= -MIN_GAIN and c['delta_primary']['ci95'][1] < 0
                  and c['delta_all']['mean'] <= 0)
    out['primary'] = {'chosen_on_validation': chosen, 'primary_relative': c['delta_primary']['relative'],
                      'primary_ci95': c['delta_primary']['ci95'], 'all_mean': c['delta_all']['mean'], 'passes': passes}
    md = np.array([m['date'] for m in matches])
    mtrain, mval, mtest = md < VAL_START, (md >= VAL_START) & (md < TEST_START), md >= TEST_START
    mweeks = [m['week'] for m, t in zip(matches, mtest) if t]
    mloss = {arm: ev.match_loss(matches, mdiff[arm], mtrain, mval, mtest) for arm in ARMS}
    out['matches'] = {'test_n': int(mtest.sum()), **{arm: {'log_loss': float(mloss[arm].mean())} for arm in ARMS}}
    for arm in ARMS[1:]:
        d = mloss[arm] - mloss['production']
        out['matches'][arm]['delta'] = {'mean': float(d.mean()), **ev.interval(d, mweeks)}
    base, after = float(losses['production'][tsel].mean()), float(losses[chosen][tsel].mean())
    out['summary'] = {
        'metric': 'mse', 'evaluation': 'backtest', 'unseen': 'partly',
        'label': f'Next-match adjusted provider rating, mean squared error, 2024-07 onwards, ST, W and AM rows '
                 f'({int(tsel.sum()):,}): {chosen} (chosen on validation) against production',
        'n': int(tsel.sum()), 'baseline': base, 'after': after, 'delta': after - base,
        'interval': [float(x) for x in c['delta_primary']['ci95']], 'passes': passes}
    (ROOT / 'results.json').write_text(json.dumps(out, indent=2, allow_nan=False) + '\n')
    print(json.dumps(out['summary'], indent=1))


if __name__ == '__main__':
    main()
