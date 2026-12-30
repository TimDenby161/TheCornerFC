"""Breakouts in the first weeks of a new season. See DESIGN.md. Written before any result was read.

    python experiments/new_season_breakouts/run.py smoke   # one date, counts only
    python experiments/new_season_breakouts/run.py         # results.json, a few minutes

Reads .cache/live_breakouts.pickle and club_level_speed's saved inputs."""
from datetime import datetime, timezone
from multiprocessing import get_context
from pathlib import Path
import hashlib
import importlib.util
import json
import sys

import numpy as np

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / 'breakouts_only'))
spec = importlib.util.spec_from_file_location('release', ROOT.parent / 'breakouts_only/release.py')
rl = importlib.util.module_from_spec(spec); sys.modules['release'] = rl; spec.loader.exec_module(rl)
lb, eb, bo, pr = rl.lb, rl.eb, rl.bo, rl.pr
YEARS = (2023, 2024, 2025)
CUTS = [datetime(y, m, d, tzinfo=timezone.utc) for y in YEARS for m, d in ((8, 15), (8, 25), (9, 5), (9, 15))]
KEYS = ('player', 'age', 'minutes', 'target', 'live', 'whole', 'fade')


def one(cut):
    """Each scored player's figures at a date: KEYS."""
    D, W = lb.D, eb.W; apps = D['apps'][:lb.bisect_left(D['kicks'], cut)]; kicks = {f: v[0] for f, v in D['fixtures'].items()}; season = max(a[8] for a in apps)
    now = {p: float(r) for p, r in lb.live(cut).items()}; born = [(i, v.date() if isinstance(v, datetime) else v) for i, v in D['born']]; mins = {}
    for a in apps:
        if a[8] == season and a[10] == 'FT' and a[9] in pr.config.MATCH_PLAYER_LEAGUES:
            mins[a[2]] = mins.get(a[2], 0) + (a[3] or 0)
    early = {p for p, m in mins.items() if 0 < m < pr.EARLY_FORM_MINUTES}; kept = [a for a in apps if not (a[8] == season and a[2] in early)]
    fit = pr.load_early_form(); rows = [(p, season, v, 0, None) for p, v in now.items()]
    after = lambda mv, g: {p: v for p, _, v, _, _ in pr.apply_early_form(mv, g, season, rows, {}, {})}
    base, groups = pr.early_form(apps, kicks, D['team_rank'], born, now, fit); held, hg = pr.early_form(kept, kicks, D['team_rank'], born, now, fit); g = {**hg, **groups}
    whole = {**base, **{p: v for p, v in held.items() if p in early}}; fade = {**base, **{p: v * (1 - mins[p] / pr.EARLY_FORM_MINUTES) for p, v in held.items() if p in early}}
    a, b, c = after(base, g), after(whole, g), after(fade, g); out = []
    for p in sorted(early & set(now) & set(W.born)):
        e = bo.blank(); n = [r for r in W.by.get(p, ()) if cut <= W.when[r[0]] < cut + bo.AHEAD]
        for r in n:
            bo.add(e, r, W.level)
        v = W.evidence(e) if e['sums']['minutes'] >= bo.MIN_NEXT else None
        if v:
            out.append([p, (cut - W.born[p]).days / 365.25, mins[p], v[0], a[p], b[p], c[p]])
    return np.array(out, float).reshape(-1, len(KEYS))


def main():
    w = rl.world()
    if sys.argv[1:] == ['smoke']:
        m = one(CUTS[5]); print('players', len(m), 'moved', int((m[:, 5] != m[:, 4]).sum()), 'missing', int(np.isnan(m).sum())); return
    with get_context('fork').Pool(3) as pool:
        got = pool.map(one, CUTS, chunksize=1)
    at = np.concatenate([np.full(len(g), i) for i, g in enumerate(got)]); d = dict(zip(KEYS, np.concatenate(got).T)); year = np.array([c.year for c in CUTS])[at]
    err = lambda k: eb.less_average(d['target'] - d[k], at) ** 2
    e = {k: err(k) for k in ('live', 'whole', 'fade')}; dev = {k: float(v[year == 2023].mean()) for k, v in e.items()}; arm = 'whole' if dev['whole'] <= dev['fade'] * 1.002 else 'fade'
    test = year > 2023; by = d['whole'] - d['live']; moved = np.abs(by) >= .05; one_date = {f'{c.date()}': test & (at == i) for i, c in enumerate(CUTS) if c.year > 2023}
    looks = {'all': test, 'moved': test & moved, 'moved, 2024': moved & (year == 2024), 'moved, 2025': moved & (year == 2025), 'moved, 21 or under': test & moved & (d['age'] < 22), 'moved up': test & (by >= .05), 'moved down': test & (by <= -.05), **{f'moved, {n}': v & moved for n, v in one_date.items()}}
    out = {n: eb.compare(e['live'], e[arm], d['player'], v) for n, v in looks.items() if v.sum() >= 30}; a, m = out['all'], out['moved']
    ok = a['ci95'][1] < 0 and m['ci95'][1] < 0 and all(out[f'moved, {y}']['delta'] < 0 for y in (2024, 2025))
    res = {'generated_at': datetime.now(timezone.utc).isoformat(), 'code_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(), 'input_sha256': hashlib.sha256(lb.SAVED.read_bytes()).hexdigest(), 'features_input_sha256': w.sha,
           'release_code_sha256': hashlib.sha256(Path(rl.__file__).read_bytes()).hexdigest(), 'model_source_sha256': hashlib.sha256(Path(pr.__file__).read_bytes()).hexdigest(), 'development_mse': dev, 'arm': arm, 'test': out,
           'summary': {'metric': 'mse', 'evaluation': 'backtest', 'unseen': 'partly', 'label': f"Outfield players with 1 to 269 minutes of a new season, August and September 2024 and 2025: next 350 days' rank evidence, squared error with each date's average out, last season's early form move kept ({arm}) against the live code",
                       'n': a['n'], 'baseline': a['baseline'], 'after': a['after'], 'delta': a['after'] - a['baseline'], 'interval': a['ci95'], 'passes': bool(ok)}}
    (ROOT / 'results.json').write_text(json.dumps(res, indent=1, allow_nan=False) + '\n'); print(json.dumps(res, indent=1))


if __name__ == '__main__':
    main()
