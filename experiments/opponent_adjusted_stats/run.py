"""Stats adjusted for the opponent's strength in Ability: production against three arms that
scale each appearance's achieved counts up (and conceded counts down) by how much stronger the
opponent was than the team's usual opposition. See DESIGN.md. Written before any result was read;
never edited after. Reads ../club_level_speed/inputs.json.gz (the read-only extract)."""
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from pathlib import Path
import gc
import gzip
import hashlib
import importlib.util
import json
import math
import sys

import numpy as np

ROOT = Path(__file__).parent
REPO = ROOT.parents[1]
sys.path.insert(0, str(REPO))
from thecornerfc.models import player_ratings as pr  # noqa: E402

_spec = importlib.util.spec_from_file_location('pcs_run', REPO / 'experiments/player_club_strength/run.py')
pcs = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pcs)        # its replay, unchanged: chronological, no look-ahead

INPUTS = REPO / 'experiments/club_level_speed/inputs.json.gz'
VAL_START, TEST_START = pcs.VAL_START, pcs.TEST_START
SEED, DRAWS = 20260927, 2000
MIN_GAIN = 0.005           # 0.5% of production's MSE on all test rows
# Columns of an extract appearance row: 8 leading fields, then pr.STATS[3:] in order
COL = {k: 8 + i for i, k in enumerate(pr.STATS[3:])}
ACHIEVED = ('goals', 'assists', 'shots_on', 'key_passes', 'tackles', 'interceptions', 'blocks',
            'duels_won', 'dribbles_won', 'saves')
CONCEDED = ('goals_conceded', 'dribbled_past')
ARMS = {'production': None, 'opp_k10': 0.10, 'opp_k25': 0.25, 'opp_k50': 0.50}
LO, HI = 0.5, 2.0
SCALE = 100.0              # rank points per unit of z
WINDOW = timedelta(days=365)
MIN_PRIOR = 10


def when(s):
    return datetime.fromisoformat(str(s))


def strength(fixtures):
    """{(fixture, team): z}: the opponent's rank before kickoff against the mean rank before
    kickoff of every opponent the team met in the 365 days before, over SCALE. Only earlier
    fixtures enter the mean; fewer than MIN_PRIOR of them gives no entry (unadjusted)."""
    seen = defaultdict(deque)     # team -> (kickoff, opponent rank) of earlier fixtures
    out = {}
    rows = sorted(fixtures, key=lambda f: (when(f[1]), f[0]))
    i = 0
    while i < len(rows):          # fixtures at the same kickoff don't see each other
        j = i
        t = when(rows[i][1])
        while j < len(rows) and when(rows[j][1]) == t:
            j += 1
        batch = rows[i:j]
        for f in batch:
            for team, opp_rank in ((f[4], f[10]), (f[5], f[8])):
                q = seen[team]
                while q and q[0][0] < t - WINDOW:
                    q.popleft()
                if len(q) >= MIN_PRIOR and opp_rank is not None:
                    out[(f[0], team)] = (opp_rank - sum(r for _, r in q) / len(q)) / SCALE
        for f in batch:
            for team, opp_rank in ((f[4], f[10]), (f[5], f[8])):
                if opp_rank is not None:
                    seen[team].append((t, opp_rank))
        i = j
    return out


def adjusted_apps(apps, z, k):
    """The appearance rows with achieved counts x f and conceded counts / f, f = exp(k z)
    clamped to LO..HI; rows with no z are left as they are."""
    out = []
    for a in apps:
        zz = z.get((a[0], a[1]))
        if zz is None:
            out.append(a)
            continue
        f = min(max(math.exp(k * zz), LO), HI)
        b = list(a)
        for s in ACHIEVED:
            if b[COL[s]] is not None:
                b[COL[s]] = b[COL[s]] * f
        for s in CONCEDED:
            if b[COL[s]] is not None:
                b[COL[s]] = b[COL[s]] / f
        out.append(b)
    return out


def week(date):
    return datetime.fromisoformat(date).strftime('%G-%V')


def interval(delta, clusters):
    totals = defaultdict(lambda: [0., 0])
    for d, c in zip(delta, clusters):
        totals[c][0] += float(d); totals[c][1] += 1
    a = np.asarray(list(totals.values()))
    rng = np.random.default_rng(SEED)
    draws = [(lambda s: s[0] / s[1])(a[rng.integers(0, len(a), len(a))].sum(axis=0)) for _ in range(DRAWS)]
    return {'clusters': len(a), 'ci95': np.quantile(draws, [.025, .975]).tolist()}


def features(rows, leagues):
    # As club_level_speed: opponent's current rating, home, age, age², minutes share, log window
    # minutes, position and league. No own-club term: the club enters only through Ability.
    c = np.array([r['controls'][3:9] + r['controls'][9:] for r in rows], dtype=float)
    lg = np.array([[int(r['league'] == x) for x in leagues] for r in rows], dtype=float)
    return np.column_stack((c, lg))


def fit(x, y, train, val, test):
    """Ridge on every row; penalty chosen on all validation rows."""
    best = None
    for alpha in (1., 100., 10000.):
        mean, sd = pcs.normalize_fit(x[train]); xx = pcs.design(x, mean, sd)
        w = pcs.ridge(xx[train], y[train], alpha)
        score = float(np.mean((xx[val] @ w - y[val]) ** 2))
        if best is None or score < best[0]:
            best = (score, alpha)
    dev = train | val
    mean, sd = pcs.normalize_fit(x[dev]); xx = pcs.design(x, mean, sd)
    w = pcs.ridge(xx[dev], y[dev], best[1])
    return best[0], (xx[test] @ w - y[test]) ** 2


def match_loss(rows, diffs, train, val, test):
    y = np.array([r['y'] for r in rows]); x = np.array(diffs, dtype=float)[:, None]
    best = None
    for alpha in (.0001, .001, .01, .1):
        mean, sd = pcs.normalize_fit(x[train]); xx = pcs.design(x, mean, sd)
        w = pcs.logistic(xx[train], y[train], alpha); p = pcs.probs(xx[val], w)
        score = float(-np.log(p[np.arange(val.sum()), y[val]]).mean())
        if best is None or score < best[0]:
            best = (score, alpha)
    dev = train | val
    mean, sd = pcs.normalize_fit(x[dev]); xx = pcs.design(x, mean, sd)
    w = pcs.logistic(xx[dev], y[dev], best[1]); p = pcs.probs(xx[test], w)
    return -np.log(p[np.arange(test.sum()), y[test]])


def main():
    encoded = gzip.decompress(INPUTS.read_bytes())
    data = json.loads(encoded)
    original = data['apps']
    z = strength(data['fixtures'])
    adjusted_share = sum((a[0], a[1]) in z for a in original) / len(original)
    zs = np.array(list(z.values()))
    ab, mdiff, rows, matches, keys, mkeys = {}, {}, None, None, None, None
    for arm, k in ARMS.items():
        data['apps'] = original if k is None else adjusted_apps(original, z, k)
        print('replaying', arm, k, flush=True)
        candidates, match_rows, _, _ = pcs.replay(data)
        arm_rows = [r for r in candidates if r['performance'] is not None]
        kk = [(r['player'], r['team'], r['date'], r['position']) for r in arm_rows]
        assert keys is None or kk == keys, 'arms must score the same rows'
        mk = [m['fixture'] for m in match_rows]
        assert mkeys is None or mk == mkeys, 'arms must score the same matches'
        keys, mkeys = kk, mk
        ab[arm] = np.array([r['values'][0] for r in arm_rows])
        mdiff[arm] = [float(np.mean([v[2][0] for v in m['home']]) - np.mean([v[2][0] for v in m['away']])) for m in match_rows]
        if rows is None:
            rows, matches = arm_rows, match_rows
        del candidates, match_rows, arm_rows; gc.collect()
    data['apps'] = original
    dates = np.array([r['date'] for r in rows])
    train, val, test = dates < VAL_START, (dates >= VAL_START) & (dates < TEST_START), dates >= TEST_START
    pos = np.array([r['position'] for r in rows])
    y = np.array([r['performance'] for r in rows])
    controls = features(rows, sorted({r['league'] for r in rows if r['date'] < VAL_START}))
    test_rows = [r for r, t in zip(rows, test) if t]
    weeks = np.array([week(r['date']) for r in test_rows])
    tpos = pos[test]
    groups = sorted(set(tpos.tolist()))
    out = {'generated_at': datetime.now(timezone.utc).isoformat(), 'environment': data.get('environment'),
           'data_extracted_at': data['extracted_at'], 'input_sha256': hashlib.sha256(encoded).hexdigest(),
           'code_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
           'replay_code_sha256': pcs.CODE_SHA256,
           'model_source_sha256': hashlib.sha256((REPO / 'thecornerfc/models/player_ratings.py').read_bytes()).hexdigest(),
           'arms': ARMS, 'clamp': [LO, HI], 'scale': SCALE, 'achieved': ACHIEVED, 'conceded': CONCEDED,
           'adjusted_share_of_appearances': adjusted_share,
           'z': {'n': int(len(zs)), 'mean': float(zs.mean()), 'sd': float(zs.std()),
                 'p05_p95': np.quantile(zs, [.05, .95]).tolist()},
           'n': {'train': int(train.sum()), 'validation': int(val.sum()), 'test': int(test.sum())}, 'players': {}}
    losses, val_scores = {}, {}
    for arm in ARMS:
        val_scores[arm], losses[arm] = fit(np.column_stack((controls, ab[arm])), y, train, val, test)
        out['players'][arm] = {'validation_mse': val_scores[arm], 'test_mse': float(losses[arm].mean())}
    for arm in list(ARMS)[1:]:
        d = losses[arm] - losses['production']
        o = out['players'][arm]
        o['delta'] = {'mean': float(d.mean()), 'relative': float(d.mean() / losses['production'].mean()),
                      **interval(d, weeks)}
        for g in groups:
            m = tpos == g
            o['delta_' + g] = {'n': int(m.sum()), 'relative': float(d[m].mean() / losses['production'][m].mean()),
                               **interval(d[m], weeks[m])}
        moved = ab[arm][test] - ab['production'][test]
        o['ability_shift'] = {g: {'mean': float(moved[tpos == g].mean()), 'mean_abs': float(np.abs(moved[tpos == g]).mean())}
                              for g in groups}
    chosen = min(list(ARMS)[1:], key=lambda a: val_scores[a])
    c = out['players'][chosen]
    passes = bool(c['delta']['relative'] <= -MIN_GAIN and c['delta']['ci95'][1] < 0)
    out['primary'] = {'chosen_on_validation': chosen, 'relative': c['delta']['relative'],
                      'ci95': c['delta']['ci95'], 'passes': passes}
    # Secondary, reported only: match result from the predicted XIs' mean Ability difference.
    md = np.array([m['date'] for m in matches])
    mtrain, mval, mtest = md < VAL_START, (md >= VAL_START) & (md < TEST_START), md >= TEST_START
    mweeks = [m['week'] for m, t in zip(matches, mtest) if t]
    mloss = {arm: match_loss(matches, mdiff[arm], mtrain, mval, mtest) for arm in ARMS}
    out['matches'] = {'test_n': int(mtest.sum()), **{arm: {'log_loss': float(mloss[arm].mean())} for arm in ARMS}}
    for arm in list(ARMS)[1:]:
        d = mloss[arm] - mloss['production']
        out['matches'][arm]['delta'] = {'mean': float(d.mean()), **interval(d, mweeks)}
    base, after = float(losses['production'].mean()), c['test_mse']
    out['summary'] = {
        'metric': 'mse', 'evaluation': 'backtest', 'unseen': 'partly',
        'label': f'Ability with each match\'s stats scaled by the opponent\'s strength against the team\'s usual '
                 f'opposition ({chosen}, chosen on validation) against production, next-match adjusted rating, '
                 f'all test rows from 2024-07-01',
        'n': int(test.sum()), 'baseline': base, 'after': after, 'delta': after - base,
        'interval': c['delta']['ci95'], 'passes': passes}
    (ROOT / 'results.json').write_text(json.dumps(out, indent=2, allow_nan=False) + '\n')
    print(json.dumps(out['summary'], indent=1))


if __name__ == '__main__':
    main()
