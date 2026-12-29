"""How much a player's club counts in his rank: production against a smaller and a larger club
part. See DESIGN.md. Written before any result was read; never edited after. Reads
../club_level_speed/inputs.json.gz (the read-only extract)."""
from datetime import datetime, timezone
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
CENTRE, STRONG = 900., 1000.
SEED, DRAWS = 20260927, 2000
ARMS = {'production': 1., 'club_50': .5, 'club_75': .75, 'club_125': 1.25}


def parts(pct, club, pos):
    """(club's part, everything else) of production's outfield rank before the soft ceiling."""
    top = 1 + (pr.TOP_STATS - 1) * min(max((club - pr.TOP_STATS_FROM) / (pr.TOP_STATS_FULL - pr.TOP_STATS_FROM), 0.), 1.)
    stats = pr.OUT_STATS_WEIGHT * top * (pct - 50) + pr.ELITE_WEIGHT * max(0., pct - pr.ELITE_FROM)
    return (100 * min(club / pr.CLUB_RANK_MAX, 1),
            pr.POSITION_STATS.get(pos, 1.) * stats + pr.POSITION_OFFSET.get(pos, 0) - pr.OUT_CLUB_OFFSET)


def ability(pct, club, pos, w):
    if pos == 'GK':
        return pr.keeper_rank(pct, club)
    c, rest = parts(pct, club, pos)
    mid = 100 * CENTRE / pr.CLUB_RANK_MAX
    return pr.soft_ceiling(mid + w * (c - mid) + rest)


def ratio(x, y, split, weeks):
    """Club coefficient / stats coefficient (columns 0 and 1 of x, in rank points), least squares on
    the given rows; interval from resampling whole weeks."""
    x, y, weeks = x[split], y[split], weeks[split]
    keep = np.std(x, axis=0) > 1e-8
    assert keep[0] and keep[1]
    xx = np.column_stack((x[:, keep], np.ones(len(x))))
    labels, idx = np.unique(weeks, return_inverse=True)
    k = xx.shape[1]
    a, b = np.zeros((len(labels), k, k)), np.zeros((len(labels), k))
    for i in range(len(labels)):
        m = idx == i
        a[i], b[i] = xx[m].T @ xx[m], xx[m].T @ y[m]
    small = np.eye(k) * 1e-6

    def solve(counts):
        w = np.linalg.solve(np.tensordot(counts, a, 1) + small, counts @ b)
        return w[0], w[1]
    c, s = solve(np.ones(len(labels)))
    rng = np.random.default_rng(SEED)
    draws = [solve(np.bincount(rng.integers(0, len(labels), len(labels)), minlength=len(labels)).astype(float)) for _ in range(DRAWS)]
    return {'n': int(len(y)), 'weeks': int(len(labels)), 'club_per_point': float(c), 'stats_per_point': float(s),
            'ratio': float(c / s), 'ci95': np.quantile([p / q for p, q in draws], [.025, .975]).tolist()}


def compare(losses, weeks, m, arm):
    d = (losses[arm] - losses['production'])[m]
    return {'n': int(m.sum()), 'mean': float(d.mean()), 'relative': float(d.mean() / losses['production'][m].mean()),
            **ev.interval(d, weeks[m])}


def main():
    encoded = gzip.decompress(INPUTS.read_bytes())
    data = json.loads(encoded)
    print('replaying', flush=True)
    candidates, matches, _, _ = pcs.replay(data)
    rows = [r for r in candidates if r['performance'] is not None]
    for r in rows:
        assert abs(ability(r['values'][1], r['club'], r['position'], 1.) - r['values'][0]) < 1e-9
    ab = {arm: np.array([ability(r['values'][1], r['club'], r['position'], w) for r in rows]) for arm, w in ARMS.items()}
    dates = np.array([r['date'] for r in rows])
    train, val, test = dates < VAL_START, (dates >= VAL_START) & (dates < TEST_START), dates >= TEST_START
    pos = np.array([r['position'] for r in rows])
    club = np.array([r['club'] for r in rows])
    out_field = pos != 'GK'
    y = np.array([r['performance'] for r in rows])
    controls = ev.features(rows, sorted({r['league'] for r in rows if r['date'] < VAL_START}))
    all_weeks = np.array([ev.week(r['date']) for r in rows])
    weeks, tsel, tpos, tclub = all_weeks[test], out_field[test], pos[test], club[test]
    out = {'generated_at': datetime.now(timezone.utc).isoformat(), 'environment': data.get('environment'),
           'data_extracted_at': data['extracted_at'], 'input_sha256': hashlib.sha256(encoded).hexdigest(),
           'code_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
           'replay_code_sha256': pcs.CODE_SHA256,
           'model_source_sha256': hashlib.sha256((REPO / 'thecornerfc/models/player_ratings.py').read_bytes()).hexdigest(),
           'arms': ARMS, 'n': {'train': int(train.sum()), 'validation': int(val.sum()), 'test': int(test.sum()),
                               'test_primary': int(tsel.sum())}, 'players': {}}
    losses, scores = {}, {}
    for arm in ARMS:
        scores[arm], losses[arm] = ev.fit(np.column_stack((controls, ab[arm])), y, train, val, test, out_field)
        out['players'][arm] = {'validation_mse_primary': scores[arm], 'test_mse_primary': float(losses[arm][tsel].mean())}
    new = list(ARMS)[1:]
    for arm in new:
        o = out['players'][arm]
        o['delta_primary'] = compare(losses, weeks, tsel, arm)
        o['delta_strong_clubs'] = compare(losses, weeks, tsel & (tclub >= STRONG), arm)
        for g in sorted(set(tpos[tsel])):
            o['delta_' + g] = compare(losses, weeks, tpos == g, arm)
    chosen = min(new, key=lambda a: scores[a])
    c = out['players'][chosen]['delta_primary']
    passes = bool(c['relative'] <= -MIN_GAIN and c['ci95'][1] < 0)
    # Second look: first five appearances after changing clubs, the new club's level in the controls.
    moved = np.array([r['transfer_delta'] is not None for r in rows]) & out_field
    mrows = [r for r, m in zip(rows, moved) if m]
    own = np.array([r['controls'][:2] for r in rows], dtype=float)[:, :2]
    mc = np.column_stack((controls, own))[moved]
    mtrain, mval, mtest = train[moved], val[moved], test[moved]
    every = np.ones(len(mrows), dtype=bool)
    mloss = {arm: ev.fit(np.column_stack((mc, ab[arm][moved])), y[moved], mtrain, mval, mtest, every)[1] for arm in ARMS}
    mweeks = all_weeks[moved][mtest]
    out['movers'] = {'n': {'train': int(mtrain.sum()), 'validation': int(mval.sum()), 'test': int(mtest.sum())},
                     **{arm: {'test_mse': float(mloss[arm].mean())} for arm in ARMS}}
    for arm in new:
        out['movers'][arm]['delta'] = compare(mloss, mweeks, np.ones(int(mtest.sum()), dtype=bool), arm)
    pq = np.array([parts(r['values'][1], r['club'], r['position']) if r['position'] != 'GK' else (0., 0.) for r in rows])
    out['weight_measured'] = {
        'movers_all_periods': ratio(np.column_stack((pq[moved], mc)), y[moved], every, all_weeks[moved]),
        'movers_test_period': ratio(np.column_stack((pq[moved], mc)), y[moved], mtest, all_weeks[moved]),
        'all_outfield_test_period': ratio(np.column_stack((pq, controls)), y, test & out_field, all_weeks)}
    # Reported only: match result from the predicted XIs' mean Ability difference.
    md = np.array([m['date'] for m in matches])
    a, b, t = md < VAL_START, (md >= VAL_START) & (md < TEST_START), md >= TEST_START
    xi = lambda side, w: float(np.mean([ability(v[1], cl, p, w) for p, cl, v in side]))
    ml = {arm: ev.match_loss(matches, [xi(m['home'], w) - xi(m['away'], w) for m in matches], a, b, t) for arm, w in ARMS.items()}
    wk = np.array([m['week'] for m in matches])[t]
    out['matches'] = {'test_n': int(t.sum()), **{arm: {'log_loss': float(ml[arm].mean())} for arm in ARMS}}
    for arm in new:
        d = ml[arm] - ml['production']
        out['matches'][arm]['delta'] = {'mean': float(d.mean()), **ev.interval(d, wk)}
    base, after = float(losses['production'][tsel].mean()), float(losses[chosen][tsel].mean())
    out['summary'] = {
        'metric': 'mse', 'evaluation': 'backtest', 'unseen': 'partly',
        'label': f'Next-match adjusted provider rating, mean squared error, 2024-07 onwards, outfield players '
                 f'({int(tsel.sum()):,} rows): {chosen} (chosen on validation) against production',
        'n': int(tsel.sum()), 'baseline': base, 'after': after, 'delta': after - base,
        'interval': [float(x) for x in c['ci95']], 'passes': passes}
    (ROOT / 'results.json').write_text(json.dumps(out, indent=2, allow_nan=False) + '\n')
    print(json.dumps(out['summary'], indent=1))


if __name__ == '__main__':
    main()
