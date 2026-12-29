"""Which players will move up to a stronger club? See DESIGN.md. Written before any result was read.

    python experiments/rising_players/run.py         # the test: results.json
    python experiments/rising_players/run.py list    # today's players, printed only"""
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
import hashlib
import importlib.util
import json
import sys

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression

ROOT = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('breakouts', ROOT.parent / 'breakouts/run.py')
bo = importlib.util.module_from_spec(spec); spec.loader.exec_module(bo)
pr = bo.pr

MAX_AGE, MAX_CLUB, UP, STAY, TOP = 28, 1000, 40, 450, 50
STATS = ('xg_fin', 'goals', 'assists', 'shots_on', 'key_passes', 'dribbles_won', 'passes', 'pass_acc', 'duels_pct', 'tackles_int', 'dribbled_past')
PENALTIES = (.003, .01, .03, .1, .3, 1.)


def clubs_at(w, cut):
    """Each club's level at a date (its last match before; its first after if it had none), and league matches this season."""
    out, games = {}, defaultdict(int)
    for f in w.data['fixtures']:
        for t, lt in ((f[4], f[9]), (f[5], f[11])):
            if lt is not None and (w.when[f[0]] < cut or t not in out):
                out[t] = lt
            if w.when[f[0]] < cut:
                games[t, f[3]] += 1
    return out, games


def people(w, cut, future=True):
    level, games = clubs_at(w, cut); rows = []
    for r in w.at(cut, future):
        if r['age'] >= MAX_AGE or level.get(r['team'], 9999) >= MAX_CLUB:
            continue
        r['here'] = level[r['team']]; r['share'] = min(r['minutes'] / 90 / max(games[r['team'], r['season']], 1), 1.)
        if future:
            mins = defaultdict(int)
            for a in r['next']:
                mins[a[1]] += a[3]
            r['up'] = int(any(m >= STAY and t not in r['clubs'] and level.get(t, 0) >= r['here'] + UP for t, m in mins.items()))
        rows.append(r)
    return rows


def tables(w, rows):
    """(baseline features, new features)."""
    groups, leagues = sorted(pr.OUTFIELD_GROUPS), sorted(w.data['leagues']); base, new = [], []
    for r in rows:
        a = (r['age'] - 23) / 4
        b = [r['ability'] / 10, r['here'] / 100, a, a * a, np.log(r['minutes'])] + [r['group'] == g for g in groups] + [r['league'] == g for g in leagues]
        m, norm = pr.metrics(r['entry']['sums']), w.norms[r['group']]; allm = w.all_norms[r['group']]
        z = [np.clip((m[k] - (norm.get(k) or allm[k])[0]) / (norm.get(k) or allm[k])[1], -4, 4) if m[k] is not None else 0. for k in STATS]
        pct = (r['pct'] - 50) / 25; had = r['last_pct'] is not None
        f = [r['gap'] / 10, pct, (r['last_pct'] - 50) / 25 if had else 0., had, max(r['pct'] - 90, 0) / 5, pct * a,
             (r['club'] - r['last_club']) / 100 if r['last_club'] is not None else 0., r['share'], pct * r['share'], np.log1p(r['past_minutes']) / 5] + z
        base.append(b); new.append(b + f)
    return np.array(base, float), np.array(new, float)


def with_norms(w):
    """Each position's average and spread for every stat used, also those its rank doesn't weigh."""
    seasons = defaultdict(bo.blank)
    for r in w.rows:
        if w.when[r[0]] < bo.NORM_END:
            pr._add_season(seasons[r[2], r[8]], r)
    got = defaultdict(lambda: defaultdict(list))
    for e in seasons.values():
        if e['sums']['minutes'] >= 900:
            for k, v in pr.metrics(e['sums']).items():
                if k in STATS and v is not None:
                    got[pr.season_group(e)][k].append(v)
    w.all_norms = {g: {k: (float(np.mean(v)), float(np.std(v)) or 1.) for k, v in d.items()} for g, d in got.items()}
    return w


def fit(kind, c, x, y):
    if kind == 'trees':
        m = HistGradientBoostingClassifier(max_depth=3, learning_rate=.04, max_iter=int(c), min_samples_leaf=60, l2_regularization=10, random_state=bo.SEED).fit(x, y)
        return lambda q: m.predict_proba(q)[:, 1]
    mean, sd = x.mean(0), x.std(0); sd[sd < 1e-9] = 1.
    m = LogisticRegression(C=c, max_iter=5000).fit((x - mean) / sd, y)
    return lambda q: m.predict_proba((q - mean) / sd)[:, 1]


def loss(p, y):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return -(y * np.log(p) + (1 - y) * np.log(1 - p))


def held_out(kind, c, x, y, cut):
    return float(np.mean(np.concatenate([loss(fit(kind, c, x[cut != k], y[cut != k])(x[cut == k]), y[cut == k]) for k in np.unique(cut)])))


def choose(x, y, cut, trees):
    tried = {('logistic', c): held_out('logistic', c, x, y, cut) for c in PENALTIES}
    if trees:
        tried.update({('trees', n): held_out('trees', n, x, y, cut) for n in (40, 80, 160)})
    return min(tried, key=tried.get), {f'{k} {c}': v for (k, c), v in tried.items()}


def hits(rows, value):
    """Of the TOP highest at each date, how many moved up."""
    out = {}
    for cut in sorted({r['cut'] for r in rows}):
        i = [k for k, r in enumerate(rows) if r['cut'] == cut]; best = sorted(i, key=lambda k: -value[k])[:TOP]
        out[cut.date().isoformat()] = int(sum(rows[k]['up'] for k in best))
    return out


def main():
    w = with_norms(bo.World()); only_list = sys.argv[1:] == ['list']
    dev = [r for c in bo.DEV for r in people(w, c)]; test = [r for c in bo.TEST for r in people(w, c)]
    y, cut = np.array([r['up'] for r in dev]), np.array([str(r['cut']) for r in dev]); b, n = tables(w, dev)
    (bk, bc), btried = choose(b, y, cut, False); (nk, nc), ntried = choose(n, y, cut, True)
    if only_list:
        both = dev + test; _, x = tables(w, both); now = datetime.fromisoformat(w.data['extracted_at']); rows = people(w, now, False)
        p = fit(nk, nc, x, np.array([r['up'] for r in both]))(tables(w, rows)[1])
        for i, k in enumerate(np.argsort(-p)):
            r = rows[k]
            print(json.dumps([i + 1, w.name[r['player']], w.team.get(r['team']), r['league'], r['group'], round(r['age'], 1), round(float(p[k]), 3), round(r['ability'], 1),
                              round(r['pct']), round(r['gap'], 1), int(r['minutes']), int(r['entry']['sums']['goals']), int(r['entry']['sums']['assists'])], ensure_ascii=False))
        return
    t = np.array([r['up'] for r in test]); tb, tn = tables(w, test); pb, pn = fit(bk, bc, b, y)(tb), fit(nk, nc, n, y)(tn); who = [r['player'] for r in test]
    old, new = loss(pb, t), loss(pn, t); d = bo.spread(new - old, who); lists = {'new': pn, 'baseline': pb, 'ability': [r['ability'] for r in test], 'stats_percentile': [r['pct'] for r in test],
        'goals_and_assists': [r['entry']['sums']['goals'] + r['entry']['sums']['assists'] for r in test]}
    found = {k: hits(test, v) for k, v in lists.items()}; band = np.digitize(pn, [.02, .05, .1, .2, .3, .5])
    res = {'generated_at': datetime.now(timezone.utc).isoformat(), 'code_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(), 'input_sha256': w.sha,
           'breakouts_code_sha256': hashlib.sha256(Path(bo.__file__).read_bytes()).hexdigest(), 'chosen': {'baseline': [bk, bc], 'new': [nk, nc]}, 'development': {'baseline': btried, 'new': ntried},
           'rows': {'development': len(dev), 'test': len(test), 'moved_up_development': int(y.sum()), 'moved_up_test': int(t.sum())},
           'of_the_top_50': found, 'of_the_top_50_total': {k: sum(v.values()) for k, v in found.items()}, 'top_50_dates': len(bo.TEST),
           'stated_against_happened': [[int((band == k).sum()), float(pn[band == k].mean()), float(t[band == k].mean())] for k in np.unique(band)],
           'summary': {'metric': 'log_loss', 'evaluation': 'backtest', 'unseen': 'partly',
                       'label': 'Players of 27 or under at clubs rated under 1,000, 2024-07 onwards: chance of playing for a clearly stronger club within 350 days, form added against Ability, club, age, position, league and minutes',
                       'n': len(test), 'baseline': float(old.mean()), 'after': float(new.mean()), 'delta': float(new.mean() - old.mean()), 'interval': d['ci95'],
                       'passes': bool(d['ci95'][1] < 0 and sum(found['new'].values()) >= sum(found['baseline'].values()))}}
    (ROOT / 'results.json').write_text(json.dumps(res, indent=1, allow_nan=False) + '\n'); print(json.dumps(res, indent=1))


if __name__ == '__main__':
    main()
