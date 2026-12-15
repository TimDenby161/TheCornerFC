"""Club-tied defenders with possession-adjusted defending and less weight on duels for
centre-backs, against production. See DESIGN.md. Written before any result was read; never
edited after. Reads ../club_level_speed/inputs.json.gz (the same read-only extract)."""
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
import gc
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
MIN_GAIN = 0.005           # 0.5% of production's MSE on the primary rows
GROUPS = ('CB', 'FB', 'WB', 'DM')
# Columns of an extract appearance row: 8 leading fields, then pr.STATS[3:] in order
COL = {k: 8 + i for i, k in enumerate(pr.STATS[3:])}
DEFENSIVE = ('tackles', 'interceptions', 'blocks', 'dribbled_past')
PASSING = ('passes', 'passes_accurate')
ARMS = {'production': None,
        'club40_padj_duels10': DEFENSIVE}
CLUB_TIED_40 = {'CB': .40, 'FB': .40, 'WB': .45, 'DM': .60, 'CM': .70}
CB_MIX = {'passing': .2963, 'ball_winning': .2346, 'duels': .10, 'solidity': .3691}
LO, HI = 0.5, 2.0
NAMED = {2935: 'Maguire', 22090: 'Saliba', 22224: 'Gabriel', 290: 'van Dijk', 67971: 'Guehi', 19354: 'Konsa'}


def team_passes(apps):
    """{(fixture, team): passes}, from the players' rows."""
    out = defaultdict(float)
    for a in apps:
        out[(a[0], a[1])] += a[COL['passes']] or 0
    return out


def adjusted_apps(apps, passes, stats):
    """The appearance rows with stats scaled: defensive ones by 0.5 / opponent's share of the
    match's passes, passing by 0.5 / own share, each factor clamped to LO..HI. A match with
    either side's passes missing or zero is left as it is."""
    sides = defaultdict(list)
    for (fid, team), n in passes.items():
        sides[fid].append((team, n))
    out = []
    for a in apps:
        s = sides[a[0]]
        own = next((n for t, n in s if t == a[1]), 0)
        opp = next((n for t, n in s if t != a[1]), 0)
        if len(s) != 2 or own <= 0 or opp <= 0:
            out.append(a)
            continue
        total = own + opp
        f_def = min(max(.5 / (opp / total), LO), HI)
        f_own = min(max(.5 / (own / total), LO), HI)
        b = list(a)
        for k in stats:
            if b[COL[k]] is not None:
                b[COL[k]] = b[COL[k]] * (f_own if k in PASSING else f_def)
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


def fit(x, y, train, val, test, sel):
    """Ridge on every row; penalty chosen on validation rows in sel (the primary groups)."""
    best = None
    for alpha in (1., 100., 10000.):
        mean, sd = pcs.normalize_fit(x[train]); xx = pcs.design(x, mean, sd)
        w = pcs.ridge(xx[train], y[train], alpha)
        v = val & sel
        score = float(np.mean((xx[v] @ w - y[v]) ** 2))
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
    passes = team_passes(original)
    ab, mdiff, rows, matches, keys, mkeys, named = {}, {}, None, None, None, None, {}
    position_stats = dict(pr.POSITION_STATS)
    cb_weights = dict(pr.WEIGHTS['CB'])
    for arm, stats in ARMS.items():
        data['apps'] = original if stats is None else adjusted_apps(original, passes, stats)
        pr.POSITION_STATS.clear(); pr.POSITION_STATS.update(position_stats if stats is None else {**position_stats, **CLUB_TIED_40})
        pr.WEIGHTS['CB'] = cb_weights if stats is None else pr._skill_weights(CB_MIX)
        print('replaying', arm, stats, flush=True)
        candidates, match_rows, _, _ = pcs.replay(data)
        latest = {}
        for r in candidates:
            if r['player'] in NAMED and (r['player'] not in latest or r['date'] >= latest[r['player']][0]):
                latest[r['player']] = (r['date'], r['values'][0])
        named[arm] = {NAMED[p]: {'date': d, 'ability': float(v)} for p, (d, v) in latest.items()}
        arm_rows = [r for r in candidates if r['performance'] is not None]
        k = [(r['player'], r['team'], r['date'], r['position']) for r in arm_rows]
        assert keys is None or k == keys, 'arms must score the same rows'
        mk = [m['fixture'] for m in match_rows]
        assert mkeys is None or mk == mkeys, 'arms must score the same matches'
        keys, mkeys = k, mk
        ab[arm] = np.array([r['values'][0] for r in arm_rows])
        mdiff[arm] = [float(np.mean([v[2][0] for v in m['home']]) - np.mean([v[2][0] for v in m['away']])) for m in match_rows]
        if rows is None:
            rows, matches = arm_rows, match_rows
        del candidates, match_rows, arm_rows; gc.collect()
    data['apps'] = original
    pr.POSITION_STATS.clear(); pr.POSITION_STATS.update(position_stats)
    pr.WEIGHTS['CB'] = cb_weights
    dates = np.array([r['date'] for r in rows])
    train, val, test = dates < VAL_START, (dates >= VAL_START) & (dates < TEST_START), dates >= TEST_START
    pos = np.array([r['position'] for r in rows])
    sel = np.isin(pos, GROUPS)
    y = np.array([r['performance'] for r in rows])
    controls = features(rows, sorted({r['league'] for r in rows if r['date'] < VAL_START}))
    test_rows = [r for r, t in zip(rows, test) if t]
    weeks = np.array([week(r['date']) for r in test_rows])
    tsel, tpos = sel[test], pos[test]
    out = {'generated_at': datetime.now(timezone.utc).isoformat(), 'environment': data.get('environment'),
           'data_extracted_at': data['extracted_at'], 'input_sha256': hashlib.sha256(encoded).hexdigest(),
           'code_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
           'replay_code_sha256': pcs.CODE_SHA256,
           'model_source_sha256': hashlib.sha256((REPO / 'thecornerfc/models/player_ratings.py').read_bytes()).hexdigest(),
           'arms': {arm: None if s is None else list(s) for arm, s in ARMS.items()}, 'clamp': [LO, HI], 'position_stats': CLUB_TIED_40, 'cb_mix': CB_MIX,
           'n': {'train': int(train.sum()), 'validation': int(val.sum()), 'test': int(test.sum()),
                 'test_primary': int(tsel.sum())}, 'named_latest_ability': named, 'players': {}}
    losses, val_scores = {}, {}
    for arm in ARMS:
        val_scores[arm], losses[arm] = fit(np.column_stack((controls, ab[arm])), y, train, val, test, sel)
        out['players'][arm] = {'validation_mse_primary': val_scores[arm],
                               'test_mse_primary': float(losses[arm][tsel].mean()), 'test_mse_all': float(losses[arm].mean())}
    for arm in list(ARMS)[1:]:
        d = losses[arm] - losses['production']
        o = out['players'][arm]
        o['delta_all'] = {'mean': float(d.mean()), **interval(d, weeks)}
        o['delta_primary'] = {'mean': float(d[tsel].mean()), 'relative': float(d[tsel].mean() / losses['production'][tsel].mean()),
                            **interval(d[tsel], weeks[tsel])}
        for g in GROUPS:
            m = tpos == g
            o['delta_' + g] = {'n': int(m.sum()), 'relative': float(d[m].mean() / losses['production'][m].mean()),
                               **interval(d[m], weeks[m])}
        moved = ab[arm][test] - ab['production'][test]
        o['ability_shift'] = {g: {'mean': float(moved[tpos == g].mean()), 'mean_abs': float(np.abs(moved[tpos == g]).mean())}
                              for g in GROUPS}
    chosen = min(list(ARMS)[1:], key=lambda a: val_scores[a])
    c = out['players'][chosen]
    out['primary'] = {'chosen_on_validation': chosen, 'primary_relative': c['delta_primary']['relative'],
                      'primary_ci95': c['delta_primary']['ci95'], 'all_mean': c['delta_all']['mean'],
                      'passes': bool(c['delta_primary']['relative'] <= -MIN_GAIN and c['delta_primary']['ci95'][1] < 0
                                     and c['delta_all']['mean'] <= 0)}
    # Secondary, reported only: match result from the predicted XIs' mean Ability difference.
    md = np.array([m['date'] for m in matches])
    mtrain, mval, mtest = md < VAL_START, (md >= VAL_START) & (md < TEST_START), md >= TEST_START
    mweeks = [m['week'] for m, t in zip(matches, mtest) if t]
    mloss = {arm: match_loss(matches, mdiff[arm], mtrain, mval, mtest) for arm in ARMS}
    out['matches'] = {'test_n': int(mtest.sum()), **{arm: {'log_loss': float(mloss[arm].mean())} for arm in ARMS}}
    for arm in list(ARMS)[1:]:
        d = mloss[arm] - mloss['production']
        out['matches'][arm]['delta'] = {'mean': float(d.mean()), **interval(d, mweeks)}
    (ROOT / 'results.json').write_text(json.dumps(out, indent=2, allow_nan=False) + '\n')
    print(json.dumps(out['primary'], indent=1))


if __name__ == '__main__':
    main()
