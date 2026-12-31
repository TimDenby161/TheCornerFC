"""Penalties out of finishing: production against xg_fin without them. See DESIGN.md. Written
before any result was read. Reads ../club_level_speed/inputs.json.gz and .cache/experiments/penalties.json."""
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
CACHE = REPO / '.cache/experiments'
VAL_START, TEST_START = pcs.VAL_START, pcs.TEST_START
GROUPS = ('ST', 'W', 'AM')
PENALTY_XG = 0.79
RATING_SLACK = 0.001
NST = len(pr.STATS) - 3    # stat columns in an extract appearance row, from column 8
COL = {k: 8 + i for i, k in enumerate(pr.STATS[3:])}
NAMED = {1100: 'Haaland', 184: 'Kane', 278: 'Mbappe', 306: 'Salah', 386828: 'Lamine Yamal', 152982: 'Palmer'}
MODE = {'open_play': False}


def production_xg(data):
    """Production's own player_xg on replay-shaped rows."""
    fx = {f[0]: f for f in data['fixtures']}
    rows = []
    for a in data['apps']:
        f = fx[a[0]]
        rows.append(tuple(a[:8]) + (f[3], f[2], 'FT') + tuple(a[8:]) + (f[12] if a[1] == f[4] else f[13],))
    return [r[-2] for r in pr.player_xg(rows)]


def open_play(data, penalties):
    """Each appearance's (xG, goals, shots on target) with scored penalties out, and the constants."""
    fx = {f[0]: f for f in data['fixtures']}
    pens = [penalties.get(str(a[0]), {}).get(str(a[2]), 0) for a in data['apps']]
    goals = [max((a[COL['goals']] or 0) - p, 0) for a, p in zip(data['apps'], pens)]
    shots = [max((a[COL['shots_on']] or 0) - p, 0) for a, p in zip(data['apps'], pens)]
    side, side_pens = defaultdict(float), defaultdict(int)
    for a, n, p in zip(data['apps'], shots, pens):
        side[(a[0], a[1])] += n
        side_pens[(a[0], a[1])] += p

    def own_xg(a):
        f = fx[a[0]]
        x = f[13] if a[1] == f[4] else f[12]
        return None if x is None else max(x - PENALTY_XG * side_pens[(a[0], a[1])], 0.)

    def share(a, n):
        t = side[(a[0], a[1])]
        return own_xg(a) * n / t if t > 0 else 0.

    train = [(a, n, g) for a, n, g in zip(data['apps'], shots, goals) if fx[a[0]][1][:10] < VAL_START]
    with_xg = [(a, n, g) for a, n, g in train if own_xg(a) is not None]
    c = sum(g for *_, g in with_xg) / sum(share(a, n) for a, n, _ in with_xg)
    R = sum(g for *_, g in train) / sum(n for _, n, _ in train)
    xs = [c * share(a, n) if own_xg(a) is not None else R * n for a, n in zip(data['apps'], shots)]
    return list(zip(xs, goals, shots)), {'c': c, 'R': R, 'penalties': int(sum(pens)), 'appearances': len(pens)}


_row_xg, _row_stats, _add_season, _metrics = pr._row_xg, pr._row_stats, pr._add_season, pr.metrics


def row_xg(stats):          # the arm's xG is the first column after the stats, then goals and shots on target
    return (stats[NST] or 0.) if len(stats) > NST + 2 else _row_xg(stats)


def row_stats(r):
    d = _row_stats(r)
    d['op_goals'], d['op_shots'] = r['stats'][NST + 1], r['stats'][NST + 2]
    return d


def add_season(entry, row, rating=None):
    _add_season(entry, row, rating)
    s = entry['sums']
    s['op_goals'] = s.get('op_goals', 0.) + row[12 + NST]
    s['op_shots'] = s.get('op_shots', 0.) + row[13 + NST]


def metrics(s):
    m = _metrics(s)
    if m is None or not MODE['open_play']:
        return m
    x, n = s.get('pxg', 0.), s.get('op_shots', 0.)
    m['xg_fin'] = (x + (s.get('op_goals', 0.) - x) * n / (n + pr.FINISHING_K)) * 90 / s['minutes']
    return m


def replay_arms(data, columns):
    """{arm: ability per row}, {arm: XI gap per match}, rows, matches, latest ability of a few. columns: {arm:
    [(xG, goals, shots on target)] or None for production}."""
    original = data['apps']
    xg = production_xg(data)
    ab, mdiff, named, rows, matches, keys, mkeys = {}, {}, {}, None, None, None, None
    pr._row_xg, pr._row_stats, pr._add_season, pr.metrics = row_xg, row_stats, add_season, metrics
    try:
        for arm, cols in columns.items():
            MODE['open_play'] = cols is not None
            data['apps'] = [list(a) + (list(cols[i]) if cols is not None else [xg[i], 0, 0]) for i, a in enumerate(original)]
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
            del candidates, match_rows, arm_rows
            gc.collect()
    finally:
        pr._row_xg, pr._row_stats, pr._add_season, pr.metrics = _row_xg, _row_stats, _add_season, _metrics
        MODE['open_play'] = False
        data['apps'] = original
    return ab, mdiff, rows, matches, named


def score(data, goals, ab, mdiff, rows, matches, new, base, test_from=TEST_START):
    """The registered comparison of two arms on matches from test_from."""
    fx = {f[0]: f[1][:10] for f in data['fixtures']}
    scored = {(a[2], a[1], fx[a[0]]): g for a, g in zip(data['apps'], goals)}
    y_goals = np.array([scored[(r['player'], r['team'], r['date'])] for r in rows], dtype=float)
    y_rating = np.array([r['performance'] for r in rows])
    dates = np.array([r['date'] for r in rows])
    train, val, test = dates < VAL_START, (dates >= VAL_START) & (dates < TEST_START), dates >= test_from
    sel = np.isin(np.array([r['position'] for r in rows]), GROUPS)
    controls = ev.features(rows, sorted({r['league'] for r in rows if r['date'] < VAL_START}))
    weeks = np.array([ev.week(d) for d in dates[test]])
    tsel = sel[test]
    loss = {(arm, k): ev.fit(np.column_stack((controls, ab[arm])), y, train, val, test, sel)[1]
            for arm in (new, base) for k, y in (('goals', y_goals), ('rating', y_rating))}
    d = (loss[new, 'goals'] - loss[base, 'goals'])[tsel]
    r = loss[new, 'rating'] - loss[base, 'rating']
    md = np.array([m['date'] for m in matches])
    masks = md < VAL_START, (md >= VAL_START) & (md < TEST_START), md >= test_from
    ml = {arm: ev.match_loss(matches, mdiff[arm], *masks) for arm in (new, base)}
    mdelta = ml[new] - ml[base]
    out = {'n': int(tsel.sum()), 'baseline': float(loss[base, 'goals'][tsel].mean()), 'after': float(loss[new, 'goals'][tsel].mean()),
           'delta': float(d.mean()), 'interval': ev.interval(d, weeks[tsel])['ci95'],
           'rating_relative_all': float(r.mean() / loss[base, 'rating'].mean()),
           'rating_relative_primary': float(r[tsel].mean() / loss[base, 'rating'][tsel].mean()),
           'matches': {'n': int(masks[2].sum()), 'baseline': float(ml[base].mean()), 'after': float(ml[new].mean()),
                       'delta': float(mdelta.mean()), 'interval': ev.interval(mdelta, [m['week'] for m, t in zip(matches, masks[2]) if t])['ci95']}}
    out['passes'] = bool(out['delta'] < 0 and out['interval'][1] < 0 and out['matches']['delta'] <= 0
                         and out['rating_relative_all'] <= RATING_SLACK)
    return out


def sha(*parts):
    return hashlib.sha256(b''.join(hashlib.sha256(p).digest() for p in parts)).hexdigest()


def write(root, file, raws, result, more, label):
    out = {'generated_at': datetime.now(timezone.utc).isoformat(), 'environment': 'production', 'input_sha256': sha(*raws),
           'code_sha256': hashlib.sha256(Path(file).read_bytes()).hexdigest(), 'replay_code_sha256': pcs.CODE_SHA256,
           'model_source_sha256': hashlib.sha256((REPO / 'thecornerfc/models/player_ratings.py').read_bytes()).hexdigest(),
           **more, 'comparison': result,
           'summary': {'metric': 'mse', 'evaluation': 'backtest', 'unseen': 'partly', 'label': label,
                       **{k: result[k] for k in ('n', 'baseline', 'after', 'delta', 'interval', 'passes')}}}
    (root / 'results.json').write_text(json.dumps(out, indent=2, allow_nan=False) + '\n')
    print(json.dumps(out['summary'], indent=1))


def main():
    raws = INPUTS.read_bytes(), (CACHE / 'penalties.json').read_bytes()
    data = json.loads(gzip.decompress(raws[0]))
    cols, consts = open_play(data, json.loads(raws[1]))
    ab, mdiff, rows, matches, named = replay_arms(data, {'production': None, 'no_penalties': cols})
    result = score(data, [g for _, g, _ in cols], ab, mdiff, rows, matches, 'no_penalties', 'production')
    write(ROOT, __file__, raws, result, {'constants': consts, 'named_latest_ability': named},
          f"Non-penalty goals in a player's next match, mean squared error, 2024-07 onwards, ST, W and AM rows ({result['n']:,}): "
          'finishing without penalties against production')


if __name__ == '__main__':
    main()
