"""Fantasy: easing a player back in after an injury (DESIGN.md). Read-only on the frozen v1 inputs;
writes results.json. Run from the repository root:
    python experiments/fantasy_return_ramp/run.py
"""
from bisect import bisect_left
from collections import defaultdict
from datetime import datetime
import gzip
import json
import math
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'experiments' / 'fantasy_v1'))
from thecornerfc.fantasy_games import fantasy as fm          # noqa: E402
import run as v1                                             # noqa: E402

HERE = Path(__file__).parent
INPUTS = ROOT / '.cache' / 'fantasy_v1_inputs.json.gz'
PARAMS = ROOT / 'thecornerfc' / 'fantasy_games' / 'fantasy_params_v1_7.json'
TRAIN, VAL, TEST = (datetime.fromisoformat(t) for t in
                    ('2021-07-01T00:00:00+00:00', '2023-07-01T00:00:00+00:00', '2024-07-01T00:00:00+00:00'))
COHORT, DIAGNOSTIC, LOOKBACK = (1, 2, 3), (4, 5, 6), 12
KIWI = {1: 0.47, 2: 0.78, 3: 0.90}
SEED, DRAWS, EPS = 20261214, 2000, 1e-6


def split_of(k):
    return None if k < TRAIN else 'train' if k < VAL else 'validation' if k < TEST else 'test'


def return_index(d):
    """(fixture, player) -> k, by DESIGN.md's rule, for every player-fixture that has one (k <= 6)."""
    fixtures = sorted((v1.ts(f[3]), f[0], f[5], f[6]) for f in d['fixtures'] if f[4] in v1.FINISHED)
    team_matches = defaultdict(list)
    for kickoff, fid, home, away in fixtures:
        team_matches[home].append((kickoff, fid))
        team_matches[away].append((kickoff, fid))
    listed = {(fid, pid): kind for fid, _, pid, kind in d['injuries']}
    played = {(r[0], r[2]) for r in d['players'] if (r[3] or 0) > 0}
    keys = {t: [m[0] for m in ms] for t, ms in team_matches.items()}

    def k_of(fid, team, pid, kickoff):
        if (fid, pid) in listed:
            return None
        i = bisect_left(keys[team], kickoff)
        before = [m[1] for m in reversed(team_matches[team][max(0, i - LOOKBACK):i])]
        for j, m in enumerate(before, start=1):
            kind = listed.get((m, pid))
            if kind is None:
                continue
            if kind != fm.MISSING or (m, pid) in played or j >= len(before):
                return None
            nxt = before[j]                                   # m_(j+1)
            if listed.get((nxt, pid)) == fm.MISSING and (nxt, pid) not in played:
                return j if j <= max(DIAGNOSTIC) else None
            return None
        return None
    return k_of


def minutes(r, params, start_offset=0.0, sub_offset=0.0, factor=1.0):
    """v1.7's P(start), P(play), P(60+), expected minutes for one replayed row (the cohort is unlisted)."""
    s, b = fm.minutes_features(r['history'], r['gap'], params['decay'])
    s, b = s + [0.0, 0.0], b + [0.0, 0.0]
    gk = r['position'] == 'G' and 'gk_start_beta' in params
    lin = lambda x, beta: sum(f * c for f, c in zip(x, beta))
    p_start = fm.logistic(lin(s, params['gk_start_beta' if gk else 'start_beta']) + start_offset)
    p_sub = fm.logistic(lin(b, params['gk_sub_beta' if gk else 'sub_beta']) + sub_offset)
    pr = params['position_priors'][r['position']]
    m = fm.minutes_expectation(
        p_start, p_sub, fm.shrunk(r['start_min'], r['start_n'], pr['start_min'], fm.PRIOR_N),
        fm.shrunk(r['start_60'], r['start_n'], pr['start_p60'], fm.PRIOR_N),
        fm.shrunk(r['sub_min'], r['sub_n'], pr['sub_min'], fm.PRIOR_N), params['sub_p60'])
    return {k: v * factor for k, v in m.items()}


def fit_offset(rows, key, params, which):
    """Maximum-likelihood logit offset for one k: Newton on the start (or sub | not started) logistic."""
    c = 0.0
    for _ in range(50):
        g = h = 0.0
        for r in rows:
            if which == 'sub' and r['started']:
                continue
            m = minutes(r, params, c if which == 'start' else 0.0, c if which == 'sub' else 0.0)
            if which == 'start':
                p, y = m['p_start'], float(r['started'])
            else:
                p_start = m['p_start']
                p = (m['p_play'] - p_start) / (1 - p_start) if p_start < 1 else 0.0
                y = float(r['minutes'] > 0)
            g += y - p
            h += p * (1 - p)
        if h <= 0:
            break
        step = g / h
        c += step
        if abs(step) < 1e-9:
            break
    return c


def log_loss(p, y):
    p = min(max(p, EPS), 1 - EPS)
    return -math.log(p if y else 1 - p)


def predictions(rows, params, cand, offsets):
    out = []
    for r in rows:
        if cand == 'A':
            out.append(minutes(r, params, *offsets[r['k']]))
        elif cand == 'B':
            out.append(minutes(r, params, factor=KIWI[r['k']]))
        else:
            out.append(minutes(r, params))
    return out


def metrics(rows, preds):
    return {'n': len(rows),
            'play_log_loss': sum(log_loss(p['p_play'], r['minutes'] > 0) for p, r in zip(preds, rows)) / len(rows),
            'start_log_loss': sum(log_loss(p['p_start'], r['started']) for p, r in zip(preds, rows)) / len(rows),
            'minutes_mae': sum(abs(p['exp_minutes'] - r['minutes']) for p, r in zip(preds, rows)) / len(rows)}


def per_k(rows, cands):
    out = {}
    for k in sorted({r['k'] for r in rows}):
        idx = [i for i, r in enumerate(rows) if r['k'] == k]
        out[k] = {'n': len(idx), 'played': sum(rows[i]['minutes'] > 0 for i in idx) / len(idx),
                  'started': sum(rows[i]['started'] for i in idx) / len(idx),
                  'mean_minutes': sum(rows[i]['minutes'] for i in idx) / len(idx),
                  **{f'{c}_p_play': sum(p[i]['p_play'] for i in idx) / len(idx) for c, p in cands.items()},
                  **{f'{c}_p_start': sum(p[i]['p_start'] for i in idx) / len(idx) for c, p in cands.items()},
                  **{f'{c}_exp_minutes': sum(p[i]['exp_minutes'] for i in idx) / len(idx) for c, p in cands.items()}}
    return out


def paired(rows, new, old):
    by = defaultdict(list)
    for r, a, b in zip(rows, new, old):
        y = r['minutes'] > 0
        by[(r['season'], r['round'])].append(log_loss(a['p_play'], y) - log_loss(b['p_play'], y))
    keys, rng, boot = sorted(by), random.Random(SEED), []
    for _ in range(DRAWS):
        pick = [by[rng.choice(keys)] for _ in keys]
        boot.append(sum(map(sum, pick)) / sum(map(len, pick)))
    boot.sort()
    return {'n': len(rows), 'diff': sum(map(sum, by.values())) / len(rows),
            'lo': boot[int(.025 * DRAWS)], 'hi': boot[int(.975 * DRAWS) - 1], 'rounds': len(keys)}


def main():
    d = json.loads(gzip.decompress(INPUTS.read_bytes()))
    params = json.loads(PARAMS.read_text(encoding='utf-8'))['params']
    rows, _, _ = v1.replay(d)
    k_of = return_index(d)
    for r in rows:
        r['split'], r['k'] = split_of(r['kickoff']), k_of(r['fid'], r['team'], r['pid'], r['kickoff'])
    cohort = {s: [r for r in rows if r['split'] == s and r['k'] in COHORT] for s in ('train', 'validation', 'test')}
    diag = {s: [r for r in rows if r['split'] == s and r['k'] in DIAGNOSTIC] for s in ('train', 'validation', 'test')}
    offsets = {k: (fit_offset([r for r in cohort['train'] if r['k'] == k], k, params, 'start'),
                   fit_offset([r for r in cohort['train'] if r['k'] == k], k, params, 'sub')) for k in COHORT}
    val = {c: predictions(cohort['validation'], params, c, offsets) for c in ('base', 'A', 'B')}
    val_m = {c: metrics(cohort['validation'], p) for c, p in val.items()}
    chosen = min(val_m, key=lambda c: val_m[c]['play_log_loss'])
    test = {c: predictions(cohort['test'], params, c, offsets) for c in ('base', 'A', 'B')}
    out = {'design': 'DESIGN.md', 'cohort_n': {s: len(v) for s, v in cohort.items()},
           'offsets_start_sub': {str(k): v for k, v in offsets.items()},
           'validation': val_m, 'chosen': chosen,
           'train_per_k': per_k(cohort['train'], {c: predictions(cohort['train'], params, c, offsets) for c in ('base', 'A', 'B')}),
           'validation_per_k': per_k(cohort['validation'], val),
           'diagnostic_k4_6_test': per_k(diag['test'], {'base': predictions(diag['test'], params, 'base', offsets)})}
    out['test'] = {'metrics': {c: metrics(cohort['test'], p) for c, p in test.items()},
                   'per_k': per_k(cohort['test'], test)}
    for c in ('A', 'B'):
        out['test'][f'{c}_minus_base'] = paired(cohort['test'], test[c], test['base'])
    if chosen != 'base':
        prim = out['test'][f'{chosen}_minus_base']
        tm = out['test']['metrics']
        out['pass'] = bool(prim['hi'] < 0 and tm[chosen]['minutes_mae'] <= tm['base']['minutes_mae'])
    else:
        out['pass'] = False
    (HERE / 'results.json').write_text(json.dumps(out, indent=1, default=str) + '\n')
    print(json.dumps({'cohort_n': out['cohort_n'], 'chosen': chosen, 'pass': out['pass'],
                      'validation': val_m, 'test_primary': {c: out['test'][f'{c}_minus_base'] for c in ('A', 'B')}},
                     indent=1))


if __name__ == '__main__':
    main()
