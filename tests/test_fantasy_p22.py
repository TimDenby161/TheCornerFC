"""P22's evaluator (experiments/prospective/fantasy_p22.py) on made-up players: no database."""
from datetime import datetime, timedelta, timezone
import importlib.util
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from thecornerfc.fantasy_games import fantasy as fm

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location('fantasy_p22', ROOT / 'experiments/prospective/fantasy_p22.py')
p22 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(p22)
DOC = json.loads(Path(fm.__file__).with_name('fantasy_params_v1_7.json').read_text())
KICKOFF = datetime(2026, 12, 26, 15, tzinfo=timezone.utc)


def team():
    """Four players' features: two regulars, one in and out of the side, one keeper."""
    recent = [{1: (True, 90), 2: (j % 2 == 0, 90 if j % 2 == 0 else 20), 3: (True, 75), 4: (True, 90)} for j in range(10)]
    app = lambda d, g, start, m: (KICKOFF - timedelta(days=d), start, m, 'ST', g, g, 1, 1, 2, 5, 1, 8, 10, 0, 0, 3,
                                  8, 0, 0, 0, 3, 1, 0)
    apps = {p: [app(7 * (10 - j), int(p == 1), *recent[j][p]) for j in range(10)] for p in (1, 2, 3, 4)}
    return [dict(fm.player_features(p, KICKOFF, recent, apps[p], team=8), position=pos, injury=None, fpl_available=a)
            for p, pos, a in ((1, 'F', 1.0), (2, 'M', 1.0), (3, 'D', 0.75), (4, 'G', 1.0))]


def stored(comps):
    return [dict({k: round(v, 6) for k, v in c.items()}, player_id=i + 1, position=pos)
            for i, (c, pos) in enumerate(zip(comps, 'FMDG'))]


class P22Tests(unittest.TestCase):
    def test_no_weight_gives_back_the_stored_forecast(self):
        old = stored(fm.predict_team(team(), 1.6, 1.1, DOC['params']))
        for p, m, xp in p22.blend_team(old, dict.fromkeys((1, 2, 3, 4), 0.5), DOC, w=0):
            self.assertAlmostEqual(xp, p['expected_points'], places=4)
            self.assertAlmostEqual(m['exp_minutes'], p['exp_minutes'], places=3)

    def test_blending_a_stored_forecast_matches_blending_inside_the_model(self):
        chances = {1: 0.4, 2: 0.9, 4: 0.97}                 # player 3 has none: fantasy's own is kept
        players = [dict(r, fpl_available=1.0) for r in team()]
        old = stored(fm.predict_team(players, 1.6, 1.1, DOC['params']))
        real, turn = fm.minutes_expectation, iter((1, 2, 3, 4))

        def inside(p_start, *rest):
            c = chances.get(next(turn))
            return real(p_start if c is None else fm.logistic(.75 * p22.logit(c) + .25 * p22.logit(p_start)), *rest)
        with patch.object(fm, 'minutes_expectation', inside):
            direct = fm.predict_team(players, 1.6, 1.1, DOC['params'])
        for (p, m, xp), want in zip(p22.blend_team(old, chances, DOC), direct):
            self.assertAlmostEqual(m['exp_minutes'], want['exp_minutes'], places=2)
            self.assertAlmostEqual(xp, want['expected_points'], places=3)

    def test_a_player_ruled_out_stays_out(self):
        old = stored(fm.predict_team([dict(r, fpl_available=0.0) if r['position'] == 'F' else r for r in team()],
                                     1.6, 1.1, DOC['params']))
        out = p22.blend_team(old, {1: 0.9}, DOC)[0]
        self.assertEqual(out[1]['exp_minutes'], 0)

    def test_rows_need_both_snapshots_and_one_fixture_for_points(self):
        old = stored(fm.predict_team(team(), 1.6, 1.1, DOC['params']))
        name = 'Regular Season - 18'
        data = ([(5, 2026, name)], [(5, 8, old), (5, 9, old)],
                [(5, 8, [{'player': 1, 'start_probability': 0.9}])], [(5, 8, 1, 90, True), (5, 9, 1, 90, True)],
                [(2026, name, 8, 1)], [(2026, 1, 101)], [(2026, 18, 101, 7)])
        rows = p22.build(data, DOC)
        self.assertEqual(len(rows), 4)                       # team 9 has no line-up snapshot
        self.assertEqual([r['points'] for r in rows], [7, None, None, None])
        self.assertEqual((rows[0]['minutes'], rows[1]['minutes']), (90, 0))
        self.assertIn('supported', p22.analyse(rows)['criteria'])


if __name__ == '__main__':
    unittest.main()
