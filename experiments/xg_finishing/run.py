"""Finishing from expected goals: production against two finishing recipes built from each
player's share of his side's xG. See DESIGN.md. Written before any result was read; never edited
after. Reads ../club_level_speed/inputs.json.gz (the same read-only extract)."""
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
VAL_START, TEST_START = pcs.VAL_START, pcs.TEST_START
MIN_GAIN = 0.005           # 0.5% of production's MSE on the primary rows
GROUPS = ('ST', 'W', 'AM')
NST = len(pr.STATS) - 3    # stat columns in an extract appearance row, from column 8
COL = {k: 8 + i for i, k in enumerate(pr.STATS[3:])}
ARMS = {'production': None, 'xg_only': {'xg': 1.0}, 'xg_plus_skill': {'xg_fin': 1.0}}
NAMED = {1100: 'Haaland', 184: 'Kane', 278: 'Mbappe', 306: 'Salah', 386828: 'Lamine Yamal'}
K = None                   # shots on target for half of over-performance to count (measured)


def player_xg(data):
    """Each appearance row with its pxg appended, and the constants (c, R, K) it was built with:
    the side's xG split by shots on target where the side has xG, R x shots on target where not.
    c, R and K from training rows only (before VAL_START)."""
    fx = {f[0]: f for f in data['fixtures']}
    son = defaultdict(float)
    for a in data['apps']:
        son[(a[0], a[1])] += a[COL['shots_on']] or 0

    def own_xg(a):
        f = fx[a[0]]
        return f[13] if a[1] == f[4] else f[12]

    def share(a):
        t = son[(a[0], a[1])]
        return own_xg(a) * (a[COL['shots_on']] or 0) / t if t > 0 else 0.

    train = [a for a in data['apps'] if fx[a[0]][1][:10] < VAL_START]
    g_x = sum(a[COL['goals']] or 0 for a in train if own_xg(a) is not None)
    s_x = sum(share(a) for a in train if own_xg(a) is not None)
    c = g_x / s_x
    R = sum(a[COL['goals']] or 0 for a in train) / sum(a[COL['shots_on']] or 0 for a in train)
    rows = []
    for a in data['apps']:
        x = c * share(a) if own_xg(a) is not None else R * (a[COL['shots_on']] or 0)
        rows.append(list(a) + [x])
    # K: player-seasons before VAL_START, matches with xG only, 10+ shots on target
    seasons = defaultdict(lambda: [0., 0., 0.])
    for a, r in zip(data['apps'], rows):
        f = fx[a[0]]
        if f[1][:10] < VAL_START and own_xg(a) is not None:
            s = seasons[(a[2], f[3])]
            s[0] += a[COL['goals']] or 0; s[1] += r[-1]; s[2] += a[COL['shots_on']] or 0
    s = np.array([v for v in seasons.values() if v[2] >= 10])
    p = s[:, 0].sum() / s[:, 2].sum()
    rate = (s[:, 0] - s[:, 1]) / s[:, 2]
    mean = np.average(rate, weights=s[:, 2])
    obs = np.average((rate - mean) ** 2, weights=s[:, 2])
    noise = p * (1 - p) * len(s) / s[:, 2].sum()
    true = obs - noise
    k = 1000. if true <= 0 else float(min(max(p * (1 - p) / true, 10.), 1000.))
    return rows, {'c': c, 'R': R, 'K': k, 'p': p, 'seasons': int(len(s)), 'true_sd': float(np.sqrt(max(true, 0)))}


_row_stats, _add_season, _metrics = pr._row_stats, pr._add_season, pr.metrics


def row_stats(r):
    d = _row_stats(r)
    extra = r['stats'][NST:]
    d['pxg'] = extra[0] if extra else 0.
    return d


def add_season(entry, row, rating=None):
    _add_season(entry, row, rating)
    entry['sums']['pxg'] = entry['sums'].get('pxg', 0.) + (row[11 + NST] if len(row) > 12 + NST else 0.)


def metrics(s):
    m = _metrics(s)
    if m is None:
        return None
    mins, x, n = s['minutes'], s.get('pxg', 0.), s['shots_on']
    m['xg'] = x * 90 / mins
    m['xg_fin'] = (x + (s['goals'] - x) * n / (n + K)) * 90 / mins
    return m


def main():
    global K
    encoded = gzip.decompress(INPUTS.read_bytes())
    data = json.loads(encoded)
    original = data['apps']
    data['apps'], consts = player_xg(data)
    K = consts['K']
    print('constants', consts, flush=True)
    pr._row_stats, pr._add_season, pr.metrics = row_stats, add_season, metrics
    skills, weights = dict(pr.SKILLS), dict(pr.WEIGHTS)
    ab, mdiff, rows, matches, keys, mkeys, named = {}, {}, None, None, None, None, {}
    for arm, recipe in ARMS.items():
        pr.SKILLS['finishing'] = skills['finishing'] if recipe is None else recipe
        for g, mix in pr.SKILL_MIX.items():
            pr.WEIGHTS[g] = weights[g] if recipe is None else pr._skill_weights(mix)
        print('replaying', arm, recipe, flush=True)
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
    pr.SKILLS.update(skills); pr.WEIGHTS.update(weights)
    pr._row_stats, pr._add_season, pr.metrics = _row_stats, _add_season, _metrics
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
           'data_extracted_at': data['extracted_at'], 'input_sha256': hashlib.sha256(encoded).hexdigest(),
           'code_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
           'replay_code_sha256': pcs.CODE_SHA256,
           'model_source_sha256': hashlib.sha256((REPO / 'thecornerfc/models/player_ratings.py').read_bytes()).hexdigest(),
           'arms': ARMS, 'constants': consts,
           'n': {'train': int(train.sum()), 'validation': int(val.sum()), 'test': int(test.sum()),
                 'test_primary': int(tsel.sum())}, 'named_latest_ability': named, 'players': {}}
    losses, val_scores = {}, {}
    for arm in ARMS:
        val_scores[arm], losses[arm] = ev.fit(np.column_stack((controls, ab[arm])), y, train, val, test, sel)
        out['players'][arm] = {'validation_mse_primary': val_scores[arm],
                               'test_mse_primary': float(losses[arm][tsel].mean()), 'test_mse_all': float(losses[arm].mean())}
    for arm in list(ARMS)[1:]:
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
    chosen = min(list(ARMS)[1:], key=lambda a: val_scores[a])
    c = out['players'][chosen]
    out['primary'] = {'chosen_on_validation': chosen, 'primary_relative': c['delta_primary']['relative'],
                      'primary_ci95': c['delta_primary']['ci95'], 'all_mean': c['delta_all']['mean'],
                      'passes': bool(c['delta_primary']['relative'] <= -MIN_GAIN and c['delta_primary']['ci95'][1] < 0
                                     and c['delta_all']['mean'] <= 0)}
    md = np.array([m['date'] for m in matches])
    mtrain, mval, mtest = md < VAL_START, (md >= VAL_START) & (md < TEST_START), md >= TEST_START
    mweeks = [m['week'] for m, t in zip(matches, mtest) if t]
    mloss = {arm: ev.match_loss(matches, mdiff[arm], mtrain, mval, mtest) for arm in ARMS}
    out['matches'] = {'test_n': int(mtest.sum()), **{arm: {'log_loss': float(mloss[arm].mean())} for arm in ARMS}}
    for arm in list(ARMS)[1:]:
        d = mloss[arm] - mloss['production']
        out['matches'][arm]['delta'] = {'mean': float(d.mean()), **ev.interval(d, mweeks)}
    (ROOT / 'results.json').write_text(json.dumps(out, indent=2, allow_nan=False) + '\n')
    print(json.dumps(out['primary'], indent=1))


if __name__ == '__main__':
    main()
