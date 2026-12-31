"""Each player's own shots (PitchAPI) in finishing, against production and against MC-0152's arm.
See DESIGN.md. Written before any result was read."""
from pathlib import Path
import gzip
import importlib.util
import json

ROOT = Path(__file__).parent
_spec = importlib.util.spec_from_file_location('no_penalties_run', ROOT.parent / 'no_penalties/run.py')
base = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(base)
TEST_FROM = '2025-10-01'


def with_shots(data, cols, shots):
    """cols with a held match's xG from each player's own shots, and the constants."""
    fx = {f[0]: f[1][:10] for f in data['fixtures']}
    held = [shots.get(str(a[0])) for a in data['apps']]
    own = [None if h is None else (h.get(str(a[2])) or [0., 0])[0] for a, h in zip(data['apps'], held)]
    early = [(x, c[1]) for a, x, c in zip(data['apps'], own, cols) if x is not None and fx[a[0]] < TEST_FROM]
    scale = sum(g for _, g in early) / sum(x for x, _ in early)
    return ([c if x is None else (scale * x, c[1], c[2]) for x, c in zip(own, cols)],
            {'scale': scale, 'matches': len({a[0] for a, h in zip(data['apps'], held) if h is not None}),
             'matches_before_test': len({a[0] for a, h in zip(data['apps'], held) if h is not None and fx[a[0]] < TEST_FROM})})


def main():
    raws = base.INPUTS.read_bytes(), (base.CACHE / 'penalties.json').read_bytes(), (base.CACHE / 'real_shots.json').read_bytes()
    data = json.loads(gzip.decompress(raws[0]))
    cols, consts = base.open_play(data, json.loads(raws[1]))
    real, more = with_shots(data, cols, json.loads(raws[2]))
    ab, mdiff, rows, matches, named = base.replay_arms(data, {'production': None, 'no_penalties': cols, 'real_shots': real})
    goals = [g for _, g, _ in cols]
    result = base.score(data, goals, ab, mdiff, rows, matches, 'real_shots', 'production', TEST_FROM)
    against = base.score(data, goals, ab, mdiff, rows, matches, 'real_shots', 'no_penalties', TEST_FROM)
    result['passes'] = bool(result['passes'] and against['delta'] < 0)
    base.write(ROOT, __file__, raws, result, {'constants': {**consts, **more}, 'named_latest_ability': named, 'against_no_penalties': against},
               f"Non-penalty goals in a player's next match, mean squared error, 2025-10 onwards, ST, W and AM rows ({result['n']:,}): "
               'finishing from his own shots against production')


if __name__ == '__main__':
    main()
