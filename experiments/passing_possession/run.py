"""Passes adjusted for possession: production against a half and a full adjustment. See DESIGN.md.
Written before any result was read; never edited after. Reads ../club_level_speed/inputs.json.gz
(the read-only extract)."""
from collections import defaultdict
from datetime import datetime, timezone
from multiprocessing import get_context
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
GROUPS = ('CB', 'FB', 'WB', 'DM', 'CM')
ARMS = {'production': 0., 'passing_half': .5, 'passing_full': 1.}
NST = len(pr.STATS) - 3                          # stats in an appearance row
AT = {k: 11 + i for i, k in enumerate(pr.STATS[3:])}
PASSES = ('passes', 'passes_accurate')
BANDS = ((0, 900), (900, 1000), (1000, 1050), (1050, 9999))


def scaled_passes(rows, power):
    """Rows with passes x (0.5 / own share of the match's passes, clamped) ^ power."""
    if not power:
        return rows
    total = defaultdict(float)
    for r in rows:
        total[(r[0], r[1])] += r[AT['passes']] or 0
    sides = defaultdict(list)
    for (fid, team), n in total.items():
        sides[fid].append((team, n))
    lo, hi = pr.POSSESSION_CLAMP
    out = []
    for r in rows:
        s = sides[r[0]]
        own = next((n for t, n in s if t == r[1]), 0)
        opp = next((n for t, n in s if t != r[1]), 0)
        if len(s) == 2 and own > 0 and opp > 0:
            f = min(max(.5 * (own + opp) / own, lo), hi) ** power
            r = list(r)
            for k in PASSES:
                if r[AT[k]] is not None:
                    r[AT[k]] *= f
        out.append(tuple(r))
    return out


def row_xg(stats):
    return (stats[NST] or 0.) if len(stats) > NST else pr.GOALS_PER_SHOT_ON * (stats[pr.STATS.index('shots_on') - 3] or 0)


def replay_arm(arm):
    """One arm's replay, in its own process: only what the scoring needs comes back."""
    data = json.loads(gzip.decompress(INPUTS.read_bytes()))
    fx = {f[0]: f for f in data['fixtures']}
    rows = [tuple(a[:8]) + (fx[a[0]][3], fx[a[0]][2], 'FT') + tuple(a[8:])
            + (fx[a[0]][12] if a[1] == fx[a[0]][4] else fx[a[0]][13],) for a in data['apps']]
    assert all(len(r) == 11 + NST + 1 for r in rows[:1000])
    # possession is measured on the raw passes, as production does, so passes are scaled last
    rows = pr.player_xg(scaled_passes(pr.possession_adjusted(rows), ARMS[arm]))
    data['apps'] = [list(r[:8]) + list(r[11:-1]) for r in rows]      # stats, then his xG
    pr._row_xg = row_xg
    candidates, matches, _, _ = pcs.replay(data)
    keep = [r for r in candidates if r['performance'] is not None]
    leagues = sorted({r['league'] for r in keep if r['date'] < VAL_START})
    out = {'ability': np.array([r['values'][0] for r in keep]),
           'key': hashlib.sha256(json.dumps([(r['player'], r['team'], r['date']) for r in keep]).encode()).hexdigest(),
           'position': np.array([r['position'] for r in keep]),
           'match_key': [m['fixture'] for m in matches],
           'diff': [float(np.mean([v[2][0] for v in m['home']]) - np.mean([v[2][0] for v in m['away']])) for m in matches]}
    if arm == 'production':
        out.update(controls=ev.features(keep, leagues), y=np.array([r['performance'] for r in keep]),
                   date=np.array([r['date'] for r in keep]), club=np.array([r['club'] for r in keep]),
                   week=np.array([ev.week(r['date']) for r in keep]),
                   matches=[{'y': m['y'], 'date': m['date'], 'week': m['week']} for m in matches])
    return out


def compare(losses, weeks, m, arm):
    d = (losses[arm] - losses['production'])[m]
    return {'n': int(m.sum()), 'mean': float(d.mean()), 'relative': float(d.mean() / losses['production'][m].mean()),
            **ev.interval(d, weeks[m])}


def main():
    encoded = gzip.decompress(INPUTS.read_bytes())
    data = json.loads(encoded)
    meta = {'environment': data.get('environment'), 'data_extracted_at': data['extracted_at']}
    del data
    with get_context('spawn').Pool(2, maxtasksperchild=1) as pool:   # two at a time: more swaps on an 8 GB Mac
        got = dict(zip(ARMS, pool.map(replay_arm, ARMS, chunksize=1)))
    p = got['production']
    for arm in ARMS:
        assert got[arm]['key'] == p['key'] and (got[arm]['position'] == p['position']).all(), 'arms must score the same rows'
        assert got[arm]['match_key'] == p['match_key'], 'arms must score the same matches'
    train, val, test = p['date'] < VAL_START, (p['date'] >= VAL_START) & (p['date'] < TEST_START), p['date'] >= TEST_START
    pos, y = p['position'], p['y']
    sel = np.isin(pos, GROUPS)
    weeks, tsel, tpos, tclub = p['week'][test], sel[test], pos[test], p['club'][test]
    out = {'generated_at': datetime.now(timezone.utc).isoformat(), **meta,
           'input_sha256': hashlib.sha256(encoded).hexdigest(),
           'code_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
           'replay_code_sha256': pcs.CODE_SHA256,
           'model_source_sha256': hashlib.sha256((REPO / 'thecornerfc/models/player_ratings.py').read_bytes()).hexdigest(),
           'arms': ARMS, 'n': {'train': int(train.sum()), 'validation': int(val.sum()), 'test': int(test.sum()),
                               'test_primary': int(tsel.sum())}, 'players': {}}
    losses, scores = {}, {}
    for arm in ARMS:
        scores[arm], losses[arm] = ev.fit(np.column_stack((p['controls'], got[arm]['ability'])), y, train, val, test, sel)
        out['players'][arm] = {'validation_mse_primary': scores[arm], 'test_mse_primary': float(losses[arm][tsel].mean()),
                               'test_mse_all': float(losses[arm].mean())}
    new = list(ARMS)[1:]
    for arm in new:
        o = out['players'][arm]
        o['delta_primary'] = compare(losses, weeks, tsel, arm)
        o['delta_all'] = compare(losses, weeks, np.ones(len(weeks), dtype=bool), arm)
        for g in sorted(set(tpos)):
            o['delta_' + g] = compare(losses, weeks, tpos == g, arm)
        moved = got[arm]['ability'][test] - p['ability'][test]
        o['ability_shift_by_club_level'] = {
            f'{lo}-{hi}': {g: float(moved[m].mean()) for g in GROUPS
                           if (m := (tpos == g) & (tclub >= lo) & (tclub < hi)).any()} for lo, hi in BANDS}
    chosen = min(new, key=lambda a: scores[a])
    o = out['players'][chosen]
    c = o['delta_primary']
    passes = bool(c['relative'] <= -MIN_GAIN and c['ci95'][1] < 0 and o['delta_all']['mean'] <= 0)
    out['small_but_real'] = bool(not passes and c['ci95'][1] < 0 and o['delta_all']['mean'] <= 0
                                 and all(o['delta_' + g]['ci95'][0] <= 0 for g in GROUPS))
    md = np.array([m['date'] for m in p['matches']])
    a, b, t = md < VAL_START, (md >= VAL_START) & (md < TEST_START), md >= TEST_START
    ml = {arm: ev.match_loss(p['matches'], got[arm]['diff'], a, b, t) for arm in ARMS}
    wk = np.array([m['week'] for m in p['matches']])[t]
    out['matches'] = {'test_n': int(t.sum()), **{arm: {'log_loss': float(ml[arm].mean())} for arm in ARMS}}
    for arm in new:
        d = ml[arm] - ml['production']
        out['matches'][arm]['delta'] = {'mean': float(d.mean()), **ev.interval(d, wk)}
    base, after = float(losses['production'][tsel].mean()), float(losses[chosen][tsel].mean())
    out['summary'] = {
        'metric': 'mse', 'evaluation': 'backtest', 'unseen': 'partly',
        'label': f'Next-match adjusted provider rating, mean squared error, 2024-07 onwards, defenders and central '
                 f'midfielders ({int(tsel.sum()):,} rows): {chosen} (chosen on validation) against production',
        'n': int(tsel.sum()), 'baseline': base, 'after': after, 'delta': after - base,
        'interval': [float(x) for x in c['ci95']], 'passes': passes}
    (ROOT / 'results.json').write_text(json.dumps(out, indent=2, allow_nan=False) + '\n')
    print(json.dumps(out['summary'], indent=1))


if __name__ == '__main__':
    main()
