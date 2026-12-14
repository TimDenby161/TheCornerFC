"""Fit fantasy v1.7's API availability factors q (Questionable) and m (Missing Fixture), by the rule
in DESIGN.md, on P12's evidence; write fit.json and thecornerfc/fantasy_games/fantasy_params_v1_7.json.

Read-only (P12's extract: one READ ONLY transaction, no API calls). Run from the repository root:
    python experiments/fantasy_v1_7/fit.py
"""
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'experiments' / 'prospective'))
import fantasy_p12 as p12                                            # noqa: E402

HERE = Path(__file__).parent
PARAMS = ROOT / 'thecornerfc' / 'fantasy_games'
MISSING, DOUBTFUL = 'Missing Fixture', 'Questionable'
MIN_ROWS = 20
JUDGMENT = {DOUBTFUL: 0.75, MISSING: 0.5}


def logit(p):
    return math.log(p / (1 - p))


def unlisted_start(p_start, term):
    """P(start) with the list's logistic term taken back out; None when the stored value rounds to 0."""
    if p_start <= 0 or p_start >= 1:
        return None
    return 1 / (1 + math.exp(-(logit(p_start) - term)))


def rows_for_fit(snaps, lines, rounds, params):
    """v1.6 rows of P12's kickoff view, listed by API-Football and not by FPL."""
    first = {(s, r): p12.dt(k) for s, r, k in rounds}
    chosen = {}
    for s in snaps:
        if s[7] != p12.NEW:
            continue
        key, captured, created, kickoff = (s[0], s[1]), p12.dt(s[2]), p12.dt(s[3]), p12.dt(s[4])
        if max(captured, created) < kickoff and (key not in chosen or captured > p12.dt(chosen[key][2])):
            chosen[key] = s
    outcome = {(l[0], l[1], l[2]): (l[3] > 0, bool(l[4]) and l[3] > 0) for l in lines}
    out = []
    for (fid, team), s in chosen.items():
        api, fpl = s[6].get('availability', {}), s[6].get('fpl_availability', {})
        for p in s[5]:
            kind = api.get(str(p['player_id']))
            if kind not in (MISSING, DOUBTFUL) or str(p['player_id']) in fpl:
                continue
            beta = params['gk_start_beta' if p['position'] == 'G' else 'start_beta']
            term = beta[-2] if kind == MISSING else beta[-1]
            played, started = outcome.get((fid, team, p['player_id']), (False, False))
            out.append({'kind': kind, 'round': (s[8], s[9]), 'p_start': p['p_start'], 'p_play': p['p_play'],
                        'base_start': unlisted_start(p['p_start'], term), 'started': started, 'played': played})
    return out


def fit(rows):
    res = {}
    for kind in (DOUBTFUL, MISSING):
        rs = [r for r in rows if r['kind'] == kind]
        usable = [r for r in rs if r['base_start'] is not None]
        base = sum(r['base_start'] for r in usable)
        entry = {'rows': len(rs), 'usable': len(usable), 'unrecoverable': len(rs) - len(usable),
                 'started': sum(r['started'] for r in usable), 'played': sum(r['played'] for r in usable),
                 'sum_unlisted_p_start': base, 'rounds': len({r['round'] for r in rs})}
        if len(usable) >= MIN_ROWS and base > 0:
            entry['factor'] = min(entry['started'] / base, 1.0)
            entry['played_ratio'] = entry['played'] / base        # beside it only: not used
            entry['source'] = 'fitted'
        else:
            entry['factor'] = JUDGMENT[kind]
            entry['source'] = f'judgment: fewer than {MIN_ROWS} usable rows'
        res[kind] = entry
    return res


def main():
    data = p12.extract()
    if data is None:
        sys.exit('fantasy_fixture_snapshots does not exist')
    v16 = json.loads((PARAMS / 'fantasy_params_v1_6.json').read_text(encoding='utf-8'))
    rows = rows_for_fit(*data, v16['params'])
    result = fit(rows)
    (HERE / 'fit.json').write_text(json.dumps({'rule': 'DESIGN.md, Fitting q and m', 'evidence': "P12's kickoff view, fantasy-v1.6",
                                               'fit': result}, indent=1) + '\n')
    doc = dict(v16)
    doc['params'] = dict(v16['params'], api_availability={DOUBTFUL: round(result[DOUBTFUL]['factor'], 4),
                                                          MISSING: round(result[MISSING]['factor'], 4)})
    doc['version_name'] = 'fantasy-v1.7'
    doc['notes'] = ("v1.6 with API-Football's injury lists as an availability factor in place of the logistic terms "
                    "(experiments/fantasy_v1_7/), fitted on P12's prospective evidence; P20 judges it.")
    (PARAMS / 'fantasy_params_v1_7.json').write_text(json.dumps(doc, indent=1, sort_keys=True) + '\n')
    print(json.dumps(result, indent=1))


if __name__ == '__main__':
    main()
