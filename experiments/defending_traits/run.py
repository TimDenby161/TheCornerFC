"""Defending, one trait at a time, for centre-backs and full-backs. See DESIGN.md.

    python experiments/defending_traits/run.py dev     # development only: settings and their scores, no test row read
    python experiments/defending_traits/run.py         # settings from development, then the test: results.json

Reads ../club_level_speed/inputs.json.gz and inputs.json.gz here (read-only production extracts)."""
from bisect import bisect_left
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
import gzip
import hashlib
import json
import sys

import numpy as np
from scipy.sparse import csr_matrix, diags
from scipy.sparse.linalg import cg
from scipy.stats import rankdata

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parents[1]
sys.path.insert(0, str(REPO))
from thecornerfc.models import player_ratings as pr  # noqa: E402
from thecornerfc.models.positions import group as role_group  # noqa: E402

BASE, EXTRA = REPO / 'experiments/club_level_speed/inputs.json.gz', ROOT / 'inputs.json.gz'
day = lambda y, m: datetime(y, m, 1, tzinfo=timezone.utc)
DEV = [day(2022, 7), day(2023, 1), day(2023, 7), day(2024, 1)]
TEST = [day(2024, 7), day(2025, 1), day(2025, 7), day(2026, 1)]
FIT_TO = day(2024, 7)                    # exposures and expected chances are fitted on matches before this
MINUTES, NEXT, MEMORY, MEMORY_DAYS = 900, 20, 100, 1100
HALF_LIVES, PULLS = (10, 20, 40, 80), (2, 5, 10, 20, 40, 80)
SEED, DRAWS = 20260927, 1000
GROUP = {'CB': 'CB', 'FB': 'FB', 'WB': 'FB'}
S = {k: 8 + i for i, k in enumerate(pr.STATS[3:])}
# counted traits: what is counted, what gives him the chance (the opponent's ball, or its shots), sign
COUNTS = {'tackling': ('tackles', 'ball', 1), 'reading': ('interceptions', 'ball', 1), 'blocking': ('blocks', 'shots', 1),
          'not_beaten': ('dribbled_past', 'ball', -1), 'clean': ('fouls_committed', 'ball', -1)}
SHARES = ('strength', 'one_on_one')      # won out of tried
FIELDS = ['minutes'] + [c for c, _, _ in COUNTS.values()] + ['str_won', 'str_n', 'one_won', 'one_n']
MIN_REPEAT, MIN_LOW = .30, .20


def load():
    raw, raw2 = gzip.decompress(BASE.read_bytes()), gzip.decompress(EXTRA.read_bytes())
    a, b = json.loads(raw), json.loads(raw2)
    return a, b, hashlib.sha256(raw + raw2).hexdigest()


def appearances(a, b):
    """Arrays over every appearance, in time order: who, club, league, when, role, counts and what
    his match gave him: the opponent's share of the ball and its shots."""
    fx = {f[0]: f for f in a['fixtures']}
    when = {k: datetime.fromisoformat(f[1]) for k, f in fx.items()}
    drawn = {(f, p): n for f, p, n in b['fouls_drawn']}
    team = {(r[0], r[1]): r[2:] for r in b['teams']}
    passes = defaultdict(float)
    for r in a['apps']:
        passes[(r[0], r[1])] += r[S['passes']] or 0
    out = defaultdict(list)
    for r in sorted((r for r in a['apps'] if r[0] in fx), key=lambda r: when[r[0]]):
        f = fx[r[0]]; opp = f[5] if r[1] == f[4] else f[4]
        g = lambda k: r[S[k]] or 0
        own_rank, opp_rank = (f[8], f[10]) if r[1] == f[4] else (f[10], f[8])
        t = team.get((r[0], opp)); ball = t[0] if t and t[0] else None
        if ball is None and passes[(r[0], opp)] > 0 and passes[(r[0], r[1])] > 0:
            ball = 100 * passes[(r[0], opp)] / (passes[(r[0], opp)] + passes[(r[0], r[1])])
        won = g('duels_won') - g('tackles') - g('dribbles_won') - drawn.get((r[0], r[2]), 0)
        lost = g('duels') - g('duels_won') - g('dribbled_past') - (g('dribbles') - g('dribbles_won')) - g('fouls_committed')
        won, lost = max(won, 0), max(lost, 0)
        out['fixture'].append(r[0]); out['player'].append(r[2]); out['team'].append(r[1]); out['league'].append(f[2])
        out['when'].append(when[r[0]]); out['role'].append(role_group(r[6]) if r[6] else None)
        out['ball'].append(min(max((ball or 50) / 50, .3), 1.7))
        out['shots'].append(min(max((t[1] if t and t[1] is not None else 12) / 12, .15), 3))
        out['gap'].append(((opp_rank or 900) - (own_rank or 900)) / 100)
        out['stats'].append([r[3]] + [g(c) for c, _, _ in COUNTS.values()] + [won, won + lost, g('tackles'), g('tackles') + g('dribbled_past')])
    for k in ('ball', 'shots', 'gap', 'stats'):
        out[k] = np.array(out[k], float)
    return dict(out), fx, team, when


def exposure_powers(ap):
    """For each counted trait, how the count moves with the opponent's ball (or shots) and with the gap
    in club level, measured within a player's own half-seasons: Poisson, conditional on his total."""
    t = np.array([w < FIT_TO for w in ap['when']]) & np.array([r in GROUP for r in ap['role']])
    half = [(p, w.year, w.month > 6) for p, w, k in zip(ap['player'], ap['when'], t) if k]
    _, g = np.unique(np.array([hash(h) for h in half]), return_inverse=True)
    mins, out = ap['stats'][t, 0], {}
    for name, (col, chance, _) in COUNTS.items():
        y = ap['stats'][t, FIELDS.index(col)]
        x = np.column_stack((np.log(ap[chance][t]), ap['gap'][t])); w = np.zeros(2)
        tot = np.bincount(g, y)
        for _ in range(30):
            mu = mins * np.exp(x @ w); s = np.bincount(g, mu); q = mu * (tot / s)[g]
            mean = np.column_stack([np.bincount(g, mu * x[:, j]) / s for j in (0, 1)])[g]
            z = x - mean
            step = np.linalg.solve((z * q[:, None]).T @ z, z.T @ (y - q)); w += step
            if abs(step).max() < 1e-7:
                break
        out[name] = w.tolist()
    return out


def chances_against(ap, fx, team, when):
    """Each side-match's expected goals against, less what the two clubs' levels and home advantage
    say; xG from shots inside and outside the box where the feed has none."""
    rows = []
    for fid, f in fx.items():
        for own, opp, home, r1, r2 in ((f[4], f[5], 1, f[8], f[10]), (f[5], f[4], 0, f[10], f[8])):
            t = team.get((fid, opp))
            if not t or t[1] is None or t[2] is None or r1 is None or r2 is None:
                continue
            rows.append((fid, own, home, (r2 - r1) / 100, (r1 + r2) / 200, t[2], max(t[1] - t[2], 0), t[4], when[fid]))
    early = np.array([r[8] < FIT_TO for r in rows])
    box = np.array([[r[5], r[6]] for r in rows], float); xg = np.array([np.nan if r[7] is None else r[7] for r in rows], float)
    k = early & ~np.isnan(xg)
    w = np.linalg.lstsq(box[k], xg[k], rcond=None)[0]
    y = np.where(np.isnan(xg), box @ w, xg)
    x = np.array([[1, r[2], r[3], r[3] ** 2, r[4]] for r in rows], float)
    c = np.linalg.lstsq(x[early], y[early], rcond=None)[0]
    return {(r[0], r[1]): v for r, v in zip(rows, y - x @ c)}


def with_without(ap, resid, lo, hi, decay, pull=20.):
    """Ridge: each side-match's chances against, over what was expected, shared among the players who
    played by minutes. A player's figure is his part (lower is better, so the sign is turned)."""
    a, b = bisect_left(ap['when'], lo), bisect_left(ap['when'], hi)
    sides, people, r, c, v, y, w = {}, {}, [], [], [], [], []
    for i in range(a, b):
        key = (ap['fixture'][i], ap['team'][i])
        if key not in resid:
            continue
        if key not in sides:
            sides[key] = len(sides); y.append(resid[key])
            w.append(.5 ** ((hi - ap['when'][i]).days / 365) if decay else 1.)
        r.append(sides[key]); c.append(people.setdefault(ap['player'][i], len(people))); v.append(min(ap['stats'][i, 0] / 90, 1))
    x = csr_matrix((v, (r, c)), shape=(len(sides), len(people))); W = diags(w)
    sol, info = cg(x.T @ W @ x + diags(np.full(len(people), pull)), x.T @ (W @ np.array(y)), rtol=1e-6, maxiter=500)
    assert info == 0
    return {p: -sol[i] for p, i in people.items()}


def rows_at(ap, index, cut, powers, resid):
    """Every centre-back and full-back with 900+ minutes in his last 20 and in his next 20 league games."""
    lo_ww, hi_ww = with_without(ap, resid, cut - timedelta(days=MEMORY_DAYS), cut, True), with_without(ap, resid, cut, cut + timedelta(days=365), False)
    out = []
    for p, idx in index.items():
        dates = [ap['when'][i] for i in idx]
        i = bisect_left(dates, cut)
        lo, hi = max(i - 20, bisect_left(dates, cut - timedelta(days=540))), min(i + NEXT, bisect_left(dates, cut + timedelta(days=365)))
        last, nxt = idx[lo:i], idx[i:hi]
        if len(last) == 0 or len(nxt) == 0 or ap['stats'][last, 0].sum() < MINUTES or ap['stats'][nxt, 0].sum() < MINUTES:
            continue
        roles = Counter()
        for j in last:
            if ap['role'][j]:
                roles[GROUP.get(ap['role'][j], 'other')] += ap['stats'][j, 0]
        if not roles or roles.most_common(1)[0][0] == 'other':
            continue
        far = idx[max(i - MEMORY, bisect_left(dates, cut - timedelta(days=MEMORY_DAYS))):i]
        club = Counter()
        for j in nxt:
            club[ap['team'][j]] += ap['stats'][j, 0]
        out.append({'player': p, 'group': roles.most_common(1)[0][0], 'league': ap['league'][last[-1]],
                    'next_league': ap['league'][nxt[len(nxt) // 2]], 'moved': club.most_common(1)[0][0] != ap['team'][last[-1]],
                    'far': np.array(far), 'last': np.array(last), 'next': np.array(nxt),
                    'ww': (lo_ww.get(p), hi_ww.get(p))})
    return out


def exposure(ap, idx, name, powers):
    chance = COUNTS[name][1]
    return ap['stats'][idx, 0] / 90 * ap[chance][idx] ** powers[name][0] * np.exp(powers[name][1] * ap['gap'][idx])


def pair(ap, idx, name, powers, half=None):
    """(what he did, what he had the chance to do) over the given games, fading by half-life."""
    w = np.ones(len(idx)) if half is None else .5 ** (np.arange(len(idx))[::-1] / half)
    if name in COUNTS:
        return w @ ap['stats'][idx, FIELDS.index(COUNTS[name][0])], w @ exposure(ap, idx, name, powers)
    a, b = ('str_won', 'str_n') if name == 'strength' else ('one_won', 'one_n')
    return w @ ap['stats'][idx, FIELDS.index(a)], w @ ap['stats'][idx, FIELDS.index(b)]


def production_pair(ap, idx, name):
    """Production's figure for a counted trait: last 20, per 90, possession-adjusted in full."""
    c = ap['stats'][idx, FIELDS.index(COUNTS[name][0])]
    f = np.ones(len(idx)) if name == 'clean' else np.clip(1 / ap['ball'][idx], .5, 2)
    return (c * f).sum(), ap['stats'][idx, 0].sum() / 90


def centred(v, rows, league):
    """Less the average of his position in his league (positions apart; thin leagues together)."""
    keys = [(r['group'], r[league]) for r in rows]
    n = Counter(keys); keys = [k if n[k] >= 10 else (k[0], 'rest') for k in keys]
    s, m = defaultdict(float), Counter(keys)
    for k, x in zip(keys, v):
        s[k] += x
    return np.array([x - s[k] / m[k] for k, x in zip(keys, v)])


def rho(a, b):
    return float(np.corrcoef(rankdata(a), rankdata(b))[0, 1])


def values(ap, rows, name, powers, half, pull):
    """(his figure before the cut, his figure after it), both against his league's average."""
    if name == 'with_without':
        return centred([r['ww'][0] or 0 for r in rows], rows, 'league'), centred([r['ww'][1] or 0 for r in rows], rows, 'next_league')
    sign = COUNTS[name][2] if name in COUNTS else 1
    a = np.array([pair(ap, r['far'], name, powers, half) for r in rows]); b = np.array([pair(ap, r['next'], name, powers) for r in rows])
    g = np.array([r['group'] for r in rows]); before, after = np.zeros(len(rows)), np.zeros(len(rows))
    for k in set(g):
        m = g == k; mu = a[m, 0].sum() / a[m, 1].sum()
        before[m] = (a[m, 0] + pull * mu) / (a[m, 1] + pull); after[m] = (b[m, 0] + mu) / (b[m, 1] + 1)
    return centred(sign * before, rows, 'league'), centred(sign * after, rows, 'next_league')


NAMES = list(COUNTS) + list(SHARES) + ['with_without']


def settings(ap, tables, powers):
    """Half-life and pull for each trait: the best average repeat over the development cuts."""
    best = {}
    for name in NAMES:
        grid = [(None, None)] if name == 'with_without' else [(h, k) for h in HALF_LIVES for k in PULLS]
        best[name] = max(((np.mean([rho(*values(ap, t, name, powers, h, k)) for t in tables]), h, k) for h, k in grid), key=lambda x: x[0])
    return best


def repeat(ap, tables, name, powers, h, k, moved):
    """Repeat rate averaged over cuts, and its interval from resampling players."""
    got = []
    for t in tables:
        a, b = values(ap, t, name, powers, h, k); m = np.array([r['moved'] == moved for r in t])
        got.append((a[m], b[m], np.array([r['player'] for r in t])[m]))
    ids = np.unique(np.concatenate([g[2] for g in got])); at = [np.searchsorted(ids, g[2]) for g in got]
    rng, d = np.random.default_rng(SEED), []
    for _ in range(DRAWS):
        times = np.bincount(rng.integers(0, len(ids), len(ids)), minlength=len(ids))
        one = []
        for (a, b, _), i in zip(got, at):
            j = np.repeat(np.arange(len(i)), times[i]); one.append(rho(a[j], b[j]))
        d.append(np.mean(one))
    return {'n': int(sum(len(g[0]) for g in got)), 'repeat': float(np.mean([rho(g[0], g[1]) for g in got])),
            'ci95': np.quantile(d, [.025, .975]).tolist()}


def against_production(ap, tables, name, powers, h, k):
    """Predicting the raw count over his next 20 games: Poisson deviance per player, ours less production's.
    Both know the minutes and how the games went (the opponent's ball or shots)."""
    d, who = [], []
    for t in tables:
        a = np.array([pair(ap, r['far'], name, powers, h) for r in t]); q = np.array([production_pair(ap, r['last'], name) for r in t])
        y = np.array([ap['stats'][r['next'], FIELDS.index(COUNTS[name][0])].sum() for r in t])
        e = np.array([exposure(ap, r['next'], name, powers).sum() for r in t])
        e2 = np.array([(ap['stats'][r['next'], 0] / 90 * (1 if name == 'clean' else np.clip(ap['ball'][r['next']], .5, 2))).sum() for r in t])
        g = np.array([r['group'] for r in t]); ours, theirs = np.zeros(len(t)), np.zeros(len(t))
        for z in set(g):
            m = g == z
            mu, mq = a[m, 0].sum() / a[m, 1].sum(), q[m, 0].sum() / q[m, 1].sum()
            ours[m] = e[m] * (a[m, 0] + k * mu) / (a[m, 1] + k); theirs[m] = e2[m] * (q[m, 0] + 10 * mq) / (q[m, 1] + 10)
            ours[m] *= y[m].sum() / ours[m].sum(); theirs[m] *= y[m].sum() / theirs[m].sum()      # the season's level is neither's job
        dev = lambda p: 2 * (np.where(y > 0, y * np.log(np.maximum(y, 1) / p), 0) - y + p)
        d.append(dev(ours) - dev(theirs)); who.append(np.array([r['player'] for r in t]))
        base = dev(theirs) if len(d) == 1 else np.concatenate((base, dev(theirs)))
    return np.concatenate(d), base, np.concatenate(who)


def summed(d, base, who):
    """Mean difference per player and its interval from resampling players."""
    ids, at = np.unique(who, return_inverse=True); s, n = np.bincount(at, d), np.bincount(at)
    rng = np.random.default_rng(SEED); draws = [(lambda c: s[c].sum() / n[c].sum())(rng.integers(0, len(ids), len(ids))) for _ in range(DRAWS)]
    return {'n': int(len(d)), 'production': float(base.mean()), 'delta': float(d.mean()), 'relative': float(d.mean() / base.mean()),
            'ci95': np.quantile(draws, [.025, .975]).tolist()}


def main():
    a, b, sha = load()
    ap, fx, team, when = appearances(a, b)
    index = defaultdict(list)
    for i, p in enumerate(ap['player']):
        index[p].append(i)
    powers, resid = exposure_powers(ap), chances_against(ap, fx, team, when)
    print('powers (ball or shots, club gap):', {k: [round(x, 2) for x in v] for k, v in powers.items()}, flush=True)
    dev = [rows_at(ap, index, c, powers, resid) for c in DEV]
    best = settings(ap, dev, powers)
    only_dev = sys.argv[1:] == ['dev']
    tables = dev if only_dev else [rows_at(ap, index, c, powers, resid) for c in TEST]
    out, rows = {}, {}
    for name in NAMES:
        r, h, k = best[name]
        o = out[name] = {'development_repeat': float(r), 'half_life': h, 'pull': k,
                         'same_club': repeat(ap, tables, name, powers, h, k, False), 'moved': repeat(ap, tables, name, powers, h, k, True)}
        if name in COUNTS:
            rows[name] = against_production(ap, tables, name, powers, h, k)
            o['against_production'] = summed(*rows[name])
        o['passes'] = bool(o['moved']['repeat'] >= MIN_REPEAT and o['moved']['ci95'][0] > MIN_LOW
                           and (name not in COUNTS or o['against_production']['ci95'][1] < 0))
        x = o.get('against_production')
        print(f"{name:13} half {h} pull {k}  same {o['same_club']['repeat']:.2f}  moved {o['moved']['repeat']:.2f} "
              f"[{o['moved']['ci95'][0]:.2f}, {o['moved']['ci95'][1]:.2f}] n={o['moved']['n']}"
              + (f"  v production {x['relative']:+.1%} [{x['ci95'][0]:+.2f}, {x['ci95'][1]:+.2f}] of {x['production']:.1f}" if x else '')
              + f"  {o['passes']}", flush=True)
    if only_dev:
        return
    c = summed(np.mean([r[0] for r in rows.values()], 0), np.mean([r[1] for r in rows.values()], 0), rows['tackling'][2])
    passed = [n for n in NAMES if out[n]['passes']]
    res = {'generated_at': datetime.now(timezone.utc).isoformat(), 'environment': a.get('environment'),
           'input_sha256': sha, 'code_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
           'model_source_sha256': hashlib.sha256(Path(pr.__file__).read_bytes()).hexdigest(),
           'exposure_powers': powers, 'traits': out, 'passed': passed,
           'summary': {'metric': 'other', 'evaluation': 'backtest', 'unseen': 'partly',
                       'label': f"Tackles, interceptions, blocks, times dribbled past and fouls over a defender's next 20 league games, "
                                f"mean Poisson deviance, four cut-offs from 2024-07 ({c['n']:,} player rows): the new traits against production's figures",
                       'n': c['n'], 'baseline': c['production'], 'after': c['production'] + c['delta'], 'delta': c['delta'],
                       'interval': c['ci95'], 'passes': bool(c['ci95'][1] < 0)}}
    (ROOT / 'results.json').write_text(json.dumps(res, indent=1, allow_nan=False) + '\n')
    print('passed:', passed); print(json.dumps(res['summary'], indent=1))


if __name__ == '__main__':
    main()
