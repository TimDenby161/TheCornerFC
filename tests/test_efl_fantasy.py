from datetime import date, datetime, timezone
import json
import math
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from thecornerfc.fantasy_games import efl_fantasy as ef
from thecornerfc.publish import export, site_fantasy

ROOT = Path(__file__).resolve().parents[1]


def comps(**kw):
    """A starter who always plays 90: the only randomness is in the counts."""
    base = dict(p_start=1.0, p_play=1.0, p60=1.0, exp_minutes=90.0, start_minutes=90.0, sub_minutes=20.0,
                exp_goals=0.0, exp_assists=0.0, exp_pen_misses=0.0, lambda_against=1.0, save_mean=3.0,
                penalty_save_points=0.0, yellow90=0.0, red90=0.0)
    return dict(base, **kw)


RATES = dict(tackles=0.0, blocks=0.0, interceptions=0.0, key_passes=0.0, shots_on=0.0, clearances=0.0)


class EflScoringTests(unittest.TestCase):
    def test_goals_score_by_position(self):
        for pos, pts in (('G', 10), ('D', 7), ('M', 6), ('F', 5)):
            self.assertAlmostEqual(ef.player_points(pos, comps(exp_goals=1.0), RATES)['goal'], pts)

    def test_clean_sheet_and_conceded_only_for_goalkeepers_and_defenders(self):
        for pos in 'GD':
            p = ef.player_points(pos, comps(lambda_against=0.0), RATES)
            self.assertAlmostEqual(p['clean_sheet'], 5)
            self.assertEqual(p['goals_conceded'], 0)
        for pos in 'MF':
            p = ef.player_points(pos, comps(lambda_against=0.0), RATES)
            self.assertEqual((p['clean_sheet'], p['goals_conceded']), (0, 0))

    def test_actions_count_only_for_their_positions(self):
        rates = dict(RATES, interceptions=1.5, shots_on=2.0, tackles=4.0)
        m = ef.player_points('M', comps(), rates)
        self.assertAlmostEqual(m['interception'], 3.0)          # 2 an interception
        self.assertAlmostEqual(m['shot_on_target'], 2.0)        # 1 a shot on target
        self.assertEqual(m['tackle'], 0)
        d = ef.player_points('D', comps(), rates)
        self.assertEqual((d['interception'], d['shot_on_target']), (0, 0))
        self.assertGreater(d['tackle'], 0)
        self.assertLess(d['tackle'], 2.0)                       # E[floor(X / 2)] < E[X] / 2

    def test_saves_are_two_points_per_three(self):
        g = ef.player_points('G', comps(save_mean=60.0), RATES)
        self.assertAlmostEqual(g['save'], 2 * (60 / 3), delta=0.8)
        self.assertEqual(ef.player_points('D', comps(save_mean=60.0), RATES)['save'], 0)

    def test_hat_trick_uses_goals_when_he_plays(self):
        p = ef.player_points('F', comps(exp_goals=1.0), RATES)
        tail = 1 - sum(math.exp(-1) / math.factorial(k) for k in range(3))
        self.assertAlmostEqual(p['hat_trick'], 5 * tail)

    def test_club_points(self):
        home = ef.club_points(2.0, 0.0, 1.0, 0.0, True)
        self.assertEqual((home['win'], home['away_win'], home['clean_sheet']), (5, 0, 2))
        away = ef.club_points(2.0, 0.0, 1.0, 0.0, False)
        self.assertEqual(away['away_win'], 2)
        draw = ef.club_points(0.0, 5.0, 0.0, 1.0, True)
        self.assertEqual((draw['draw'], draw['goals_2'], draw['goals_4']), (3, 0, 0))


class EflInputTests(unittest.TestCase):
    def test_gameweeks_run_thursday_to_wednesday_uk_time(self):
        thu = date(2026, 10, 1)
        self.assertEqual(ef.gameweek_start(datetime(2026, 10, 1, 19, 0, tzinfo=timezone.utc)), thu)
        self.assertEqual(ef.gameweek_start(datetime(2026, 10, 7, 21, 0, tzinfo=timezone.utc)), thu)   # Wednesday night
        self.assertEqual(ef.gameweek_start(datetime(2026, 10, 7, 23, 30, tzinfo=timezone.utc)), date(2026, 10, 8))  # after midnight BST

    def test_gameweeks_are_numbered_from_the_seasons_first_week(self):
        week0 = date(2026, 8, 6)
        self.assertEqual(ef.gameweek_id(datetime(2026, 8, 8, 14, 0, tzinfo=timezone.utc), week0), 1)
        self.assertEqual(ef.gameweek_id(datetime(2026, 10, 7, 18, 45, tzinfo=timezone.utc), week0), 9)
        self.assertEqual(ef.gameweek_id(datetime(2026, 10, 10, 14, 0, tzinfo=timezone.utc), week0), 10)

    def test_position_overrides(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'p.json'
            path.write_text(json.dumps({'_note': 'x', '123': 'd', '456': 'Z'}))
            self.assertEqual(ef.position_overrides(path), {123: 'D'})
            self.assertEqual(ef.position_overrides(Path(tmp) / 'missing.json'), {})

    def test_roster_notes(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'p.json'
            path.write_text(json.dumps({'_note': 'x', '_clubs_checked': [1373], '69651': 'M'}))
            self.assertEqual(ef.roster_notes(path), {1373})
            self.assertEqual(ef.position_overrides(path), {69651: 'M'})
            self.assertEqual(ef.roster_notes(Path(tmp) / 'missing.json'), set())

    def test_squad_corrections(self):
        from thecornerfc import config
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 's.json'
            path.write_text(json.dumps({'_note': 'x', 'same': {'553836': 69651}, 'joined': {'457033': 1369}}))
            self.assertEqual(config.squad_corrections(path), ({553836: 69651}, {457033: 1369}))
            self.assertEqual(config.squad_corrections(Path(tmp) / 'missing.json'), ({}, {}))
            path.write_text(json.dumps({'positions': {'457731': 'ST'}}))
            self.assertEqual(config.squad_positions(path), {457731: 'ST'})
            self.assertEqual(config.squad_positions(Path(tmp) / 'missing.json'), {})

    def test_hand_set_positions_are_known_roles(self):
        from thecornerfc import config
        from thecornerfc.models.positions import GROUPS
        positions = config.squad_positions()
        self.assertEqual(positions.get(457731), 'ST')
        self.assertTrue(all(p in GROUPS for p in positions.values()), positions)

    def test_the_real_corrections_files_read(self):
        from thecornerfc import config
        same, joined = config.squad_corrections()
        overrides = ef.position_overrides()
        self.assertFalse(set(same) & set(overrides), 'a duplicate id is corrected under the id that holds his matches')
        self.assertFalse(set(same) & set(joined))
        self.assertTrue(all(isinstance(t, int) for t in ef.roster_notes()))

    def test_zero_cells_cover_each_fixture_of_his_club(self):
        upcoming = [(1, 41, 2026, 10, 20), (2, 41, 2026, 30, 10), (3, 41, 2026, 30, 40)]
        cells = ef.zero_cells(10, upcoming, {1: 5, 2: 6, 3: 6})
        self.assertEqual([c[:4] for c in cells], [[5, 20, True, 0], [6, 30, False, 0]])
        self.assertEqual(len(cells[0][8]), len(ef.PARTS))

    def test_a_duplicate_id_counts_once_with_the_better_prediction(self):
        fixtures = {1: (1, 41, 2026, 10, 20)}
        pred = lambda pid, mins: dict(comps(exp_minutes=mins), player_id=pid, position='F', p_clean_sheet=0.3)
        teams_out = [(1, 10, None, [pred(553836, 10.0), pred(69651, 80.0), pred(7, 90.0)], {'availability': {'553836': 'Doubtful'}})]
        players, cells = ef.collect_players(teams_out, fixtures, {1: 5}, {69651: 'M'}, {553836: 69651}, {}, dict(RATES, group='CM'))
        self.assertEqual(sorted(players), [7, 69651])
        self.assertEqual(players[69651][3], 'M')
        self.assertEqual(players[69651][5], 'Doubtful')
        self.assertEqual(len(cells[69651]), 1)
        self.assertEqual(cells[69651][0][4], 80)

    def test_action_rates_shrink_toward_role_group(self):
        now = datetime(2026, 9, 30, tzinfo=timezone.utc)
        k = datetime(2026, 9, 1, tzinfo=timezone.utc)
        def line(pid, minutes, tackles, role):
            return (1, k, 2026, 10, 10, 0, 0, pid, minutes, True, 'D', role, 0, 0, 0, 0, 0, 0, 0, 0, tackles, 0, 0)
        rates, priors = ef.action_rates([line(1, 900, 30, 'CB'), line(2, 90, 0, 'CB')], now)
        self.assertAlmostEqual(priors['CB']['tackles'], 90 * 30 / 990)
        self.assertEqual(rates[1]['group'], 'CB')
        self.assertEqual(rates[1]['clearances'], ef.CLEARANCES_PER_90['CB'])
        self.assertGreater(rates[2]['tackles'], 0)                     # pulled up from his 0
        self.assertLess(rates[2]['tackles'], priors['CB']['tackles'])


class OwnerOnlyTest(unittest.TestCase):
    """Audit L11 (owner's decision 2026-10-04): the predictions go to fpl_owner_docs, never .export."""

    def test_export_stores_the_predictions_for_the_owner_and_writes_no_file(self):
        conn = mock.MagicMock()
        doc = {'players': [[1]], 'clubs': []}
        with tempfile.TemporaryDirectory() as d, mock.patch.object(ef, 'payload', return_value=doc), \
                mock.patch.object(site_fantasy, 'store_owner_doc') as store:
            export.export_efl_fantasy(conn, Path(d))
            self.assertEqual(list(Path(d).iterdir()), [])
        store.assert_called_once_with(conn, 'efl_predictions', doc)

    def test_owner_store_accepts_every_document_written_to_it(self):
        # the table's check listed only the FPL names until 2026-10-07, so efl_predictions was refused
        import re
        schema = (ROOT / 'db/schema.sql').read_text()
        allowed = re.findall(r"fpl_owner_docs_name_check\s+CHECK \(name IN \(([^)]*)\)\)", schema)[-1]
        allowed = set(re.findall(r"'(\w+)'", allowed))
        written = set()
        for path in (ROOT / 'thecornerfc').rglob('*.py'):
            written.update(re.findall(r"""store_owner_doc\(conn, ["'](\w+)["']""", path.read_text()))
        self.assertEqual(written, {'fpl_predictions', 'fpl_team', 'efl_predictions'})
        self.assertLessEqual(written, allowed)

    def test_site_has_no_public_efl_predictions(self):
        self.assertFalse((ROOT / '.export/efl_predictions.json').exists())
        manifest = ROOT / '.export/manifest.json'          # there after a local export; the data isn't in the repository
        if manifest.exists():
            self.assertNotIn('efl_predictions.json', manifest.read_text())


if __name__ == '__main__':
    unittest.main()
