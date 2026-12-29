"""Seeing a breakout early, in Ability itself. See DESIGN.md. Written before any result was read.

    python experiments/early_breakouts/run.py              # results.json, about a minute
    python experiments/early_breakouts/run.py now 161803   # one player's figures this season, printed only"""
from datetime import datetime, timezone
from multiprocessing import get_context
from pathlib import Path
import hashlib
import importlib.util
import json
import sys

import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import LogisticRegression, Ridge

ROOT = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('rising', ROOT.parent / 'rising_players/run.py')
rp = importlib.util.module_from_spec(spec); spec.loader.exec_module(rp)
bo, pr = rp.bo, rp.pr
bo.MIN_NOW = 270
months = lambda y, m, n: [bo.day(y + (m - 1 + i) // 12, (m - 1 + i) % 12 + 1) for i in range(n)]
DEV, TEST = months(2022, 9, 11)[::2], months(2024, 8, 18)[::2]       # every other month
SIMPLE = 9
KEYS = ('player', 'age', 'minutes', 'ability', 'before', 'gap', 'target')
W = None


def table(cut, future=True):
    """At one date: each player's KEYS and his features (the first SIMPLE are the simple arm's)."""
    meta, x = [], []
    for r in W.at(cut, future):
        last = bo.blank()
        for a in [a for a in W.by[r['player']] if W.when[a[0]] < cut][-8:]:
            bo.add(last, a, W.level)
        e = W.evidence(last); lately = np.clip(e[0] - r['evidence'], -20, 20) / 10 if e else 0.
        g, y = r['gap'] / 10, max(22 - r['age'], 0) / 3; up = float(r['last_club'] is not None and r['club'] >= r['last_club'] + 40)
        s = [max(g, 0), min(g, 0), max(g, 0) * y, max(g, 0) * up, y, up, lately, (r['age'] - 25) / 5, max(r['age'] - 29, 0) / 5]
        m, n = pr.metrics(r['entry']['sums']), W.all_norms[r['group']]; sums = r['entry']['sums']; apps = sum(a[8] == r['season'] for a in W.by[r['player']] if W.when[a[0]] < cut)
        z = [float(np.clip((m[k] - n[k][0]) / n[k][1], -4, 4)) if m[k] is not None else 0. for k in rp.STATS]
        x.append(s + z + [sums.get('starts', 0) / max(apps, 1), np.log(r['minutes'] / 900), np.log1p(r['past_minutes'] / 900), (r['club'] - 900) / 100, (r['ability'] - 70) / 10]
                 + [float(r['group'] == q) for q in pr.OUTFIELD_GROUPS])
        meta.append([np.nan if r.get(k) is None else float(r[k]) for k in KEYS])
    return np.array(meta), np.array(x, float)


def gather(cuts):
    with get_context('fork').Pool(3) as pool:
        got = pool.map(table, cuts, chunksize=1)
    at = np.concatenate([np.full(len(m), i) for i, (m, _) in enumerate(got)])
    return dict(zip(KEYS, np.concatenate([m for m, _ in got]).T)), np.concatenate([x for _, x in got]), at


def less_average(v, at):
    return v - (np.bincount(at, v) / np.bincount(at))[at]


def fit(arm, x, y):
    if arm == 'trees':
        m = HistGradientBoostingRegressor(max_depth=3, learning_rate=.05, max_iter=120, min_samples_leaf=150, l2_regularization=20, random_state=bo.SEED).fit(x, y)
        return m.predict
    k = SIMPLE if arm == 'simple' else x.shape[1]
    m = Ridge(alpha=50.).fit(x[:, :k], y)
    return lambda q: m.predict(q[:, :k])


def compare(old, new, who, keep, weight=None):
    """Mean difference in squared error with its interval; negative is better."""
    old, new, who = old[keep], new[keep], who[keep]; w = np.ones(len(old)) if weight is None else weight[keep]
    ids, i = np.unique(who, return_inverse=True); a, b, n = (np.bincount(i, v) for v in (w * old, w * new, w)); rng = np.random.default_rng(bo.SEED); d = []
    for _ in range(bo.DRAWS):
        j = rng.integers(0, len(ids), len(ids)); d.append((b[j].sum() - a[j].sum()) / n[j].sum())
    base, after = a.sum() / n.sum(), b.sum() / n.sum()
    return {'n': len(old), 'players': len(ids), 'baseline': float(base), 'after': float(after), 'delta': float(after - base), 'relative': float(after / base - 1), 'ci95': np.quantile(d, [.025, .975]).tolist()}


def main():
    global W
    W = rp.with_norms(bo.World()); d, x, at = gather(DEV); ok = ~np.isnan(d['target'])
    gap = lambda q, k, i: less_average(q['target'][k] - q['ability'][k], i)
    y, xx, i = gap(d, ok, at[ok]), x[ok], at[ok]; block = i // 2; dev = {'production': float(np.mean(y ** 2))}
    for arm in ('simple', 'full', 'trees'):
        p = np.zeros(len(y))
        for b in np.unique(block):
            p[block == b] = fit(arm, xx[block != b], y[block != b])(xx[block == b])
        dev[arm] = float(np.mean((y - less_average(p, i)) ** 2))
    best = min(('simple', 'full', 'trees'), key=dev.get); best = 'simple' if dev['simple'] <= dev[best] * 1.002 else best; f = fit(best, xx, y)
    if sys.argv[1:2] == ['now']:
        end = datetime.fromisoformat(W.data['extracted_at'])
        for cut in [c for c in months(2026, 9, 4)] + [end]:
            m, q = table(cut, False); q0 = f(q); v = dict(zip(KEYS, m.T)); adj = v['ability'] + q0 - q0.mean()
            for k in np.where(v['player'] == int(sys.argv[2]))[0]:
                print(cut.date(), best, 'minutes', int(v['minutes'][k]), 'past', round(v['before'][k], 1), 'ability', round(v['ability'][k], 1), 'adjusted', round(adj[k], 1),
                      'place', int((v['ability'] > v['ability'][k]).sum() + 1), '->', int((adj > adj[k]).sum() + 1), 'above his past, place', int((adj - v['before'] > adj[k] - v['before'][k]).sum() + 1), 'of', len(adj))
        return
    t, tx, tat = gather(TEST); stay = LogisticRegression(C=.1, max_iter=3000).fit(x, ok); k = ~np.isnan(t['target']); weight = np.clip(1 / stay.predict_proba(tx[k])[:, 1], 1, 5)
    ti = tat[k]; ty = gap(t, k, ti); tp = less_average(f(tx[k]), ti); old, new = ty ** 2, (ty - tp) ** 2; who, age, g = t['player'][k], t['age'][k], t['gap'][k]; every = np.ones(len(ty), bool)
    looks = {'all': every, 'breakouts': g >= bo.BREAKOUT, 'not breakouts': g < bo.BREAKOUT, 'under 900 minutes': t['minutes'][k] < 900, 'breakouts under 900 minutes': (g >= bo.BREAKOUT) & (t['minutes'][k] < 900),
             '21 or under': age < 22, '22 to 25': (age >= 22) & (age < 26), '26 or over': age >= 26}
    out = {n: compare(old, new, who, v) for n, v in looks.items()}; out['all, weighted for staying'] = compare(old, new, who, every, weight)
    rise = t['target'] >= t['before'] + 10; adj = t['ability'] + f(tx); early = t['minutes'] < 900; finds = {'production': 0, 'new': 0, 'at_random': 0.}
    for c in range(len(TEST)):
        q = np.where((tat == c) & early)[0]
        if len(q) < 200:
            continue
        for name, v in (('production', t['ability']), ('new', adj)):
            finds[name] += int(rise[q[np.argsort(-(v[q] - t['before'][q]))[:50]]].sum())
        finds['at_random'] += 50 * float(rise[q].mean()); finds['picks'] = finds.get('picks', 0) + 50
    a, b, s = out['all'], out['breakouts'], out['all, weighted for staying']
    res = {'generated_at': datetime.now(timezone.utc).isoformat(), 'code_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(), 'input_sha256': W.sha,
           'breakouts_code_sha256': hashlib.sha256(Path(bo.__file__).read_bytes()).hexdigest(), 'development_mse': dev, 'development_rows': int(ok.sum()), 'chosen': best,
           'test': out, 'early_finds': finds,
           'summary': {'metric': 'mse', 'evaluation': 'backtest', 'unseen': 'partly', 'label': f'Outfield players from 270 minutes into a season, 2024-08 to 2025-12: next 350 days\' rank evidence, squared error with each date\'s average out, Ability with the {best} early-form correction against Ability',
                       'n': a['n'], 'baseline': a['baseline'], 'after': a['after'], 'delta': a['after'] - a['baseline'], 'interval': a['ci95'],
                       'passes': bool(a['relative'] <= -.01 and a['ci95'][1] < 0 and b['ci95'][1] < 0 and s['ci95'][1] < 0)}}
    (ROOT / 'results.json').write_text(json.dumps(res, indent=1, allow_nan=False) + '\n'); print(json.dumps(res, indent=1))


if __name__ == '__main__':
    main()
