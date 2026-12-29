"""An attacking score from single traits, weighted by what they are worth. See DESIGN.md.

    python experiments/attacking_score/run.py dev    # the weights, and scores on development only
    python experiments/attacking_score/run.py        # the test: results.json"""
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
import hashlib
import importlib.util
import json
import sys

import numpy as np

ROOT = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('attacking_traits', ROOT.parent / 'attacking_traits/run.py')
at = importlib.util.module_from_spec(spec); spec.loader.exec_module(at)
dt, pr = at.dt, at.dt.pr
TRAITS = ['shooting', 'creating', 'dribbling', 'wins_fouls', 'works_back', 'keeps_ball', 'strength']   # those that passed MC-0130
K = len(TRAITS)
GROUPS, JUDGES, SPLIT, day = at.GROUPS, ('chances', 'moves', 'minutes'), dt.FIT_TO, dt.day
DEV = [day(y, m) for y in (2021, 2022, 2023) for m in (1, 7)] + [day(2024, 1)]
TEST = [day(2024, 7), day(2025, 1), day(2025, 7), day(2026, 1), day(2026, 7)]
MIX = {g: pr.WEIGHTS[g] for g in GROUPS}                # production's weight on each stat, his position's


def production_inputs(a, ap):
    """Each appearance's stats as production's figures read them, with his share of his side's xG."""
    fx = {f[0]: f for f in a['fixtures']}; side = defaultdict(int); raw = {}
    for r in a['apps']:
        side[r[0], r[1]] += r[dt.S['shots_on']] or 0; raw[r[0], r[2]] = r
    keys = ('goals', 'assists', 'shots_on', 'key_passes', 'dribbles', 'dribbles_won', 'passes', 'passes_accurate', 'tackles', 'interceptions', 'blocks', 'duels', 'duels_won')
    out = np.zeros((len(ap['player']), len(keys) + 1))
    for i, (f, p, t) in enumerate(zip(ap['fixture'], ap['player'], ap['team'])):
        r = raw[f, p]; v = [r[dt.S[k]] or 0 for k in keys]; xg = fx[f][12] if t == fx[f][4] else fx[f][13]
        out[i] = v + [pr.XG_SCALE * float(xg) * v[2] / side[f, t] if xg is not None and side[f, t] else pr.GOALS_PER_SHOT_ON * v[2]]
    return keys + ('xg',), out


def production_stats(s, minutes, keys):
    """Production's own metrics from summed stats (player_ratings.metrics), possession left as it is."""
    q = dict(zip(keys, s.T)); m = minutes / 90
    return {'xg_fin': (q['xg'] + (q['goals'] - q['xg']) * q['shots_on'] / (q['shots_on'] + pr.FINISHING_K)) / m,
            'key_passes': q['key_passes'] / m, 'assists': q['assists'] / m, 'passes': q['passes'] / m, 'pass_acc': q['passes_accurate'] / np.maximum(q['passes'], 1),
            'dribbles_won': q['dribbles_won'] / m, 'dribbles_lost': np.maximum(q['dribbles'] - q['dribbles_won'], 0) / m,
            'tackles_int': (q['tackles'] + q['interceptions']) / m, 'blocks': q['blocks'] / m, 'duels_pct': q['duels_won'] / np.maximum(q['duels'], 1)}


def snapshot(ap, index, keys, stats, cut, traits, powers):
    """Every such player seen lately, at one date: the traits (last 100 games), production's score (last
    20) and the two together, in standard deviations against his position in his league."""
    rows = []
    for p, ix in index.items():
        d = [ap['when'][i] for i in ix]; i = dt.bisect_left(d, cut)
        far = ix[max(i - 100, dt.bisect_left(d, cut - timedelta(days=dt.MEMORY_DAYS))):i]
        if not far or ap['when'][far[-1]] < cut - timedelta(days=270) or ap['stats'][far, 0].sum() < 600:
            continue
        mins = defaultdict(float)
        for j in far[-20:]:
            mins[at.GROUP.get(ap['role'][j], 'other')] += ap['stats'][j, 0]
        g = max(mins, key=mins.get)
        if g != 'other':
            rows.append({'player': p, 'group': g, 'league': ap['league'][far[-1]], 'far': np.array(far), 'last': np.array(far[-20:]), 'next': ix[i:]})
    grp = np.array([r['group'] for r in rows])

    def scaled(v):
        v = dt.centred(v, rows, 'league')
        for g in GROUPS:
            v[grp == g] /= max(v[grp == g].std(), 1e-9)
        return v
    x = [scaled(at.pulled(np.array([at.pair(ap, r['far'], n, powers, traits[n]['half_life']) for r in rows]), rows, traits[n]['pull'])) for n in TRAITS]
    m = {k: scaled(v) for k, v in production_stats(np.array([stats[r['last']].sum(0) for r in rows]), np.array([ap['stats'][r['last'], 0].sum() for r in rows]), keys).items()}
    rival = scaled(np.array([sum(w * m[k][i] for k, w in MIX[g].items() if k in m) for i, g in enumerate(grp)]))
    return rows, np.column_stack(x + [rival])


def created(fx, team, when):
    """Each side-match's expected goals for, less what the clubs' levels and home advantage say
    (dt.chances_against, read from the attacking side)."""
    against = dt.chances_against(None, fx, team, when)
    return {(f, (fx[f][4] if t == fx[f][5] else fx[f][5])): v for (f, t), v in against.items()}


def judge_rows(ap, fx, when, resid, index, keys, stats, cuts, lo, hi, extra):
    """For each judge and position: traits and rival, outcome (good = high), and his club, each less
    the controls. Only outcomes from lo up to hi are used."""
    out = {(j, g): [] for j in JUDGES for g in GROUPS}; side, games = defaultdict(list), defaultdict(list)
    level = np.array([(fx[f][8] if t == fx[f][4] else fx[f][10]) or np.nan for f, t in zip(ap['fixture'], ap['team'])], float) / 100
    mean = lambda v: float(np.nanmean(v)) if not np.isnan(v).all() else np.nan
    for f in fx.values():
        for t in (f[4], f[5]):
            games[t].append(when[f[0]])
    for t in games:
        games[t].sort()
    for n, cut in enumerate(cuts):
        end = min(cuts[n + 1] if n + 1 < len(cuts) else hi, hi)
        rows, x = snapshot(ap, index, keys, stats, cut, *extra)
        for r, v in zip(rows, x):
            g, club, base = r['group'], ap['team'][r['far'][-1]], mean(level[r['far'][-10:]])
            later = [j for j in r['next'] if lo <= ap['when'][j] < hi]
            for j in later:                                                        # judge 1: chances his side makes
                if ap['when'][j] >= end:
                    break
                if ap['stats'][j, 0] >= 45 and at.GROUP.get(ap['role'][j]) == g:
                    side[(g, ap['fixture'][j], ap['team'][j])].append(v)
            if np.isnan(base):
                continue
            new = [j for j in later if cut + timedelta(days=180) <= ap['when'][j] < cut + timedelta(days=400)][:15]
            if new and ap['team'][new[0]] != club and not np.isnan(mean(level[new])):       # judge 2: the club that takes him next
                out[('moves', g)].append((v, mean(level[new]), (base,), club))
            if cut.month == 7:                                                     # judge 3: how much his coach plays him next
                w = games[club]; i, b, c = (dt.bisect_left(w, q) for q in (cut - timedelta(days=330), cut, min(cut + timedelta(days=200), hi)))
                nxt = [j for j in later if ap['when'][j] < cut + timedelta(days=200)]
                if b - i >= 20 and c - b >= 10 and nxt and ap['team'][nxt[0]] == club:
                    pre = sum(ap['stats'][j, 0] for j in r['far'] if ap['team'][j] == club and ap['when'][j] >= cut - timedelta(days=330)) / 90 / (b - i)
                    out[('minutes', g)].append((v, sum(ap['stats'][j, 0] for j in nxt if ap['team'][j] == club) / 90 / (c - b), (pre, base), club))
    for (g, f, t), v in side.items():
        if (f, t) in resid:
            out[('chances', g)].append((np.mean(v, 0), resid[(f, t)], (f'{t}-{fx[f][3]}',), t))
    ready = {}
    for k, rows in out.items():
        z = np.column_stack((np.array([r[0] for r in rows]), np.array([r[1] for r in rows], float)))
        if k[0] == 'chances':                                                      # against his own club's average that season
            _, c = np.unique([r[2][0] for r in rows], return_inverse=True); n = np.bincount(c)
            z = z - np.column_stack([np.bincount(c, z[:, j]) / n for j in range(z.shape[1])])[c]
        else:
            q = np.column_stack((np.ones(len(rows)), np.array([r[2] for r in rows], float))); z = z - q @ np.linalg.lstsq(q, z, rcond=None)[0]
        ready[k] = (z[:, :-1], z[:, -1], np.array([r[3] for r in rows]))
    return ready


def weights(judges, g):
    """Each trait's evidence (t) added over the three judges; a trait with none counts for nothing."""
    total, each = np.zeros(K), {}
    for j in JUDGES:
        x, y, _ = judges[(j, g)]; x = x[:, :K]; b = np.linalg.inv(x.T @ x); w = b @ x.T @ y; e = y - x @ w
        t = w / np.sqrt(np.diag(b) * e.var()); each[j] = dict(zip(TRAITS, t.round(2).tolist())); total += t
    w = np.maximum(total, 0)
    return w / w.sum(), each


def score(judges, w):
    """Each score's partial correlation with each judge x root n, added over the judges (over root 3),
    and over the positions (over root 3), with intervals from resampling clubs."""
    clubs = np.unique(np.concatenate([v[2] for v in judges.values()])); sums = {}
    for (j, g), (x, y, c) in judges.items():
        i = np.searchsorted(clubs, c); new, old = x[:, :K] @ w[g], x[:, K]; both = new / new.std() + old / old.std()
        sums[j, g] = np.array([np.bincount(i, v, len(clubs)) for v in [np.ones(len(y)), y * y] + [q for s in (new, old, both) for q in (s * y, s * s)]])
    def stat(times):
        out = {g: np.zeros(3) for g in GROUPS}; r = {}
        for k, m in sums.items():
            n, yy, *v = m @ times; r[k] = np.array([v[2 * i] / np.sqrt(v[2 * i + 1] * yy) for i in range(3)]); out[k[1]] += r[k] * np.sqrt(sums[k][0].sum()) / np.sqrt(3)
        out['all'] = sum(out[g] for g in GROUPS) / np.sqrt(3)
        return out, r
    z, r = stat(np.ones(len(clubs))); rng = np.random.default_rng(dt.SEED)
    d = [stat(np.bincount(rng.integers(0, len(clubs), len(clubs)), minlength=len(clubs)))[0] for _ in range(dt.DRAWS)]
    ci = lambda v: np.quantile(v, [.025, .975]).tolist(); out = {}
    for g in ('all',) + GROUPS:
        q = np.array([v[g] for v in d]); new, old, both = z[g]
        out[g] = {'new': float(new), 'new_ci95': ci(q[:, 0]), 'production': float(old), 'production_ci95': ci(q[:, 1]), 'delta': float(new - old), 'delta_ci95': ci(q[:, 0] - q[:, 1]),
                  'both': float(both), 'both_delta': float(both - old), 'both_delta_ci95': ci(q[:, 2] - q[:, 1])}
    judged = {f'{j}_{g}': {'n': int(sums[j, g][0].sum()), 'new': float(v[0]), 'production': float(v[1])} for (j, g), v in r.items()}
    return out, judged


def setup():
    a, b, sha = dt.load(); _, fx, team, when = None, *facts(a, b); ap = at.appearances(a, b); index = defaultdict(list)
    for i, p in enumerate(ap['player']):
        index[p].append(i)
    before = json.loads((ROOT.parent / 'attacking_traits/results.json').read_text()); keys, stats = production_inputs(a, ap)
    return a, ap, fx, when, created(fx, team, when), index, keys, stats, (before['traits'], before['exposure_powers']), sha


def facts(a, b):
    fx = {f[0]: f for f in a['fixtures']}
    return fx, {(r[0], r[1]): r[2:] for r in b['teams']}, {k: datetime.fromisoformat(f[1]) for k, f in fx.items()}


def main():
    a, ap, fx, when, resid, index, keys, stats, extra, sha = setup()
    dev = judge_rows(ap, fx, when, resid, index, keys, stats, DEV, day(2021, 1), SPLIT, extra); found = {g: weights(dev, g) for g in GROUPS}; w = {g: v[0] for g, v in found.items()}
    for g in GROUPS:
        print(g, dict(zip(TRAITS, w[g].round(2).tolist())), found[g][1])
    only_dev = sys.argv[1:] == ['dev']
    out, judged = score(dev if only_dev else judge_rows(ap, fx, when, resid, index, keys, stats, TEST, SPLIT, day(2027, 1), extra), w)
    for g, o in out.items():
        print(g, {k: np.round(v, 2).tolist() for k, v in o.items()})
    print({k: (v['n'], round(v['new'], 3), round(v['production'], 3)) for k, v in judged.items()})
    if only_dev:
        return
    s = out['all']; lo, hi = s['delta_ci95']
    res = {'generated_at': datetime.now(timezone.utc).isoformat(), 'code_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(), 'input_sha256': sha,
           'weights': {g: dict(zip(TRAITS, v.tolist())) for g, v in w.items()}, 'evidence': {g: v[1] for g, v in found.items()}, 'positions': out, 'judges': judged,
           'summary': {'metric': 'other', 'evaluation': 'backtest', 'unseen': 'partly',
                       'label': "Strikers, wide and central midfielders, 2024-07 onwards: agreement with chances made, the next club's level and the coach's "
                                "minutes (sums of r x root n; sign turned so lower is better): the new attacking score against production's",
                       'n': sum(v['n'] for v in judged.values()), 'baseline': -s['production'], 'after': -s['new'], 'delta': -s['new'] + s['production'],
                       'interval': [-hi, -lo], 'passes': bool(lo > 0 and s['new_ci95'][0] > 0)}}
    (ROOT / 'results.json').write_text(json.dumps(res, indent=1, allow_nan=False) + '\n')


if __name__ == '__main__':
    main()
