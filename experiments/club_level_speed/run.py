"""Club level in player Ability: long-term (production) against current and a 50/50 blend.
See DESIGN.md. Written and committed before any result was read; never edited after."""
from datetime import datetime, timezone
from collections import defaultdict
from pathlib import Path
import gzip
import hashlib
import importlib.util
import json
import sys

import numpy as np

ROOT = Path(__file__).parent
REPO = ROOT.parents[1]
sys.path.insert(0, str(REPO))
_spec = importlib.util.spec_from_file_location('pcs_run', REPO / 'experiments/player_club_strength/run.py')
pcs = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pcs)        # its replay, unchanged: chronological, no look-ahead

VAL_START, TEST_START = pcs.VAL_START, pcs.TEST_START
ARMS = {'long_term': lambda cur, lt: lt,               # production today
        'current': lambda cur, lt: cur,
        'blend': lambda cur, lt: (cur + lt) / 2}
SEED = 20260927
DRAWS = 2000
MIN_GAIN = 0.0025          # 0.25% of long-term's test MSE
FAST_GAP = 40              # subgroup: club's current rating this far from its long-term level


def arm_data(data, arm):
    """Same rows with the club level used for player windows swapped (columns 9 and 11)."""
    f = ARMS[arm]
    fixtures = []
    for r in data['fixtures']:
        r = list(r)
        if None not in (r[8], r[9], r[10], r[11]):
            r[9], r[11] = f(r[8], r[9]), f(r[10], r[11])
        fixtures.append(r)
    return dict(data, fixtures=fixtures)


def week(date):
    return datetime.fromisoformat(date).strftime('%G-%V')


def interval(delta, clusters):
    totals = defaultdict(lambda: [0., 0])
    for d, c in zip(delta, clusters):
        totals[c][0] += float(d); totals[c][1] += 1
    a = np.asarray(list(totals.values()))
    rng = np.random.default_rng(SEED)
    draws = [(lambda s: s[0] / s[1])(a[rng.integers(0, len(a), len(a))].sum(axis=0)) for _ in range(DRAWS)]
    return {'clusters': len(a), 'ci95': np.quantile(draws, [.025, .975]).tolist()}


def features(rows, leagues):
    # Arm-independent controls only: opponent's current rating, home, age, age², minutes share,
    # log window minutes, position and league. No own-club term: the club enters only through Ability.
    c = np.array([r['controls'][3:9] + r['controls'][9:] for r in rows], dtype=float)
    lg = np.array([[int(r['league'] == x) for x in leagues] for r in rows], dtype=float)
    return np.column_stack((c, lg))


def fit(x, y, train, val, test):
    best = None
    for alpha in (1., 100., 10000.):
        mean, sd = pcs.normalize_fit(x[train]); xx = pcs.design(x, mean, sd)
        w = pcs.ridge(xx[train], y[train], alpha)
        score = float(np.mean((xx[val] @ w - y[val]) ** 2))
        if best is None or score < best[0]:
            best = (score, alpha)
    dev = train | val
    mean, sd = pcs.normalize_fit(x[dev]); xx = pcs.design(x, mean, sd)
    w = pcs.ridge(xx[dev], y[dev], best[1])
    return best[0], (xx[test] @ w - y[test]) ** 2


def match_fit(rows, diffs, train, val, test):
    y = np.array([r['y'] for r in rows])
    x = np.array(diffs, dtype=float)[:, None]
    best = None
    for alpha in (.0001, .001, .01, .1):
        mean, sd = pcs.normalize_fit(x[train]); xx = pcs.design(x, mean, sd)
        w = pcs.logistic(xx[train], y[train], alpha)
        p = pcs.probs(xx[val], w)
        score = float(-np.log(p[np.arange(val.sum()), y[val]]).mean())
        if best is None or score < best[0]:
            best = (score, alpha)
    dev = train | val
    mean, sd = pcs.normalize_fit(x[dev]); xx = pcs.design(x, mean, sd)
    w = pcs.logistic(xx[dev], y[dev], best[1])
    p = pcs.probs(xx[test], w)
    return best[0], -np.log(p[np.arange(test.sum()), y[test]])


def main():
    encoded = gzip.decompress((ROOT / 'inputs.json.gz').read_bytes())
    data = json.loads(encoded)
    players, matches, keys = {}, {}, None
    for arm in ARMS:
        print('replaying', arm, flush=True)
        candidates, match_rows, _, _ = pcs.replay(arm_data(data, arm))
        rows = [r for r in candidates if r['performance'] is not None]
        k = [(r['player'], r['team'], r['date']) for r in rows]
        assert keys is None or k == keys, 'arms must score the same rows'
        keys = k
        players[arm] = rows; matches[arm] = match_rows
    base = players['long_term']
    dates = np.array([r['date'] for r in base])
    train, val, test = dates < VAL_START, (dates >= VAL_START) & (dates < TEST_START), dates >= TEST_START
    y = np.array([r['performance'] for r in base])
    leagues = sorted({r['league'] for r in base if r['date'] < VAL_START})
    controls = features(base, leagues)
    out = {'generated_at': datetime.now(timezone.utc).isoformat(),
           'environment': data.get('environment'), 'data_extracted_at': data['extracted_at'],
           'input_sha256': hashlib.sha256(encoded).hexdigest(),
           'code_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
           'replay_code_sha256': pcs.CODE_SHA256,
           'model_source_sha256': hashlib.sha256((REPO / 'thecornerfc/models/player_ratings.py').read_bytes()).hexdigest(),
           'n': {'train': int(train.sum()), 'validation': int(val.sum()), 'test': int(test.sum())},
           'players': {}}
    test_rows = [r for r, t in zip(base, test) if t]
    weeks = [week(r['date']) for r in test_rows]
    ids = [r['player'] for r in test_rows]
    _, controls_only = fit(controls, y, train, val, test)
    out['players']['controls_only_mse'] = float(controls_only.mean())
    losses, val_scores = {}, {}
    for arm in ARMS:
        x = np.column_stack((controls, [r['values'][0] for r in players[arm]]))
        val_scores[arm], losses[arm] = fit(x, y, train, val, test)
        out['players'][arm] = {'validation_mse': val_scores[arm], 'test_mse': float(losses[arm].mean())}
    chosen = min(('current', 'blend'), key=lambda a: val_scores[a])
    delta = losses[chosen] - losses['long_term']
    ci = interval(delta, weeks)
    relative = float(delta.mean() / losses['long_term'].mean())
    out['primary'] = {'chosen_on_validation': chosen, 'delta_mse': float(delta.mean()),
                      'relative': relative, **ci,
                      'player_clusters': interval(delta, ids),
                      'passes': bool(relative <= -MIN_GAIN and ci['ci95'][1] < 0)}
    for arm in ('current', 'blend'):
        d = losses[arm] - losses['long_term']
        out['players'][arm]['delta_vs_long_term'] = {'mean': float(d.mean()), **interval(d, weeks)}
    # Each test row's club gap at that match: rows carry team and date, fixtures carry both.
    by_team_date = {}
    for r in data['fixtures']:
        if None not in (r[8], r[9], r[10], r[11]):
            by_team_date[(r[4], r[1][:10])] = r[8] - r[9]; by_team_date[(r[5], r[1][:10])] = r[10] - r[11]
    g = np.array([by_team_date.get((r['team'], r['date']), 0.) for r in test_rows])
    groups = {f'current_above_long_term_by_{FAST_GAP}': g >= FAST_GAP,
              f'current_below_long_term_by_{FAST_GAP}': g <= -FAST_GAP,
              'within': np.abs(g) < FAST_GAP}
    out['subgroups'] = {}
    for name, mask in groups.items():
        if not mask.any():
            continue
        out['subgroups'][name] = {'n': int(mask.sum()), 'long_term_mse': float(losses['long_term'][mask].mean())}
        for arm in ('current', 'blend'):
            d = losses[arm][mask] - losses['long_term'][mask]
            out['subgroups'][name][arm] = {'delta_mse': float(d.mean()),
                                           **interval(d, [w for w, b in zip(weeks, mask) if b])}
    # Secondary, reported only: match result from the two predicted XIs' mean Ability difference.
    mkeys = [m['fixture'] for m in matches['long_term']]
    mm = {}
    for arm in ARMS:
        assert [m['fixture'] for m in matches[arm]] == mkeys
        mm[arm] = [float(np.mean([v[2][0] for v in m['home']]) - np.mean([v[2][0] for v in m['away']])) for m in matches[arm]]
    mrows = matches['long_term']
    md = np.array([m['date'] for m in mrows])
    mtrain, mval, mtest = md < VAL_START, (md >= VAL_START) & (md < TEST_START), md >= TEST_START
    mweeks = [m['week'] for m, t in zip(mrows, mtest) if t]
    mloss = {arm: match_fit(mrows, mm[arm], mtrain, mval, mtest)[1] for arm in ARMS}
    out['matches'] = {'test_n': int(mtest.sum()), **{arm: {'log_loss': float(mloss[arm].mean())} for arm in ARMS}}
    for arm in ('current', 'blend'):
        d = mloss[arm] - mloss['long_term']
        out['matches'][arm]['delta_vs_long_term'] = {'mean': float(d.mean()), **interval(d, mweeks)}
    (ROOT / 'results.json').write_text(json.dumps(out, indent=2, allow_nan=False) + '\n')
    print(json.dumps(out['primary'], indent=1))


if __name__ == '__main__':
    main()
