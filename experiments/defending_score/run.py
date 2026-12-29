"""A defending score from single traits, weighted by what they are worth. See DESIGN.md.

    python experiments/defending_score/run.py dev    # the weights, and scores on development only
    python experiments/defending_score/run.py        # the test: results.json"""
from datetime import datetime, timedelta, timezone
from collections import defaultdict
from pathlib import Path
import hashlib
import importlib.util
import json
import sys

import numpy as np

ROOT = Path(__file__).resolve().parent


def module(name):
    spec = importlib.util.spec_from_file_location(name, ROOT.parent / name / 'run.py')
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    return m


dt, sh = module('defending_traits'), module('strength_height')
TRAITS = ['tackling', 'reading', 'blocking', 'not_beaten', 'clean', 'strength']
SPLIT, day = dt.FIT_TO, dt.day
DEV = [day(y, m) for y in (2021, 2022, 2023) for m in (1, 7)] + [day(2024, 1)]
TEST = [day(2024, 7), day(2025, 1), day(2025, 7), day(2026, 1), day(2026, 7)]
JUDGES = ('chances', 'moves', 'minutes')
# Production's defending for each position: the player's own counts in ball_winning, duels and solidity
# (SKILL_MIX x SKILLS; the team's xG against, a 15% share of solidity, is left out of both)
RIVAL = {g: {'tackles_int': m['ball_winning'] * .8781, 'blocks': m['ball_winning'] * .1219, 'duels': m['duels'], 'beaten': -m['solidity'] * .8497}
         for g, m in ((k, dt.pr.SKILL_MIX[k]) for k in ('CB', 'FB'))}


def snapshot(ap, index, duels, cut, traits, powers, arms, height):
    """Every defender seen lately, at one date: his traits (last 100 games) and production's figures
    (last 20), each in standard deviations against his position in his league."""
    rows = []
    for p, ix in index.items():
        d = [ap['when'][i] for i in ix]; i = dt.bisect_left(d, cut)
        far = ix[max(i - 100, dt.bisect_left(d, cut - timedelta(days=dt.MEMORY_DAYS))):i]
        if not far or ap['when'][far[-1]] < cut - timedelta(days=270) or ap['stats'][far, 0].sum() < 600:
            continue
        mins = defaultdict(float)
        for j in far[-20:]:
            mins[dt.GROUP.get(ap['role'][j], 'other')] += ap['stats'][j, 0]
        g = max(mins, key=mins.get)
        if g != 'other':
            rows.append({'player': p, 'group': g, 'league': ap['league'][far[-1]], 'far': np.array(far), 'last': np.array(far[-20:]), 'next': ix[i:]})
    grp = np.array([r['group'] for r in rows])

    def scaled(v):
        v = dt.centred(v, rows, 'league')
        for g in ('CB', 'FB'):
            v[grp == g] /= v[grp == g].std()
        return v
    x = np.zeros((len(rows), len(TRAITS)))
    for k, name in enumerate(TRAITS):
        t = traits[name]; a = np.array([dt.pair(ap, r['far'], name, powers, t['half_life']) for r in rows]); v = np.zeros(len(rows))
        if name == 'strength':
            coef, pull = arms
            info = np.array([(0, r['group'] == 'FB', height.get(r['player'], 185 if r['group'] == 'CB' else 179), *q) for r, q in zip(rows, a)], float)
            v = sh.predict(info, coef, pull)
        else:
            for g in ('CB', 'FB'):
                m = grp == g; mu = a[m, 0].sum() / a[m, 1].sum(); v[m] = (a[m, 0] + t['pull'] * mu) / (a[m, 1] + t['pull'])
            v = v * dt.COUNTS[name][2]
        x[:, k] = scaled(v)
    q = {n: np.array([dt.production_pair(ap, r['last'], n) for r in rows]) for n in ('tackling', 'reading', 'blocking', 'not_beaten')}
    per = {n: v[:, 0] / v[:, 1] for n, v in q.items()}
    won = np.array([duels[r['last']].sum(0) for r in rows])
    stats = {'tackles_int': per['tackling'] + per['reading'], 'blocks': per['blocking'], 'beaten': per['not_beaten'], 'duels': won[:, 1] / np.maximum(won[:, 0], 1)}
    stats = {k: scaled(v) for k, v in stats.items()}
    rival = scaled(np.array([sum(w * stats[k][i] for k, w in RIVAL[g].items()) for i, g in enumerate(grp)]))
    return rows, np.column_stack((x, rival))


def judge_rows(ap, fx, when, resid, index, duels, cuts, lo, hi, extra):
    """For each judge and position: (traits and rival, outcome with good = high, controls, club).
    Only outcomes from lo up to hi are used."""
    out = {(j, g): [] for j in JUDGES for g in ('CB', 'FB')}
    level = np.array([(fx[f][8] if t == fx[f][4] else fx[f][10]) or np.nan for f, t in zip(ap['fixture'], ap['team'])], float) / 100
    games = defaultdict(list)
    for f in fx.values():
        for t in (f[4], f[5]):
            games[t].append(when[f[0]])
    for t in games:
        games[t].sort()
    side = defaultdict(list)
    for n, cut in enumerate(cuts):
        end = min(cuts[n + 1] if n + 1 < len(cuts) else hi, hi)
        rows, x = snapshot(ap, index, duels, cut, *extra)
        for r, v in zip(rows, x):
            g, club, base = r['group'], ap['team'][r['far'][-1]], np.nanmean(np.r_[level[r['far'][-10:]], np.nan]) if not np.isnan(level[r['far'][-10:]]).all() else np.nan
            later = [j for j in r['next'] if lo <= ap['when'][j] < hi]
            for j in later:                                                        # judge 1: chances his side gives up
                if ap['when'][j] >= end:
                    break
                if ap['stats'][j, 0] >= 45 and dt.GROUP.get(ap['role'][j]) == g:
                    side[(g, ap['fixture'][j], ap['team'][j])].append(v)
            if np.isnan(base):
                continue
            new = [j for j in later if cut + timedelta(days=180) <= ap['when'][j] < cut + timedelta(days=400)][:15]
            if new and ap['team'][new[0]] != club and not np.isnan(level[new]).all():       # judge 2: the club that takes him next
                out[('moves', g)].append((v, np.nanmean(level[new]), (base,), club))
            if cut.month == 7:                                                     # judge 3: how much his coach plays him next
                w = games[club]; a, b, c = (dt.bisect_left(w, q) for q in (cut - timedelta(days=330), cut, min(cut + timedelta(days=200), hi)))
                nxt = [j for j in later if ap['when'][j] < cut + timedelta(days=200)]
                if b - a >= 20 and c - b >= 10 and nxt and ap['team'][nxt[0]] == club:
                    pre = sum(ap['stats'][j, 0] for j in r['far'] if ap['team'][j] == club and ap['when'][j] >= cut - timedelta(days=330)) / 90 / (b - a)
                    post = sum(ap['stats'][j, 0] for j in nxt if ap['team'][j] == club) / 90 / (c - b)
                    out[('minutes', g)].append((v, post, (pre, base), club))
    for (g, f, t), v in side.items():
        if len(v) >= 2 and (f, t) in resid:
            out[('chances', g)].append((np.mean(v, 0), -resid[(f, t)], (f'{t}-{fx[f][3]}',), t))
    ready = {}
    for k, rows in out.items():
        x, y, club = np.array([r[0] for r in rows]), np.array([r[1] for r in rows], float), np.array([r[3] for r in rows])
        z = np.column_stack((x, y))
        if k[0] == 'chances':                                                      # against his own club's average that season
            _, c = np.unique([r[2][0] for r in rows], return_inverse=True); n = np.bincount(c)
            z = z - np.column_stack([np.bincount(c, z[:, j]) / n for j in range(z.shape[1])])[c]
        else:
            q = np.column_stack((np.ones(len(rows)), np.array([r[2] for r in rows], float)))
            z = z - q @ np.linalg.lstsq(q, z, rcond=None)[0]
        ready[k] = (z[:, :-1], z[:, -1], club)
    return ready


def weights(judges, g):
    """Each trait's evidence (t) added over the three judges; a trait with none counts for nothing."""
    total = np.zeros(len(TRAITS)); each = {}
    for j in JUDGES:
        x, y, _ = judges[(j, g)]; x = x[:, :len(TRAITS)]; b = np.linalg.inv(x.T @ x); w = b @ x.T @ y; e = y - x @ w
        t = w / np.sqrt(np.diag(b) * e.var()); each[j] = dict(zip(TRAITS, t.round(2).tolist())); total += t
    w = np.maximum(total, 0)
    return w / w.sum(), each


def score(judges, g, w):
    """How each judge ranks the new score and production's, as r x root n, added over the judges,
    and the interval of the difference from resampling clubs."""
    clubs = np.unique(np.concatenate([judges[(j, g)][2] for j in JUDGES])); sums = {}
    for j in JUDGES:
        x, y, c = judges[(j, g)]; at = np.searchsorted(clubs, c); s = (x[:, :len(TRAITS)] @ w, x[:, -1])
        sums[j] = np.array([np.bincount(at, v, len(clubs)) for v in (np.ones(len(y)), y * y, s[0] * y, s[0] ** 2, s[1] * y, s[1] ** 2)])
    def stat(times):
        r = []
        for j in JUDGES:
            n, yy, ay, aa, by, bb = sums[j] @ times; r.append((ay / np.sqrt(aa * yy), by / np.sqrt(bb * yy)))
        r = np.array(r); root = np.sqrt([sums[j][0].sum() for j in JUDGES]); return r, (r * root[:, None]).sum(0) / np.sqrt(3)
    r, z = stat(np.ones(len(clubs))); rng = np.random.default_rng(dt.SEED)
    d = np.array([stat(np.bincount(rng.integers(0, len(clubs), len(clubs)), minlength=len(clubs)))[1] for _ in range(dt.DRAWS)])
    ci = lambda v: np.quantile(v, [.025, .975]).tolist()
    return {'n': {j: int(sums[j][0].sum()) for j in JUDGES}, 'r_new': dict(zip(JUDGES, r[:, 0].tolist())), 'r_production': dict(zip(JUDGES, r[:, 1].tolist())),
            'new': float(z[0]), 'new_ci95': ci(d[:, 0]), 'production': float(z[1]), 'production_ci95': ci(d[:, 1]),
            'delta': float(z[0] - z[1]), 'delta_ci95': ci(d[:, 0] - d[:, 1])}


def setup():
    a, b, sha = dt.load(); ap, fx, team, when = dt.appearances(a, b)
    index = defaultdict(list)
    for i, p in enumerate(ap['player']):
        index[p].append(i)
    total = {(r[0], r[2]): (r[dt.S['duels']] or 0, r[dt.S['duels_won']] or 0) for r in a['apps']}
    duels = np.array([total[k] for k in zip(ap['fixture'], ap['player'])], float)
    raw = sh.OPEN.read_bytes(); height = {int(k): v for k, v in json.loads(raw)['height_cm'].items()}
    before = json.loads((ROOT.parent / 'defending_traits/results.json').read_text()); tall = sh.table(ap, index, dt.DEV, height)
    coef = sh.fit(tall, True); pull = min(sh.PULLS, key=lambda k: sh.loss(tall, sh.predict(tall, coef, k)).mean())
    extra = (before['traits'], before['exposure_powers'], (coef, pull), height)
    return a, ap, fx, when, dt.chances_against(ap, fx, team, when), index, duels, extra, hashlib.sha256(sha.encode() + raw).hexdigest()


def main():
    a, ap, fx, when, resid, index, duels, extra, sha = setup()
    dev = judge_rows(ap, fx, when, resid, index, duels, DEV, day(2021, 1), SPLIT, extra)
    w = {g: weights(dev, g) for g in ('CB', 'FB')}
    for g in w:
        print(g, dict(zip(TRAITS, w[g][0].round(2).tolist())), w[g][1])
    only_dev = sys.argv[1:] == ['dev']
    judges = dev if only_dev else judge_rows(ap, fx, when, resid, index, duels, TEST, SPLIT, day(2027, 1), extra)
    out = {g: score(judges, g, w[g][0]) for g in w}
    for g, o in out.items():
        print(g, json.dumps(o))
    if only_dev:
        return
    s = out['CB']; lo, hi = s['delta_ci95']
    res = {'generated_at': datetime.now(timezone.utc).isoformat(), 'code_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(), 'input_sha256': sha,
           'weights': {g: dict(zip(TRAITS, v[0].tolist())) for g, v in w.items()}, 'evidence': {g: v[1] for g, v in w.items()}, 'positions': out,
           'summary': {'metric': 'other', 'evaluation': 'backtest', 'unseen': 'partly',
                       'label': "Centre-backs, 2024-07 onwards: agreement with chances given up, the next club's level and the coach's minutes (sum of r x "
                                'root n over the three, over root 3; sign turned so lower is better): the new defending score against production\'s',
                       'n': sum(s['n'].values()), 'baseline': -s['production'], 'after': -s['new'], 'delta': -s['new'] + s['production'],
                       'interval': [-hi, -lo], 'passes': bool(lo > 0 and s['new_ci95'][0] > 0)}}
    (ROOT / 'results.json').write_text(json.dumps(res, indent=1, allow_nan=False) + '\n')


if __name__ == '__main__':
    main()
