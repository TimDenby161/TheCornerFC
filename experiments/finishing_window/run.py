"""Does a longer window than the last 20 appearances make the finishing score a better guide to who
scores next? See DESIGN.md. Written before any result was read; never edited after. Reads
../club_level_speed/inputs.json.gz (a read-only production extract)."""
import bisect
import gzip
import hashlib
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
from scipy.stats import rankdata

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parents[1]
sys.path.insert(0, str(REPO))
from thecornerfc.models import player_ratings as pr  # noqa: E402
from thecornerfc.models.positions import group as role_group  # noqa: E402

INPUTS = REPO / 'experiments/club_level_speed/inputs.json.gz'
COL = {k: 8 + i for i, k in enumerate(pr.STATS[3:])}
ARMS = {'last20': (20, 540, None), 'last40': (40, 900, None), 'last60': (60, 1100, None),
        'half20': (100, 1100, 20), 'half30': (100, 1100, 30)}
DEV = ('2022-01-01', '2022-07-01', '2023-01-01', '2023-07-01', '2024-01-01')
TEST = ('2024-07-01', '2025-01-01', '2025-07-01', '2026-01-01')
GROUPS = ('ST', 'W', 'AM')
MINUTES, NEXT_APPS, NEXT_DAYS, TOP = 900, 20, 365, 20
SEED, DRAWS = 20260927, 1000


def appearances(data):
    """{player: ([date], [(minutes, goals, shots on target, pxg, role)])} in date order."""
    fx = {f[0]: f for f in data['fixtures']}
    son = defaultdict(float)
    for a in data['apps']:
        son[(a[0], a[1])] += a[COL['shots_on']] or 0
    by = defaultdict(list)
    for a in data['apps']:
        f = fx[a[0]]
        own = f[13] if a[1] == f[4] else f[12]
        n, team = a[COL['shots_on']] or 0, son[(a[0], a[1])]
        x = pr.GOALS_PER_SHOT_ON * n if own is None else pr.XG_SCALE * own * n / team if team else 0.
        by[a[2]].append((f[1][:10], a[3], a[COL['goals']] or 0, n, x, a[6]))
    out = {}
    for p, rows in by.items():
        rows.sort(key=lambda r: r[0])
        out[p] = ([r[0] for r in rows], [r[1:] for r in rows])
    return out


def back(day, days):
    return (datetime.fromisoformat(day) + timedelta(days=days)).date().isoformat()


def figure(rows, half):
    """(minutes, finishing per 90) over rows, newest last."""
    w = np.ones(len(rows)) if half is None else .5 ** (np.arange(len(rows))[::-1] / half)
    m, g, n, x = w @ np.array([r[:4] for r in rows], float)
    return m, (x + (g - x) * n / (n + pr.FINISHING_K)) * 90 / m


def rows_at(players, day):
    out = []
    for p, (dates, rows) in players.items():
        i = bisect.bisect_left(dates, day)
        past = [k for k in range(max(0, i - 20), i) if dates[k] >= back(day, -540)]
        ahead = [k for k in range(i, min(len(rows), i + NEXT_APPS)) if dates[k] < back(day, NEXT_DAYS)]
        if sum(rows[k][0] for k in past) < MINUTES or sum(rows[k][0] for k in ahead) < MINUTES:
            continue
        roles = Counter(rows[k][4] for k in past if rows[k][4])
        g = role_group(roles.most_common(1)[0][0]) if roles else None
        if g not in GROUPS:
            continue
        r = {'player': p, 'group': g, 'goals': sum(rows[k][1] for k in ahead) * 90 / sum(rows[k][0] for k in ahead)}
        for arm, (apps, days, half) in ARMS.items():
            r[arm] = figure([rows[k] for k in range(max(0, i - apps), i) if dates[k] >= back(day, -days)], half)
        out.append(r)
    base = np.array([r['last20'][1] for r in out])
    mean, sd = base.mean(), base.std()
    for r in out:
        for arm in ARMS:
            m, f = r[arm]
            r[arm] = ((f - mean) / sd * m + pr.MINUTES_PRIOR * pr.SHRINK_MINUTES) / (m + pr.SHRINK_MINUTES)
    return out


def spearman(a, b):
    return float(np.corrcoef(rankdata(a), rankdata(b))[0, 1])


def arrays(cuts, keep=lambda r: True):
    out = []
    for rows in cuts:
        rows = [r for r in rows if keep(r)]
        out.append((np.array([r['player'] for r in rows]), np.array([r['goals'] for r in rows]),
                    {a: np.array([r[a] for r in rows]) for a in ARMS}))
    return out


def summary(arr):
    return {a: {'spearman': float(np.mean([spearman(s[a], y) for _, y, s in arr])),
                'top20_next_goals_per90': float(np.mean([y[np.argsort(-s[a], kind='stable')[:TOP]].mean() for _, y, s in arr]))}
            for a in ARMS}


def interval(arr, arm):
    ids = np.unique(np.concatenate([p for p, _, _ in arr]))
    at = [np.searchsorted(ids, p) for p, _, _ in arr]
    rng, draws = np.random.default_rng(SEED), []
    for _ in range(DRAWS):
        times = np.bincount(rng.integers(0, len(ids), len(ids)), minlength=len(ids))
        d = []
        for (p, y, s), i in zip(arr, at):
            k = np.repeat(np.arange(len(p)), times[i])
            d.append(spearman(s[arm][k], y[k]) - spearman(s['last20'][k], y[k]))
        draws.append(np.mean(d))
    return np.quantile(draws, [.025, .975]).tolist()


def main():
    encoded = gzip.decompress(INPUTS.read_bytes())
    data = json.loads(encoded)
    players = appearances(data)
    dev, test = ([rows_at(players, d) for d in days] for days in (DEV, TEST))
    d, t = arrays(dev), arrays(test)
    out = {'generated_at': datetime.now(timezone.utc).isoformat(), 'environment': data['environment'],
           'data_extracted_at': data['extracted_at'], 'input_sha256': hashlib.sha256(encoded).hexdigest(),
           'code_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
           'model_source_sha256': hashlib.sha256(Path(pr.__file__).read_bytes()).hexdigest(),
           'n': {'development': sum(map(len, dev)), 'test': sum(map(len, test)),
                 'test_players': len({r['player'] for rows in test for r in rows})},
           'development': summary(d), 'test': summary(t),
           'test_strikers': summary(arrays(test, lambda r: r['group'] == 'ST'))}
    chosen = max(list(ARMS)[1:], key=lambda a: out['development'][a]['spearman'])
    delta = out['test'][chosen]['spearman'] - out['test']['last20']['spearman']
    top = out['test'][chosen]['top20_next_goals_per90'] - out['test']['last20']['top20_next_goals_per90']
    ci = interval(t, chosen)
    out['primary'] = {'chosen_on_development': chosen, 'delta_spearman': delta, 'ci95': ci,
                      'delta_top20_goals_per90': top, 'passes': bool(ci[0] > 0 and top >= 0)}
    (ROOT / 'results.json').write_text(json.dumps(out, indent=1) + '\n')
    print(json.dumps({k: out[k] for k in ('n', 'development', 'test', 'test_strikers', 'primary')}, indent=1))


if __name__ == '__main__':
    main()
