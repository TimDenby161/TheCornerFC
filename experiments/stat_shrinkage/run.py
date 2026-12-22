"""Per-stat shrinkage for players with few minutes: production against each metric pulled towards
its position's mean by its own measured reliability. See DESIGN.md. Written before any result was
read; never edited after. Reads ../club_level_speed/inputs.json.gz (the read-only extract)."""
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
import gc
import gzip
import hashlib
import importlib.util
import json
import math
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
VAL_START, TEST_START, NORM_END = pcs.VAL_START, pcs.TEST_START, pcs.NORM_END
MIN_GAIN = 0.005           # 0.5% of production's MSE on the primary rows
FEW_MINUTES = 900          # primary rows: under this many minutes in the player's window
HALF_MIN, SEASON_MIN, M0_CAP = 300, 900, 20000.
ARMS = {'production': None, 'eb_half': .5, 'eb_one': 1., 'eb_two': 2.}

_metrics, _position, _temporal_norms = pr.metrics, pr.Window.position, pcs.temporal_norms
STATE = {'scale': None, 'pos': None, 'norms': None, 'm0': None}


def measure_m0(data):
    """M0[g][k]: split-half reliability of each metric, player-seasons before NORM_END in the
    reference leagues, 900+ minutes, each half 300+ minutes."""
    byfid = {f[0]: f for f in data['fixtures']}
    new = lambda: {'sums': dict.fromkeys(pr.SUMS, 0.), 'roles': Counter(), 'broad': Counter()}
    full, halves, count = defaultdict(new), defaultdict(new), Counter()
    for a in data['apps']:
        f = byfid[a[0]]
        if f[1][:10] >= NORM_END or f[2] not in pr.REFERENCE:
            continue
        row = a[:8] + [f[3], f[2], 'FT'] + a[8:] + [f[12] if a[1] == f[4] else f[13]]
        key = (row[2], row[8])
        pr._add_season(full[key], row)
        pr._add_season(halves[key + (count[key] % 2,)], row)
        count[key] += 1
    pairs = defaultdict(lambda: defaultdict(list))
    for key, entry in full.items():
        h = [halves.get(key + (i,)) for i in (0, 1)]
        if entry['sums']['minutes'] < SEASON_MIN or None in h or min(x['sums']['minutes'] for x in h) < HALF_MIN:
            continue
        pos = pr.season_group(entry)
        if pos not in pr.WEIGHTS:
            continue
        m1, m2 = _metrics(h[0]['sums']), _metrics(h[1]['sums'])
        for k in pr.WEIGHTS[pos]:
            if m1.get(k) is not None and m2.get(k) is not None:
                pairs[pos][k].append((m1[k], m2[k], h[0]['sums']['minutes'], h[1]['sums']['minutes']))
    m0, detail = {}, {}
    for pos, by in pairs.items():
        m0[pos], detail[pos] = {}, {}
        for k, v in by.items():
            a = np.array(v)
            if len(a) < 30:
                continue
            x1, x2 = a[:, 0], a[:, 1]
            mu = (x1.mean() + x2.mean()) / 2
            true = float(np.mean((x1 - mu) * (x2 - mu)))
            c = float(np.mean((x1 - x2) ** 2) / np.mean(1 / a[:, 2] + 1 / a[:, 3]))
            m = M0_CAP if true <= 0 else float(min(max(c / true, 0.), M0_CAP))
            m0[pos][k] = m
            detail[pos][k] = {'n': int(len(a)), 'M0': m, 'reliability_at_900': 900 / (900 + m)}
    return m0, detail


def position(self):
    p = _position(self)
    STATE['pos'] = p
    return p


def metrics(s):
    m = _metrics(s)
    pos, STATE['pos'] = STATE['pos'], None
    if m is None or STATE['scale'] is None or pos is None:
        return m
    mins = s['minutes']
    m0, norms = STATE['m0'].get(pos, {}), STATE['norms'].get(pos, {})
    for k, (mean, _) in norms.items():
        if m.get(k) is not None and k in m0:
            m[k] = mean + (m[k] - mean) * mins / (mins + STATE['scale'] * m0[k])
    return m


def temporal_norms(apps, offsets):
    scale, STATE['scale'] = STATE['scale'], None       # production's norms, never shrunk
    norms = _temporal_norms(apps, offsets)
    STATE['scale'], STATE['norms'] = scale, norms
    return norms


def main():
    encoded = gzip.decompress(INPUTS.read_bytes())
    data = json.loads(encoded)
    m0, m0_detail = measure_m0(data)
    STATE['m0'] = m0
    print('M0 measured for', {p: len(v) for p, v in m0.items()}, flush=True)
    pr.metrics, pr.Window.position, pcs.temporal_norms = metrics, position, temporal_norms
    ab, mdiff, rows, matches, keys, mkeys = {}, {}, None, None, None, None
    try:
        for arm, scale in ARMS.items():
            STATE['scale'], STATE['pos'] = scale, None
            print('replaying', arm, scale, flush=True)
            candidates, match_rows, _, _ = pcs.replay(data)
            arm_rows = [r for r in candidates if r['performance'] is not None]
            k = [(r['player'], r['team'], r['date'], r['position']) for r in arm_rows]
            assert keys is None or k == keys, 'arms must score the same rows'
            mk = [m['fixture'] for m in match_rows]
            assert mkeys is None or mk == mkeys, 'arms must score the same matches'
            keys, mkeys = k, mk
            ab[arm] = np.array([r['values'][0] for r in arm_rows])
            mdiff[arm] = [float(np.mean([v[2][0] for v in m['home']]) - np.mean([v[2][0] for v in m['away']]))
                          for m in match_rows]
            if rows is None:
                rows, matches = arm_rows, match_rows
            del candidates, match_rows, arm_rows; gc.collect()
    finally:
        pr.metrics, pr.Window.position, pcs.temporal_norms = _metrics, _position, _temporal_norms
    dates = np.array([r['date'] for r in rows])
    train, val, test = dates < VAL_START, (dates >= VAL_START) & (dates < TEST_START), dates >= TEST_START
    pos = np.array([r['position'] for r in rows])
    sel = np.array([r['controls'][8] < math.log1p(FEW_MINUTES) for r in rows])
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
           'arms': ARMS, 'm0': m0_detail,
           'n': {'train': int(train.sum()), 'validation': int(val.sum()), 'test': int(test.sum()),
                 'test_primary': int(tsel.sum())}, 'players': {}}
    losses, val_scores = {}, {}
    for arm in ARMS:
        val_scores[arm], losses[arm] = ev.fit(np.column_stack((controls, ab[arm])), y, train, val, test, sel)
        out['players'][arm] = {'validation_mse_primary': val_scores[arm],
                               'test_mse_primary': float(losses[arm][tsel].mean()), 'test_mse_all': float(losses[arm].mean())}
    for arm in list(ARMS)[1:]:
        d = losses[arm] - losses['production']
        o = out['players'][arm]
        o['delta_all'] = {'mean': float(d.mean()), 'relative': float(d.mean() / losses['production'].mean()),
                          **ev.interval(d, weeks)}
        o['delta_primary'] = {'mean': float(d[tsel].mean()), 'relative': float(d[tsel].mean() / losses['production'][tsel].mean()),
                              **ev.interval(d[tsel], weeks[tsel])}
        for g in sorted(set(tpos)):
            m = tpos == g
            o['delta_' + g] = {'n': int(m.sum()), 'relative': float(d[m].mean() / losses['production'][m].mean()),
                               **ev.interval(d[m], weeks[m])}
        moved = ab[arm][test] - ab['production'][test]
        o['ability_shift'] = {'few_minutes': {'mean': float(moved[tsel].mean()), 'mean_abs': float(np.abs(moved[tsel]).mean())},
                              'others': {'mean': float(moved[~tsel].mean()), 'mean_abs': float(np.abs(moved[~tsel]).mean())}}
    chosen = min(list(ARMS)[1:], key=lambda a: val_scores[a])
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
    for arm in list(ARMS)[1:]:
        d = mloss[arm] - mloss['production']
        out['matches'][arm]['delta'] = {'mean': float(d.mean()), **ev.interval(d, mweeks)}
    base, after = float(losses['production'][tsel].mean()), float(losses[chosen][tsel].mean())
    out['summary'] = {
        'metric': 'mse', 'evaluation': 'backtest', 'unseen': 'partly',
        'label': f'Next-match adjusted provider rating, mean squared error, 2024-07 onwards, players under '
                 f'{FEW_MINUTES} window minutes ({int(tsel.sum()):,} rows): {chosen} (chosen on validation) against production',
        'n': int(tsel.sum()), 'baseline': base, 'after': after, 'delta': after - base,
        'interval': [float(x) for x in c['delta_primary']['ci95']], 'passes': passes}
    (ROOT / 'results.json').write_text(json.dumps(out, indent=2, allow_nan=False) + '\n')
    print(json.dumps(out['summary'], indent=1))


if __name__ == '__main__':
    main()
