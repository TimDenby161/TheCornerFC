"""Early form in Ability, for breakouts only. See DESIGN.md. Written before any result was read.

    python experiments/breakouts_only/run.py              # results.json, about a minute
    python experiments/breakouts_only/run.py now 161803   # today's moves, printed only

Reads .cache/live_breakouts.pickle (`../live_breakouts/run.py extract`)."""
from datetime import datetime, timezone
from pathlib import Path
import hashlib
import importlib.util
import json
import pickle
import sys

import numpy as np
from sklearn.linear_model import Ridge

ROOT = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('live_breakouts', ROOT.parent / 'live_breakouts/run.py')
lb = importlib.util.module_from_spec(spec); sys.modules['live_breakouts'] = lb; spec.loader.exec_module(lb)
eb, bo, pr = lb.eb, lb.bo, lb.pr
GATES = {'step': lambda g: (g >= bo.BREAKOUT).astype(float), 'ramp': lambda g: np.clip((g - 2.5) / 5, 0, 1)}


def fitted(d, x, at, keep):
    """Early form's part, from the kept rows with a target; on average nothing over those rows."""
    k = keep & ~np.isnan(d['target']); y = eb.less_average(d['target'][k] - d['live'][k], at[k]); c, n = lb.features(d, x)
    C, N = (Ridge(alpha=50.).fit(z[k], y) for z in (c, n)); raw = lambda q, z: (lambda a: N.predict(a[1]) - C.predict(a[0]))(lb.features(q, z)); mean = raw(d, x)[k].mean()
    return lambda q, z: raw(q, z) - mean


def score(part, gate, d, x, at):
    k = ~np.isnan(d['target']); i = at[k]; y = eb.less_average(d['target'][k] - d['live'][k], i); s = GATES[gate](d['gap'][k]) * part(d, x)[k]
    old, new = y ** 2, (y - eb.less_average(s, i)) ** 2; who, age, g, mins = (d[v][k] for v in ('player', 'age', 'gap', 'minutes')); hot = g >= bo.BREAKOUT
    front = x[k][:, [x.shape[1] - len(pr.OUTFIELD_GROUPS) + pr.OUTFIELD_GROUPS.index(v) for v in ('AM', 'W', 'ST')]].any(1)
    looks = {'all': np.ones(len(y), bool), 'breakouts': hot, 'not breakouts': ~hot, 'breakouts under 900 minutes': hot & (mins < 900), 'breakouts, 21 or under': hot & (age < 22),
             'breakouts, 22 to 25': hot & (age >= 22) & (age < 26), 'breakouts, 26 or over': hot & (age >= 26), 'attacking breakouts': hot & front}
    return {n: eb.compare(old, new, who, v) for n, v in looks.items()}


def main():
    raw = lb.SAVED.read_bytes(); lb.D = pickle.loads(raw); eb.W = w = eb.rp.with_norms(bo.World()); d, x, at = lb.gather(eb.DEV); every = np.ones(len(at), bool)
    k = ~np.isnan(d['target']); y = eb.less_average(d['target'][k] - d['live'][k], at[k]); block = at // 2; s = np.zeros(len(at))
    for b in np.unique(block):
        s[block == b] = fitted(d, x, at, block != b)(d, x)[block == b]
    dev = {n: float(np.mean((y - eb.less_average((g(d['gap']) * s)[k], at[k])) ** 2)) for n, g in GATES.items()}; dev['live'] = float(np.mean(y ** 2)); gate = 'ramp' if dev['ramp'] <= dev['step'] * 1.002 else 'step'
    forward = fitted(d, x, at, every)
    if sys.argv[1:2] == ['now']:
        q, z, _ = lb.gather([datetime.fromisoformat(w.data['extracted_at'])], False); m = GATES[gate](q['gap']) * forward(q, z); new = q['live'] + m
        print(gate, 'moved', int((np.abs(m) >= .05).sum()), 'of', len(m), 'up', int((m >= .05).sum()), 'by 2+', int((np.abs(m) >= 2).sum()), 'most', round(float(np.abs(m).max()), 1), 'mean', round(float(m.mean()), 2))
        for i in [i for p in sys.argv[2:] for i in np.where(q['player'] == int(p))[0]] + list(np.argsort(-m)[:20]) + list(np.argsort(m)[:8]):
            print(w.name.get(int(q['player'][i])), w.team.get(w.by[int(q['player'][i])][-1][1]), 'age', round(q['age'][i], 1), 'live', q['live'][i], '->', round(float(new[i]), 1), 'above his past', round(q['gap'][i], 1))
        return
    t, tx, ta = lb.gather(eb.TEST); out = {'forward': score(forward, gate, t, tx, ta), 'backward': score(fitted(t, tx, ta, np.ones(len(ta), bool)), gate, d, x, at)}
    ok = all(v[g]['ci95'][1] < 0 for v in out.values() for g in ('all', 'breakouts')) and all(v['not breakouts']['relative'] <= .005 for v in out.values()) and out['forward']['all']['relative'] <= -.01; a = out['forward']['all']
    res = {'generated_at': datetime.now(timezone.utc).isoformat(), 'code_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(), 'input_sha256': hashlib.sha256(raw).hexdigest(), 'features_input_sha256': w.sha,
           'live_code_sha256': hashlib.sha256(Path(lb.__file__).read_bytes()).hexdigest(), 'model_source_sha256': hashlib.sha256(Path(pr.__file__).read_bytes()).hexdigest(), 'development_mse': dev, 'gate': gate, 'tests': out,
           'summary': {'metric': 'mse', 'evaluation': 'backtest', 'unseen': 'partly', 'label': f"The live Ability formula replayed 2024-08 to 2025-12, outfield players from 270 minutes into a season: next 350 days' rank evidence, squared error with each date's average out, early form's part for breakouts only ({gate}) against live",
                       'n': a['n'], 'baseline': a['baseline'], 'after': a['after'], 'delta': a['after'] - a['baseline'], 'interval': a['ci95'], 'passes': bool(ok)}}
    (ROOT / 'results.json').write_text(json.dumps(res, indent=1, allow_nan=False) + '\n'); print(json.dumps(res, indent=1))


if __name__ == '__main__':
    main()
