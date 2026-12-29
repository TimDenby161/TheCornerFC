"""Early form in the live Ability. See DESIGN.md. Written before any result was read.

    python scripts/environment.py production
    python experiments/live_breakouts/run.py extract   # once, read-only: .cache/live_breakouts.pickle
    python experiments/live_breakouts/run.py           # results.json, about a minute
    python experiments/live_breakouts/run.py now 161803 19170   # these players today, printed only"""
from bisect import bisect_left
from collections import Counter
from datetime import datetime, timedelta, timezone
from multiprocessing import get_context
from pathlib import Path
import hashlib
import importlib.util
import json
import pickle
import sys

import numpy as np
from sklearn.linear_model import LogisticRegression, Ridge

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parents[1]))
spec = importlib.util.spec_from_file_location('early', ROOT.parent / 'early_breakouts/run.py')
eb = importlib.util.module_from_spec(spec); sys.modules['early'] = eb; spec.loader.exec_module(eb)
from experiments.keeper_recent.evaluate import inputs_at, load  # noqa: E402
from thecornerfc import config  # noqa: E402

bo, pr, SAVED = eb.bo, eb.pr, ROOT.parents[1] / '.cache/live_breakouts.pickle'
NSTAT = len(eb.rp.STATS); FORM = list(range(7)) + list(range(eb.SIMPLE, eb.SIMPLE + NSTAT + 3)); PLAIN = [7, 8, eb.SIMPLE + NSTAT + 3] + list(range(eb.SIMPLE + NSTAT + 5, eb.SIMPLE + NSTAT + 13))
D = None


def extract():
    import psycopg
    with psycopg.connect(config.READ_ONLY_DATABASE_URL) as conn:
        conn.read_only = True; conn.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
        d = load(conn); d['stored'] = dict(conn.execute('select player_id, current_rank::float8 from players where current_rank is not null').fetchall())
    d['apps'] = pr.player_xg(d['apps']); d['norms'] = pr._norms(d['apps']); d['kicks'] = [d['fixtures'][r[0]][0] for r in d['apps']]
    SAVED.write_bytes(pickle.dumps(d, 5)); print(len(d['apps']), 'appearances', d['kicks'][-1])


def live(cut):
    """{player: current rank} as production would have shown it at a date."""
    season, _, given = inputs_at(D, cut, None); n = Counter(); done = Counter()
    for k, y, lg, _, _ in D['fixtures'].values():
        if lg in config.PLAYER_LEAGUES:
            n[y] += 1; done[y] += k < cut
    under = max(y for y in done if done[y]); full = max(n[under], n[under - 1]); marks = {under: pr.SPREAD_MINUTES * done[under] / full} if done[under] < full else {}
    rows = pr.season_model(**given, squad_absence=pr.SQUAD_ABSENCE, exact_role_pct=pr.EXACT_ROLE_PCT, match_spreads=pr.MATCH_SPREADS, keeper_share_markdown=False,
                           spread_marks=marks if pr.SPREAD_SCALED else None)
    top = max(r[1] for r in rows)
    return {p: r for p, y, r, _, _ in rows if y == top}


def one(job):
    cut, future = job
    m, x = eb.table(cut, future); at = live(cut); r = np.array([at.get(int(p), np.nan) for p in m[:, 0]]); k = ~np.isnan(r)
    return m[k], x[k], r[k]


def gather(cuts, future=True):
    with get_context('fork').Pool(3) as pool:
        got = pool.map(one, [(c, future) for c in cuts], chunksize=1)
    d = dict(zip(eb.KEYS, np.concatenate([g[0] for g in got]).T)); d['live'] = np.concatenate([g[2] for g in got])
    return d, np.concatenate([g[1] for g in got]), np.concatenate([np.full(len(g[0]), i) for i, g in enumerate(got)])


def features(d, x):
    r = (d['live'] - 70) / 10; plain = np.column_stack((r, r * r, x[:, PLAIN]))
    return plain, np.column_stack((plain, x[:, FORM]))


def main():
    global D
    if sys.argv[1:2] == ['extract']:
        return extract()
    raw = SAVED.read_bytes(); D = pickle.loads(raw); eb.W = w = eb.rp.with_norms(bo.World()); flat = eb.less_average
    d, x, at = gather(eb.DEV); k = ~np.isnan(d['target']); y = flat(d['target'][k] - d['live'][k], at[k]); c0, n0 = features(d, x)
    C, N = (Ridge(alpha=50.).fit(z[k], y) for z in (c0, n0)); part = lambda q, z: (lambda a: N.predict(a[1]) - C.predict(a[0]))(features(q, z))
    if sys.argv[1:2] == ['now']:
        cut = datetime.fromisoformat(w.data['extracted_at']); q, z, _ = gather([cut], False); s = part(q, z); s = s - s.mean(); new = q['live'] + s
        old = np.array([D['stored'].get(int(p), np.nan) for p in q['player']]); b = ~np.isnan(old); print('replay v stored: correlation', round(np.corrcoef(old[b], q['live'][b])[0, 1], 4), 'mean gap', round(float(np.mean(np.abs(old[b] - q['live'][b]))), 2), 'moves: sd', round(float(s.std()), 2), 'most', round(float(np.abs(s).max()), 1))
        names = n_names(); show = [int(v) for v in sys.argv[2:]] + [int(q['player'][i]) for i in np.argsort(-s)[:15]]
        for p in show:
            for i in np.where(q['player'] == p)[0]:
                full = features({'live': q['live']}, z); parts = N.coef_[full[0].shape[1]:] * (z[i, FORM] - z[:, FORM].mean(0)); best = np.argsort(-np.abs(parts))[:4]
                print(w.name.get(p), 'stored', old[i], 'replayed', q['live'][i], 'with form', round(float(new[i]), 1), 'place', int((q['live'] > q['live'][i]).sum() + 1), '->', int((new > new[i]).sum() + 1), 'of', len(new), [(names[j], round(float(parts[j]), 1)) for j in best])
        return
    t, tx, ta = gather(eb.TEST); q = ~np.isnan(t['target']); i = ta[q]; ty = flat(t['target'][q] - t['live'][q], i); tc, tn = features(t, tx); s = part(t, tx)
    old, new = ty ** 2, (ty - flat(s[q], i)) ** 2; ec, en = ((ty - flat(m.predict(z[q]), i)) ** 2 for m, z in ((C, tc), (N, tn)))
    stay = LogisticRegression(C=.1, max_iter=3000).fit(n0, k); weight = np.clip(1 / stay.predict_proba(tn[q])[:, 1], 1, 5); who, age, gap, mins = (t[v][q] for v in ('player', 'age', 'gap', 'minutes')); every = np.ones(len(ty), bool); g = gap >= bo.BREAKOUT
    front = tx[q][:, [len(tx[0]) - len(pr.OUTFIELD_GROUPS) + pr.OUTFIELD_GROUPS.index(v) for v in ('AM', 'W', 'ST')]].any(1)
    looks = {'all': every, 'breakouts': g, 'not breakouts': ~g, 'under 900 minutes': mins < 900, 'breakouts under 900 minutes': g & (mins < 900), '21 or under': age < 22, '22 to 25': (age >= 22) & (age < 26), '26 or over': age >= 26, 'attackers': front, 'attacking breakouts': front & g}
    out = {n: eb.compare(old, new, who, v) for n, v in looks.items()}; out['all, weighted for staying'] = eb.compare(old, new, who, every, weight); inner = eb.compare(ec, en, who, every)
    rise = t['target'] >= t['before'] + 10; finds = Counter()
    for c in range(len(eb.TEST)):
        e = np.where((ta == c) & (t['minutes'] < 900))[0]
        if len(e) >= 200:
            for n, v in (('live', t['live']), ('new', t['live'] + s)):
                finds[n] += int(rise[e[np.argsort(-(v[e] - t['before'][e]))[:50]]].sum())
            finds['picks'] += 50; finds['at_random'] += 50 * float(rise[e].mean())
    a = out['all']; clear = all(out[v]['ci95'][1] < 0 for v in ('all', 'breakouts', 'all, weighted for staying')) and inner['ci95'][1] < 0
    res = {'generated_at': datetime.now(timezone.utc).isoformat(), 'code_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(), 'input_sha256': hashlib.sha256(raw).hexdigest(), 'features_input_sha256': w.sha,
           'early_code_sha256': hashlib.sha256(Path(eb.__file__).read_bytes()).hexdigest(), 'model_source_sha256': hashlib.sha256(Path(pr.__file__).read_bytes()).hexdigest(), 'test': out, 'n_against_c': inner, 'early_finds': dict(finds),
           'summary': {'metric': 'mse', 'evaluation': 'backtest', 'unseen': 'partly', 'label': "The live Ability formula replayed 2024-08 to 2025-12, outfield players from 270 minutes into a season: next 350 days' rank evidence, squared error with each date's average out, early form's part added against live",
                       'n': a['n'], 'baseline': a['baseline'], 'after': a['after'], 'delta': a['after'] - a['baseline'], 'interval': a['ci95'], 'passes': bool(a['relative'] <= -.01 and clear)}}
    (ROOT / 'results.json').write_text(json.dumps(res, indent=1, allow_nan=False) + '\n'); print(json.dumps(res, indent=1))


def n_names():
    f = ['above his past', 'below his past', 'above his past, young', 'above his past, new level', 'young', 'new level', 'last eight', 'age', 'old'] + list(eb.rp.STATS) + ['starts', 'minutes', 'past minutes']
    return [f[j] for j in FORM]


if __name__ == '__main__':
    main()
