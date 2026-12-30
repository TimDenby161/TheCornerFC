"""Writes thecornerfc/models/early_form.json from the tested fit, and checks the live code against the test.

    python experiments/breakouts_only/release.py write   # the file, and its hash for EARLY_FORM_SHA
    python experiments/breakouts_only/release.py check    # the live code's moves today and at past dates

The weights are run.py's forward fit (September 2022 to July 2023), exactly as tested. Written after
run.py's result; it decides nothing. The live code also keeps every rank at or under the best its line
already had (the owner's limits, MC-0108 and MC-0120), which the test did not: `check` scores that too."""
from datetime import datetime
from pathlib import Path
import hashlib
import importlib.util
import json
import pickle
import sys

import numpy as np
from sklearn.linear_model import Ridge

ROOT = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('breakouts_only', ROOT / 'run.py')
b = importlib.util.module_from_spec(spec); sys.modules['breakouts_only'] = b; spec.loader.exec_module(b)
lb, eb, bo, pr = b.lb, b.eb, b.bo, b.pr
FORM = ['above', 'below', 'above_young', 'above_new_level', 'young', 'new_level', 'last_eight'] + ['stat_' + k for k in eb.rp.STATS] + ['starts', 'minutes', 'past_minutes']
PLAIN = ['live', 'live_squared', 'age', 'old', 'club'] + ['group_' + g for g in pr.OUTFIELD_GROUPS]


def world():
    raw = lb.SAVED.read_bytes(); lb.D = pickle.loads(raw); eb.W = eb.rp.with_norms(bo.World()); return eb.W


def write():
    w = world(); d, x, at = lb.gather(eb.DEV); k = ~np.isnan(d['target']); y = eb.less_average(d['target'][k] - d['live'][k], at[k]); c, n = lb.features(d, x)
    C, N = (Ridge(alpha=50.).fit(z[k], y) for z in (c, n)); mean = (N.predict(n[k]) - C.predict(c[k])).mean(); p = len(PLAIN)
    assert c.shape[1] == p and n.shape[1] == p + len(FORM)
    weights = dict(zip(PLAIN + FORM, [*(N.coef_[:p] - C.coef_), *N.coef_[p:]]))
    out = {'source': 'experiments/breakouts_only (MC-0138), forward fit', 'start': float(N.intercept_ - C.intercept_ - mean), 'weights': {a: float(v) for a, v in weights.items()}, 'age_slope': w.slope.tolist(),
           'norms': {g: {a: [m, s if np.isfinite(s) else 1e12] for a, (m, s) in v.items()} for g, v in w.norms.items()}, 'all_norms': {g: {a: list(v) for a, v in m.items()} for g, m in w.all_norms.items() if g in pr.OUTFIELD_GROUPS},
           'percentiles': {g: [round(float(v), 4) for v in np.quantile(r, np.linspace(0, 1, 1001))] for g, r in w.ref.items() if g in pr.OUTFIELD_GROUPS}}
    text = json.dumps(out, separators=(',', ':'), allow_nan=False) + '\n'; pr.EARLY_FORM_FILE.write_text(text); print(len(text), 'bytes', hashlib.sha256(text.encode()).hexdigest())


def one(cut):
    """The live code's and the test's moves at a date."""
    m, x, r = lb.one((cut, False)); q = dict(zip(eb.KEYS, m.T)); q['live'] = r; fit = json.loads(pr.EARLY_FORM_FILE.read_text()); now = {int(p): float(v) for p, v in zip(q['player'], r)}
    c, n = lb.features(q, x); p = len(PLAIN); w = np.array([fit['weights'][a] for a in PLAIN + FORM]); tested = b.GATES['ramp'](q['gap']) * (fit['start'] + n @ w); assert n.shape[1] == len(w) and c.shape[1] == p
    apps = lb.D['apps'][:lb.bisect_left(lb.D['kicks'], cut)]; kicks = {f: v[0] for f, v in lb.D['fixtures'].items()}; season = max(a[8] for a in apps); born = [(i, v.date() if isinstance(v, datetime) else v) for i, v in lb.D['born']]
    moves, groups = pr.early_form(apps, kicks, lb.D['team_rank'], born, now, fit); rows = pr.apply_early_form(moves, groups, season, [(i, season, v, 0, None) for i, v in now.items()], {}, {})
    after = {i: v for i, _, v, _, _ in rows}; ids = [int(i) for i in q['player']]
    return np.array([[moves.get(i, 0.) for i in ids], tested, [after[i] - now[i] for i in ids]])


def check():
    w = world(); today = datetime.fromisoformat(w.data['extracted_at'])
    from multiprocessing import get_context
    with get_context('fork').Pool(3) as pool:
        got = pool.map(one, [today] + eb.TEST, chunksize=1)
    m = got[0]; print('today: players', m.shape[1], 'live code v test, most apart', round(float(np.abs(m[0] - m[1]).max()), 3), 'mean apart', round(float(np.abs(m[0] - m[1]).mean()), 4), 'over 0.25 apart', int((np.abs(m[0] - m[1]) > .25).sum()), 'held by a limit', int((np.abs(m[2] - m[0]) > .1).sum()))
    t, x, at = lb.gather(eb.TEST); s = np.concatenate([g[2] for g in got[1:]]); assert len(s) == len(at); k = ~np.isnan(t['target']); y = eb.less_average(t['target'][k] - t['live'][k], at[k])
    hot = t['gap'][k] >= bo.BREAKOUT; old, new = y ** 2, (y - eb.less_average(s[k], at[k])) ** 2
    for n, v in (('all', np.ones(len(y), bool)), ('breakouts', hot), ('not breakouts', ~hot), ('breakouts, 21 or under', hot & (t['age'][k] < 22))):
        print(n, json.dumps(eb.compare(old, new, t['player'][k], v)))


if __name__ == '__main__':
    {'write': write, 'check': check}[sys.argv[1]]()
