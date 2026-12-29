"""Attacking, one trait at a time, for strikers, wide and attacking midfielders, and central midfielders.
See DESIGN.md.

    python experiments/attacking_traits/run.py dev    # settings and scores on development cut-offs only
    python experiments/attacking_traits/run.py        # the test: results.json

Reads the saved extracts of ../defending_traits (read-only production)."""
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
import hashlib
import importlib.util
import json
import sys

import numpy as np

ROOT = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('defending_traits', ROOT.parent / 'defending_traits/run.py')
dt = importlib.util.module_from_spec(spec); spec.loader.exec_module(dt)

GROUP = {'ST': 'ST', 'W': 'W', 'AM': 'W', 'CM': 'CM'}
GROUPS = ('ST', 'W', 'CM')
# counted traits: (count, what gives him the chance: his own side's share of the ball, sign)
COUNTS = {'shooting': ('shots_on', 'ball', 1), 'creating': ('key_passes', 'ball', 1), 'dribbling': ('dribbles_won', 'ball', 1),
          'wins_fouls': ('fouls_drawn', 'ball', 1), 'works_back': ('back', 'ball', 1)}
SHARES = {'finishing': ('goals', 'shots_on'), 'beats_man': ('dribbles_won', 'dribbles'), 'keeps_ball': ('passes_accurate', 'passes'),
          'strength': ('str_won', 'str_n')}
NAMES = list(COUNTS) + list(SHARES)
FIELDS = ['minutes', 'shots_on', 'key_passes', 'dribbles_won', 'fouls_drawn', 'back', 'goals', 'dribbles', 'passes_accurate', 'passes', 'str_won', 'str_n']
AT = {k: i for i, k in enumerate(FIELDS)}
HALF_LIVES, PULLS = (10, 20, 40, 80), {'counts': (2, 5, 10, 20, 40), 'shares': (10, 40, 160, 640)}
dt.GROUP, dt.COUNTS, dt.FIELDS = GROUP, COUNTS, FIELDS       # its exposure measure reads these


def appearances(a, b):
    """dt.appearances' arrays with attacking counts and his own side's share of the ball."""
    fx = {f[0]: f for f in a['fixtures']}; when = {k: datetime.fromisoformat(f[1]) for k, f in fx.items()}
    drawn = {(f, p): n for f, p, n in b['fouls_drawn']}; ball = {(r[0], r[1]): r[2] for r in b['teams']}
    passes = defaultdict(float)
    for r in a['apps']:
        passes[(r[0], r[1])] += r[dt.S['passes']] or 0
    out = defaultdict(list)
    for r in sorted((r for r in a['apps'] if r[0] in fx), key=lambda r: when[r[0]]):
        f = fx[r[0]]; home = r[1] == f[4]; opp = f[5] if home else f[4]; g = lambda k: r[dt.S[k]] or 0
        share = ball.get((r[0], r[1])); mine, theirs = passes[(r[0], r[1])], passes[(r[0], opp)]
        if not share and mine and theirs:
            share = 100 * mine / (mine + theirs)
        d = drawn.get((r[0], r[2]), 0)
        won = max(g('duels_won') - g('tackles') - g('dribbles_won') - d, 0)
        lost = max(g('duels') - g('duels_won') - g('dribbled_past') - (g('dribbles') - g('dribbles_won')) - g('fouls_committed'), 0)
        own, other = (f[8], f[10]) if home else (f[10], f[8])
        out['fixture'].append(r[0]); out['player'].append(r[2]); out['team'].append(r[1]); out['league'].append(f[2]); out['when'].append(when[r[0]])
        out['role'].append(dt.role_group(r[6]) if r[6] else None); out['ball'].append(min(max((share or 50) / 50, .3), 1.7))
        out['gap'].append(((other or 900) - (own or 900)) / 100)
        out['stats'].append([r[3], g('shots_on'), g('key_passes'), g('dribbles_won'), d, g('tackles') + g('interceptions'), min(g('goals'), g('shots_on')),
                             max(g('dribbles'), g('dribbles_won')), min(g('passes_accurate'), g('passes')), g('passes'), won, won + lost])
    for k in ('ball', 'gap', 'stats'):
        out[k] = np.array(out[k], float)
    return dict(out)


def rows_at(ap, index, cut):
    """Everyone in these positions with 900+ minutes in his last 20 and in his next 20 league games."""
    out = []
    for p, ix in index.items():
        d = [ap['when'][i] for i in ix]; i = dt.bisect_left(d, cut)
        last = ix[max(i - 20, dt.bisect_left(d, cut - timedelta(days=540))):i]; nxt = ix[i:min(i + 20, dt.bisect_left(d, cut + timedelta(days=365)))]
        if not last or not nxt or ap['stats'][last, 0].sum() < 900 or ap['stats'][nxt, 0].sum() < 900:
            continue
        mins, club = defaultdict(float), defaultdict(float)
        for j in last:
            mins[GROUP.get(ap['role'][j], 'other')] += ap['stats'][j, 0]
        for j in nxt:
            club[ap['team'][j]] += ap['stats'][j, 0]
        g = max(mins, key=mins.get)
        if g != 'other':
            far = ix[max(i - dt.MEMORY, dt.bisect_left(d, cut - timedelta(days=dt.MEMORY_DAYS))):i]
            out.append({'player': p, 'group': g, 'league': ap['league'][last[-1]], 'next_league': ap['league'][nxt[len(nxt) // 2]],
                        'moved': max(club, key=club.get) != ap['team'][last[-1]], 'far': np.array(far), 'last': np.array(last), 'next': np.array(nxt)})
    return out


def pair(ap, idx, name, powers, half=None):
    w = np.ones(len(idx)) if half is None else .5 ** (np.arange(len(idx))[::-1] / half); s = ap['stats']
    if name in COUNTS:
        return w @ s[idx, AT[COUNTS[name][0]]], w @ dt.exposure(ap, idx, name, powers)
    return w @ s[idx, AT[SHARES[name][0]]], w @ s[idx, AT[SHARES[name][1]]]


def sums(ap, rows, name, powers, half):
    """(before, after, production's: last 20 without fading; a count's per 90, nothing allowed for)."""
    a = np.array([pair(ap, r['far'], name, powers, half) for r in rows]); b = np.array([pair(ap, r['next'], name, powers) for r in rows])
    s = ap['stats']
    q = np.array([(s[r['last'], AT[COUNTS[name][0]]].sum(), s[r['last'], 0].sum() / 90) if name in COUNTS else pair(ap, r['last'], name, powers) for r in rows])
    return a, b, q


def pulled(a, rows, pull):
    g = np.array([r['group'] for r in rows]); v = np.zeros(len(rows))
    for k in GROUPS:
        m = g == k; v[m] = (a[m, 0] + pull * a[m, 0].sum() / a[m, 1].sum()) / (a[m, 1] + pull)
    return v


def figures(rows, a, b, pull):
    return dt.centred(pulled(a, rows, pull), rows, 'league'), dt.centred(pulled(b, rows, 1), rows, 'next_league')


def repeat(tables, got, pull, keep):
    """Mean rank correlation of before with after over the cut-offs, interval from resampling players."""
    v = []
    for t, (a, b, _) in zip(tables, got):
        x, y = figures(t, a, b, pull); m = np.array([keep(r) for r in t]); v.append((x[m], y[m], np.array([r['player'] for r in t])[m]))
    ids = np.unique(np.concatenate([q[2] for q in v])); at = [np.searchsorted(ids, q[2]) for q in v]; rng, d = np.random.default_rng(dt.SEED), []
    for _ in range(500):
        n = np.bincount(rng.integers(0, len(ids), len(ids)), minlength=len(ids))
        d.append(np.mean([dt.rho(q[0][j], q[1][j]) for q, i in zip(v, at) for j in [np.repeat(np.arange(len(i)), n[i])]]))
    return {'n': int(sum(len(q[0]) for q in v)), 'repeat': float(np.mean([dt.rho(q[0], q[1]) for q in v])), 'ci95': np.quantile(d, [.025, .975]).tolist()}


def against_production(ap, tables, got, name, pull):
    """Predicting what he does in his next 20 games (Poisson for counts, binomial for shares): deviance a
    player, ours less production's. Both know his minutes, or how often he then tries."""
    d, base, who = [], [], []
    for t, (a, b, q) in zip(tables, got):
        y, n = b[:, 0], b[:, 1]; g = np.array([r['group'] for r in t]); ours, theirs = pulled(a, t, pull), pulled(q, t, 10 if name in COUNTS else 40)
        if name in COUNTS:
            mins = np.array([ap['stats'][r['next'], 0].sum() / 90 for r in t]); p1, p2 = ours * n, theirs * mins
        else:
            p1, p2 = ours * n, theirs * n
        for k in GROUPS:                                                          # the season's level is neither's job
            m = g == k; p1[m] *= y[m].sum() / p1[m].sum(); p2[m] *= y[m].sum() / p2[m].sum()
        def dev(p):
            e = 1e-9
            if name in COUNTS:
                return 2 * (y * np.log(np.maximum(y, e) / p) - y + p)
            p = np.minimum(p, n * (1 - 1e-6) + e)
            return 2 * (y * np.log(np.maximum(y, e) / np.maximum(p, e)) + (n - y) * np.log(np.maximum(n - y, e) / np.maximum(n - p, e)))
        d.append(dev(p1) - dev(p2)); base.append(dev(p2)); who.append(np.array([r['player'] for r in t]))
    return np.concatenate(d), np.concatenate(base), np.concatenate(who)


def main():
    a, b, sha = dt.load(); ap = appearances(a, b); index = defaultdict(list)
    for i, p in enumerate(ap['player']):
        index[p].append(i)
    powers = dt.exposure_powers(ap); print('powers (own ball, club gap):', {k: [round(x, 2) for x in v] for k, v in powers.items()}, flush=True)
    dev = [rows_at(ap, index, c) for c in dt.DEV]; only_dev = sys.argv[1:] == ['dev']
    tables = dev if only_dev else [rows_at(ap, index, c) for c in dt.TEST]
    out, rel = {}, []
    for name in NAMES:
        best = max(((np.mean([dt.rho(*figures(t, x[0], x[1], k)) for t, x in zip(dev, got)]), h, k)
                    for h in HALF_LIVES for got in [[sums(ap, t, name, powers, h) for t in dev]] for k in PULLS['counts' if name in COUNTS else 'shares']), key=lambda z: z[0])
        _, h, k = best; got = [sums(ap, t, name, powers, h) for t in tables]
        vs = against_production(ap, tables, got, name, k); s = dt.summed(*vs); rel.append(vs[0] / vs[1].mean())
        o = out[name] = {'development_repeat': float(best[0]), 'half_life': h, 'pull': k, 'same_club': repeat(tables, got, k, lambda r: not r['moved']),
                         'moved': repeat(tables, got, k, lambda r: r['moved']), 'against_production': s,
                         'positions_moved': {g: repeat(tables, got, k, lambda r: r['moved'] and r['group'] == g)['repeat'] for g in GROUPS}}
        o['passes'] = bool(o['moved']['repeat'] >= dt.MIN_REPEAT and o['moved']['ci95'][0] > dt.MIN_LOW and s['ci95'][1] < 0)
        print(f"{name:11} half {h} pull {k}  same {o['same_club']['repeat']:.2f}  moved {o['moved']['repeat']:.2f} [{o['moved']['ci95'][0]:.2f}, {o['moved']['ci95'][1]:.2f}] "
              f"n={o['moved']['n']} {({g: round(v, 2) for g, v in o['positions_moved'].items()})}  v production {s['relative']:+.1%} [{s['ci95'][0]:+.2f}, {s['ci95'][1]:+.2f}]  {o['passes']}", flush=True)
    if only_dev:
        return
    c = dt.summed(np.mean(rel, 0), np.ones(len(rel[0])), vs[2]); passed = [n for n in NAMES if out[n]['passes']]
    res = {'generated_at': datetime.now(timezone.utc).isoformat(), 'code_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(), 'input_sha256': sha,
           'exposure_powers': powers, 'traits': out, 'passed': passed,
           'summary': {'metric': 'other', 'evaluation': 'backtest', 'unseen': 'partly',
                       'label': f"Nine attacking traits over a player's next 20 league games, deviance as a share of production's, averaged over the nine, "
                                f"four cut-offs from 2024-07 ({c['n']:,} player rows): the new figures against production's",
                       'n': c['n'], 'baseline': 1.0, 'after': 1.0 + c['delta'], 'delta': c['delta'], 'interval': c['ci95'], 'passes': bool(c['ci95'][1] < 0)}}
    (ROOT / 'results.json').write_text(json.dumps(res, indent=1, allow_nan=False) + '\n'); print('passed:', passed); print(json.dumps(res['summary']))


if __name__ == '__main__':
    main()
