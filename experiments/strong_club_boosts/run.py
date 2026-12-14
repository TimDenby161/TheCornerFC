"""Strong-club boosts in player Ability: production against two ways of stopping them stacking.
See DESIGN.md. Written and committed before any result was read; never edited after.
Reads ../club_level_speed/inputs.json.gz (the same read-only extract)."""
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
import gzip
import hashlib
import importlib.util
import json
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
MIN_GAIN = 0.005           # 0.5% of production's MSE on the rows the change moves
MOVED = 1.0                # a row is "moved" when the chosen arm's Ability differs by this much


def _top(club):
    return 1 + (pr.TOP_STATS - 1) * min(max((club - pr.TOP_STATS_FROM) / (pr.TOP_STATS_FULL - pr.TOP_STATS_FROM), 0.), 1.)


def outfield(pct, club, pos, arm):
    top = _top(club)
    base = pr.OUT_STATS_WEIGHT * (pct - 50)
    elite = pr.ELITE_WEIGHT * max(0., pct - pr.ELITE_FROM)
    if arm == 'production':
        stats = top * base + elite
    elif arm == 'elite_fades':          # the elite bonus fades out as the strong-club multiplier comes in
        stats = top * base + (2 - top) * elite
    elif arm == 'multiplier_down_only':  # the strong-club multiplier only pulls below-average stats down
        stats = (top if pct < 50 else 1) * base + elite
    r = (100 * min(club / pr.CLUB_RANK_MAX, 1) - pr.OUT_CLUB_OFFSET + pr.POSITION_STATS.get(pos, 1.0) * stats
         + pr.POSITION_OFFSET.get(pos, 0))
    return pr.soft_ceiling(r)


ARMS = ('production', 'elite_fades', 'multiplier_down_only')


def ability(pct, club, pos, arm):
    return pr.keeper_rank(pct, club) if pos == 'GK' else outfield(pct, club, pos, arm)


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
    print('replaying', flush=True)
    candidates, matches, _, _ = pcs.replay(data)
    rows = [r for r in candidates if r['performance'] is not None]
    # The replay's own Ability must be production's formula, or the recomputation is wrong.
    assert all(abs(ability(r['values'][1], r['club'], r['position'], 'production') - r['values'][0]) < 1e-9 for r in rows)
    ab = {arm: np.array([ability(r['values'][1], r['club'], r['position'], arm) for r in rows]) for arm in ARMS}
    dates = np.array([r['date'] for r in rows])
    train, val, test = dates < VAL_START, (dates >= VAL_START) & (dates < TEST_START), dates >= TEST_START
    y = np.array([r['performance'] for r in rows])
    controls = features(rows, sorted({r['league'] for r in rows if r['date'] < VAL_START}))
    test_rows = [r for r, t in zip(rows, test) if t]
    weeks = [week(r['date']) for r in test_rows]
    out = {'generated_at': datetime.now(timezone.utc).isoformat(), 'environment': data.get('environment'),
           'data_extracted_at': data['extracted_at'], 'input_sha256': hashlib.sha256(encoded).hexdigest(),
           'code_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
           'replay_code_sha256': pcs.CODE_SHA256,
           'model_source_sha256': hashlib.sha256((REPO / 'thecornerfc/models/player_ratings.py').read_bytes()).hexdigest(),
           'n': {'train': int(train.sum()), 'validation': int(val.sum()), 'test': int(test.sum())}, 'players': {}}
    losses, val_scores = {}, {}
    for arm in ARMS:
        val_scores[arm], losses[arm] = fit(np.column_stack((controls, ab[arm])), y, train, val, test)
        out['players'][arm] = {'validation_mse': val_scores[arm], 'test_mse': float(losses[arm].mean())}
    for arm in ARMS[1:]:
        d = losses[arm] - losses['production']
        moved = np.abs(ab[arm][test] - ab['production'][test]) >= MOVED
        out['players'][arm].update({
            'delta_all': {'mean': float(d.mean()), **interval(d, weeks)},
            'moved_n': int(moved.sum()),
            'delta_moved': {'mean': float(d[moved].mean()), 'relative': float(d[moved].mean() / losses['production'][moved].mean()),
                            **interval(d[moved], [w for w, b in zip(weeks, moved) if b])}})
    chosen = min(ARMS[1:], key=lambda a: val_scores[a])
    c = out['players'][chosen]
    out['primary'] = {'chosen_on_validation': chosen,
                      'moved_relative': c['delta_moved']['relative'], 'moved_ci95': c['delta_moved']['ci95'],
                      'all_mean': c['delta_all']['mean'],
                      'passes': bool(c['delta_moved']['relative'] <= -MIN_GAIN and c['delta_moved']['ci95'][1] < 0
                                     and c['delta_all']['mean'] <= 0)}
    # Descriptive: how far each arm moves Ability, by club strength, on test rows (outfield only).
    clubs = np.array([r['club'] for r in test_rows]); out_mask = np.array([r['position'] != 'GK' for r in test_rows])
    out['shift'] = {}
    for arm in ARMS[1:]:
        diff = ab[arm][test] - ab['production'][test]
        out['shift'][arm] = {band: {'n': int(m.sum()), 'mean': float(diff[m].mean()), 'min': float(diff[m].min())}
                             for band, m in (('club_below_950', out_mask & (clubs < 950)),
                                             ('club_950_1080', out_mask & (clubs >= 950) & (clubs < 1080)),
                                             ('club_1080_up', out_mask & (clubs >= 1080))) if m.any()}
    # Secondary, reported only: match result from the predicted XIs' mean Ability difference.
    md = np.array([m['date'] for m in matches])
    mtrain, mval, mtest = md < VAL_START, (md >= VAL_START) & (md < TEST_START), md >= TEST_START
    mweeks = [m['week'] for m, t in zip(matches, mtest) if t]
    side = lambda xi, arm: np.mean([ability(v[1], club, pos, arm) for pos, club, v in xi])
    mloss = {arm: match_loss(matches, [side(m['home'], arm) - side(m['away'], arm) for m in matches], mtrain, mval, mtest)
             for arm in ARMS}
    out['matches'] = {'test_n': int(mtest.sum()), **{arm: {'log_loss': float(mloss[arm].mean())} for arm in ARMS}}
    for arm in ARMS[1:]:
        d = mloss[arm] - mloss['production']
        out['matches'][arm]['delta'] = {'mean': float(d.mean()), **interval(d, mweeks)}
    (ROOT / 'results.json').write_text(json.dumps(out, indent=2, allow_nan=False) + '\n')
    print(json.dumps(out['primary'], indent=1))


if __name__ == '__main__':
    main()
