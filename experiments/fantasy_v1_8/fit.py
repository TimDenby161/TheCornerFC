"""Fit fantasy v1.8's offsets for players back from injury (DESIGN.md): MC-0056's fit, unedited,
rerun on every cohort row from 2021-07 to the end of the frozen inputs. Read-only on
.cache/fantasy_v1_inputs.json.gz; writes fit.json and thecornerfc/fantasy_games/fantasy_params_v1_8.json.
    python experiments/fantasy_v1_8/fit.py
"""
import gzip
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).parent
PARAMS = ROOT / 'thecornerfc' / 'fantasy_games'
spec = importlib.util.spec_from_file_location('return_ramp', ROOT / 'experiments' / 'fantasy_return_ramp' / 'run.py')
ramp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ramp)


def main():
    d = json.loads(gzip.decompress(ramp.INPUTS.read_bytes()))
    v17 = json.loads((PARAMS / 'fantasy_params_v1_7.json').read_text(encoding='utf-8'))
    params = v17['params']
    rows, _, _ = ramp.v1.replay(d)
    k_of = ramp.return_index(d)
    cohort = []
    for r in rows:
        if r['kickoff'] >= ramp.TRAIN:
            r['k'] = k_of(r['fid'], r['team'], r['pid'], r['kickoff'])
            if r['k'] in ramp.COHORT:
                cohort.append(r)
    offsets = {}
    for k in ramp.COHORT:
        rk = [r for r in cohort if r['k'] == k]
        offsets[str(k)] = [round(ramp.fit_offset(rk, k, params, 'start'), 4), round(ramp.fit_offset(rk, k, params, 'sub'), 4)]
    counts = {str(k): sum(r['k'] == k for r in cohort) for k in ramp.COHORT}
    (HERE / 'fit.json').write_text(json.dumps({'rule': 'DESIGN.md, The offsets', 'rows': counts,
                                               'from': str(ramp.TRAIN), 'inputs_extracted_at': d['extracted_at'],
                                               'offsets_start_sub': offsets}, indent=1) + '\n')
    doc = dict(v17)
    doc['params'] = dict(params, return_offsets=offsets)
    doc['version_name'] = 'fantasy-v1.8'
    doc['notes'] = ("v1.7 with fitted start and sub offsets for a player's first three league matches after an injury absence "
                    "(experiments/fantasy_v1_8/, from MC-0056); captured only, P21 judges it.")
    (PARAMS / 'fantasy_params_v1_8.json').write_text(json.dumps(doc, indent=1, sort_keys=True) + '\n')
    print(json.dumps({'rows': counts, 'offsets_start_sub': offsets}, indent=1))


if __name__ == '__main__':
    main()
