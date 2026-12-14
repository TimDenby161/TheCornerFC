from datetime import datetime, timedelta, timezone
import json
import unittest
from unittest.mock import MagicMock, patch

from thecornerfc import config
from thecornerfc.fantasy_games import fantasy as fm, fantasy_gameweek as fg, fantasy_snapshots as fs

NOW = datetime(2026, 12, 14, 2, 0, tzinfo=timezone.utc)
DEADLINE = NOW + timedelta(days=5)


def pred(pid, position, g=0.3):
    mins = fm.minutes_expectation(0.9, 0.5, 85, 0.9, 20, 0.0)
    return dict(player_id=pid, position=position, **fm.expected_points(position, mins, g, 0.1, 1.2))


def gw(pairs=((10, 20), (30, 10))):
    # 7 is a forward to us and a midfielder to FPL; 8 agrees; 9 is not in FPL
    return {'capture_id': 55, 'season': 2026, 'event_id': 17, 'deadline': DEADLINE, 'pairs': list(pairs),
            'players': {7: (301, 'M'), 8: (302, 'M')}}


def fixtures():
    """Club 10 plays twice (a double gameweek)."""
    ours = [pred(7, 'F'), pred(8, 'M', g=0.05), pred(9, 'M')]
    return {(10, 20): {10: ours, 20: [pred(21, 'D')]}, (30, 10): {30: [pred(31, 'G')], 10: ours}}


class GameweekSnapshotTests(unittest.TestCase):
    def test_sums_a_double_gameweek_rescored_with_fpl_positions(self):
        doc = fs.load_params()
        values, why = fg.gameweek_snapshot(gw(), doc, 'mv1', fixtures(), NOW)
        self.assertIsNone(why)
        players = {p['fpl_player_id']: p for p in json.loads(values['predictions'])}
        self.assertEqual(sorted(players), [301, 302])                  # 9 (no FPL id) is left out
        as_mid = fg.rescored(pred(7, 'F'), 'M', doc)['expected_points']
        self.assertAlmostEqual(players[301]['expected_points'], 2 * as_mid, places=6)
        self.assertGreater(as_mid, pred(7, 'F')['expected_points'])    # FPL's MID scores more for a goal than FWD
        self.assertEqual(players[301]['fixtures'], 2)
        self.assertEqual(players[301]['api_player_id'], 7)
        self.assertEqual(set(players[301]), {'fpl_player_id', *fg.KEPT})   # small: the parts stay per fixture
        self.assertEqual((values['season'], values['event_id'], values['input_capture_id'], values['source']),
                         (2026, 17, 55, 'prospective'))
        self.assertEqual(values['effective_at'], DEADLINE.isoformat())
        self.assertEqual(json.loads(values['inputs'])['fixtures'], [[10, 20], [30, 10]])

    def test_same_position_is_left_alone(self):
        p = pred(8, 'M')
        self.assertIs(fg.rescored(p, 'M', fs.load_params()), p)
        self.assertIs(fg.rescored(p, None, fs.load_params()), p)

    def test_hash_ignores_capture_time(self):
        doc = fs.load_params()
        a, _ = fg.gameweek_snapshot(gw(), doc, 'mv1', fixtures(), NOW)
        b, _ = fg.gameweek_snapshot(gw(), doc, 'mv1', fixtures(), NOW + timedelta(hours=3))
        self.assertEqual(a['content_hash'], b['content_hash'])

    def test_a_gameweek_missing_a_side_or_a_club_is_not_written(self):
        doc = fs.load_params()
        part = fixtures()
        del part[(30, 10)][30]
        self.assertIsNone(fg.gameweek_snapshot(gw(), doc, 'mv1', part, NOW)[0])
        self.assertIsNone(fg.gameweek_snapshot(gw(pairs=[(10, 20), (99, 10)]), doc, 'mv1', fixtures(), NOW)[0])
        self.assertIsNone(fg.gameweek_snapshot(gw(pairs=[(10, 20), (None, 10)]), doc, 'mv1', fixtures(), NOW)[0])
        self.assertIsNone(fg.gameweek_snapshot(gw(pairs=[]), doc, 'mv1', fixtures(), NOW)[0])


class NextGameweekTests(unittest.TestCase):
    def conn(self, deadline):
        conn = MagicMock()
        fixtures_json = [{'event_id': 17, 'fpl_team_h': 1, 'fpl_team_a': 2},
                         {'event_id': 18, 'fpl_team_h': 2, 'fpl_team_a': 1},
                         {'event_id': 17, 'fpl_team_h': 3, 'fpl_team_a': 1}]
        conn.execute.side_effect = [
            MagicMock(fetchone=MagicMock(return_value=(55, 2026, 17, fixtures_json))),
            MagicMock(fetchone=MagicMock(return_value=(deadline,))),
            MagicMock(fetchall=MagicMock(return_value=[(1, 10), (2, 20)])),   # FPL club 3 has no API id
            [(301, 'MID', 7), (302, 'DEF', 8), (303, 'FWD', 7)]]
        return conn

    def test_reads_the_gameweek_of_the_latest_capture(self):
        got = fg.next_gameweek(self.conn(DEADLINE), NOW)
        self.assertEqual((got['capture_id'], got['event_id'], got['deadline']), (55, 17, DEADLINE))
        self.assertEqual(got['pairs'], [(10, 20), (None, 10)])
        self.assertEqual(got['players'], {7: (301, 'M'), 8: (302, 'D')})        # first FPL id kept

    def test_a_passed_deadline_gives_nothing(self):
        self.assertIsNone(fg.next_gameweek(self.conn(NOW), NOW))


class CaptureTests(unittest.TestCase):
    def setUp(self):
        for name, val in [('READ_ONLY', False), ('GITHUB_ACTIONS', True)]:
            p = patch.object(config, name, val)
            p.start()
            self.addCleanup(p.stop)

    def test_each_captured_version_gets_its_gameweek_under_its_own_id(self):
        conn = MagicMock()
        conn.execute.return_value.fetchone.return_value = (fg.TABLE,)
        with patch.object(fg, 'next_gameweek', return_value=gw()), \
                patch.object(fs, 'register_version', side_effect=lambda c, doc: 'mv_' + doc['version_name']), \
                patch.object(fg, 'latest_fixture_snapshots', return_value=fixtures()) as read, \
                patch.object(fg, 'rescored', side_effect=lambda p, position, doc: p), \
                patch.object(fg.fpl, 'append_prediction_snapshots') as append:
            self.assertEqual(fg.capture(conn, NOW), len(fs.CAPTURED))
        self.assertEqual([c.args[1] for c in read.call_args_list], ['mv_' + fs.load_params(p)['version_name']
                                                                     for p in fs.CAPTURED])
        self.assertEqual([c.args[1][0]['model_version_id'] for c in append.call_args_list],
                         [c.args[1] for c in read.call_args_list])
        conn.commit.assert_called_once()

    def test_nothing_without_a_gameweek_ahead_or_the_table(self):
        conn = MagicMock()
        conn.execute.return_value.fetchone.return_value = (fg.TABLE,)
        with patch.object(fg, 'next_gameweek', return_value=None):
            self.assertIsNone(fg.capture(conn, NOW))
        conn.execute.return_value.fetchone.return_value = (None,)
        self.assertIsNone(fg.capture(conn, NOW))
        conn.commit.assert_not_called()

    def test_read_only_mode_refuses(self):
        with patch.object(config, 'READ_ONLY', True), self.assertRaises(config.SafetyError):
            fg.capture(MagicMock(), NOW)

    def test_capture_safely_rolls_back_and_never_raises(self):
        conn = MagicMock()
        with patch.object(fg, 'capture', side_effect=RuntimeError('boom')), self.assertLogs(fg.log, 'ERROR'):
            self.assertIsNone(fg.capture_safely(conn))
        conn.rollback.assert_called_once()


if __name__ == '__main__':
    unittest.main()
