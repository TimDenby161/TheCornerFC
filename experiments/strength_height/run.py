"""Does a defender's height make his strength figure better? See DESIGN.md.

    python experiments/strength_height/run.py dev    # settings and scores on development cut-offs
    python experiments/strength_height/run.py        # the test: results.json

Reads the saved extracts of ../defending_traits and ../defending_score/open_data/players.json."""
from datetime import datetime, timedelta, timezone
from collections import defaultdict
from pathlib import Path
import hashlib
import importlib.util
import json
import sys

import numpy as np

ROOT = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('defending_traits', ROOT.parent / 'defending_traits/run.py')
dt = importlib.util.module_from_spec(spec); spec.loader.exec_module(dt)
OPEN = ROOT.parent / 'defending_score/open_data/players.json'
WON, N = dt.FIELDS.index('str_won'), dt.FIELDS.index('str_n')
HALF, FEW = 80, 60                       # the trait's half-life (MC-0125); "few" = under this many contested duels
PULLS = (5, 10, 20, 40, 80, 160)


def table(ap, index, cuts, height):
    """One row a defender a cut-off: 200+ minutes before it, 900+ in his next 20 league games."""
    out = []
    for cut in cuts:
        for p, ix in index.items():
            d = [ap['when'][i] for i in ix]; i = dt.bisect_left(d, cut)
            far = ix[max(i - 100, dt.bisect_left(d, cut - timedelta(days=dt.MEMORY_DAYS))):i]
            nxt = ix[i:min(i + 20, dt.bisect_left(d, cut + timedelta(days=365)))]
            if not far or not nxt or p not in height or ap['stats'][far, 0].sum() < 200 or ap['stats'][nxt, 0].sum() < 900:
                continue
            mins = defaultdict(float)
            for j in far[-20:]:
                mins[dt.GROUP.get(ap['role'][j], 'other')] += ap['stats'][j, 0]
            g = max(mins, key=mins.get)
            if g == 'other':
                continue
            w = .5 ** (np.arange(len(far))[::-1] / HALF); s = ap['stats']
            out.append((p, g == 'FB', height[p], w @ s[far, WON], w @ s[far, N], s[far, N].sum(), s[nxt, WON].sum(), s[nxt, N].sum()))
    return np.array(out, float)


def fit(t, use_height):
    """What to pull a player towards: his position's average, or the average for his position and height."""
    x = np.column_stack([np.ones(len(t)), t[:, 1]] + ([(t[:, 2] - 185) / 10, t[:, 1] * (t[:, 2] - 185) / 10] if use_height else []))
    w = np.sqrt(t[:, 4])
    return np.linalg.lstsq(x * w[:, None], t[:, 3] / np.maximum(t[:, 4], 1e-9) * w, rcond=None)[0]


def predict(t, coef, pull):
    x = np.column_stack([np.ones(len(t)), t[:, 1], (t[:, 2] - 185) / 10, t[:, 1] * (t[:, 2] - 185) / 10])[:, :len(coef)]
    return (t[:, 3] + pull * (x @ coef)) / (t[:, 4] + pull)


def loss(t, p):
    """Binomial deviance per player over the duels he then contested."""
    y, n = t[:, 6], t[:, 7]; q = np.clip(y / np.maximum(n, 1), 1e-9, 1 - 1e-9); p = np.clip(p, 1e-6, 1 - 1e-6)
    return 2 * (y * np.log(q / p) + (n - y) * np.log((1 - q) / (1 - p)))


def compare(t, a, b):
    d, base = loss(t, b) - loss(t, a), loss(t, a)
    ids, at = np.unique(t[:, 0], return_inverse=True); s, n = np.bincount(at, d), np.bincount(at); rng = np.random.default_rng(dt.SEED)
    draws = [(lambda c: s[c].sum() / n[c].sum())(rng.integers(0, len(ids), len(ids))) for _ in range(dt.DRAWS)]
    return {'n': len(t), 'baseline': float(base.mean()), 'after': float(base.mean() + d.mean()), 'delta': float(d.mean()),
            'relative': float(d.mean() / base.mean()), 'ci95': np.quantile(draws, [.025, .975]).tolist()}


def main():
    a, b, sha = dt.load(); ap, *_ = dt.appearances(a, b)
    index = defaultdict(list)
    for i, p in enumerate(ap['player']):
        index[p].append(i)
    raw = OPEN.read_bytes(); height = {int(k): v for k, v in json.loads(raw)['height_cm'].items()}
    dev = table(ap, index, dt.DEV, height)
    arms = {}
    for name, tall in (('without', False), ('with', True)):
        coef = fit(dev, tall); arms[name] = (coef, min(PULLS, key=lambda k: loss(dev, predict(dev, coef, k)).mean()))
    print({k: (v[0].round(3).tolist(), v[1]) for k, v in arms.items()})
    only_dev = sys.argv[1:] == ['dev']; t = dev if only_dev else table(ap, index, dt.TEST, height)
    p, q = predict(t, *arms['without']), predict(t, *arms['with'])
    parts = {'all': np.ones(len(t), bool), 'centre_backs': t[:, 1] == 0, 'full_backs': t[:, 1] == 1,
             'few_duels': t[:, 5] < FEW, 'many_duels': t[:, 5] >= FEW}
    out = {k: compare(t[m], p[m], q[m]) for k, m in parts.items() if m.sum() > 50}
    for k, v in out.items():
        print(f"{k:13} n={v['n']} {v['baseline']:.2f} -> {v['after']:.2f} ({v['relative']:+.1%}) [{v['ci95'][0]:+.3f}, {v['ci95'][1]:+.3f}]")
    if only_dev:
        return
    s = out['all']
    res = {'generated_at': datetime.now(timezone.utc).isoformat(), 'code_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
           'input_sha256': hashlib.sha256(sha.encode() + raw).hexdigest(), 'arms': {k: {'coef': v[0].tolist(), 'pull': v[1]} for k, v in arms.items()},
           'parts': out, 'summary': {'metric': 'other', 'evaluation': 'backtest', 'unseen': 'partly',
                                     'label': "Physical duels a defender wins over his next 20 league games, binomial deviance per player, four "
                                              f"cut-offs from 2024-07 ({s['n']:,} rows): strength with his height against without",
                                     'n': s['n'], 'baseline': s['baseline'], 'after': s['after'], 'delta': s['delta'], 'interval': s['ci95'],
                                     'passes': bool(s['ci95'][1] < 0 and s['relative'] <= -.02)}}
    (ROOT / 'results.json').write_text(json.dumps(res, indent=1, allow_nan=False) + '\n')


if __name__ == '__main__':
    main()
