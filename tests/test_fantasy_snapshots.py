from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import unittest
from unittest.mock import MagicMock, patch

import tempfile

from thecornerfc import config
from thecornerfc.publish import export
from thecornerfc.fantasy_games import fantasy as fm, fantasy_snapshots as fs

ROOT = Path(__file__).resolve().parents[1]
MIGRATION = ROOT / 'db/migrations/20260927_fantasy_fixture_snapshots.sql'
T0 = datetime(2026, 8, 1, 14, tzinfo=timezone.utc)
KICKOFF = T0 + timedelta(days=21)


def line(fid, week, team, home, pid, minutes, started, position='M', role='CM', goals=0, shots_on=0, hg=1, ag=0):
    # (fixture, kickoff, season, team, home team, home goals, away goals, player, minutes, started,
    #  position, role, goals, assists, shots_on, key_passes, saves, pens saved, yellow, red)
    return (fid, T0 + timedelta(days=7 * week), 2026, team, home, hg, ag, pid, minutes, started, position,
            role if started else None, goals, 0, shots_on, 1, 0, 0, 0, 0)


LINES = [line(1, 0, 10, 10, 7, 90, True, goals=1, shots_on=2), line(1, 0, 10, 10, 8, 20, False, 'F'),
         line(1, 0, 10, 10, 9, 90, True, 'G', 'GK'), line(1, 0, 20, 10, 30, 90, True),
         line(2, 1, 10, 20, 7, 70, True, hg=2, ag=2), line(2, 1, 10, 20, 8, 90, True, 'F', 'ST', 1, 3, hg=2, ag=2),
         line(2, 1, 10, 20, 9, 90, True, 'G', 'GK', hg=2, ag=2)]


class HistoryTests(unittest.TestCase):
    def setUp(self):
        self.h = fs.History(LINES)

    def test_live_features_match_the_backtest_function_on_the_same_history(self):
        recent = self.h.team_recent(10, KICKOFF)
        team_recent = [{p: (l['started'], l['minutes']) for p, l in players.items()} for _, players in recent]
        feats = fm.player_features(7, KICKOFF, team_recent, self.h.appearances[7])
        self.assertEqual(feats['history'], [(1, 0), (1, 0)])
        self.assertEqual((feats['start_n'], feats['start_min'], feats['g'], feats['sot']), (2, 160, 1, 2))
        self.assertEqual(feats['group'], 'CM')
        # his team's player-credited goals x his minutes / 90, summed over his appearances
        self.assertAlmostEqual(feats['tg'], 1 * 90 / 90 + 1 * 70 / 90)
        self.assertEqual(fm.player_features(8, KICKOFF, team_recent, self.h.appearances[8])['history'], [(1, 0), (0, 1)])

    def test_benchmarks_and_points_use_the_same_scoring_as_the_target(self):
        self.assertEqual(self.h.points[(1, 7)], fm.actual_points('M', 90, 1, 0, 0)['total'])
        self.assertEqual(self.h.points[(2, 9)], 2 - 1)      # GK conceded 2 away at team 20
        bench = self.h.benchmarks(9, 2026, self.h.team_recent(10, KICKOFF))
        self.assertAlmostEqual(bench['ppg'], (2 + 4 + 1) / 2)
        self.assertEqual(bench['recent5_minutes'], 90)

    def test_team_window_excludes_matches_at_or_after_kickoff(self):
        self.assertEqual([f for f, _ in self.h.team_recent(10, T0 + timedelta(days=7))], [1])

    def test_team_snapshot_allocates_the_match_models_goals_and_records_inputs(self):
        doc = fs.load_params()
        preds, inputs = fs.team_snapshot(self.h, (99, KICKOFF, 2026, 1.8, 0.9, {7: 10, 8: 10, 9: 10, 30: 20}),
                                         10, True, {8: fm.MISSING}, doc)
        self.assertEqual([p['player_id'] for p in preds], [7, 8, 9])
        self.assertAlmostEqual(sum(p['exp_goals'] for p in preds), 1.8 * (1 - doc['params']['own_goal_share']), places=5)
        self.assertEqual(inputs['availability'], {'8': fm.MISSING})
        self.assertEqual(set(inputs['benchmarks']), {'7', '8', '9'})
        self.assertGreater(preds[2]['save_points'], 0)
        flagged = {p['player_id']: p['p_start'] for p in preds}
        fit, _ = fs.team_snapshot(self.h, (99, KICKOFF, 2026, 1.8, 0.9, {7: 10, 8: 10, 9: 10}), 10, True, {}, doc)
        self.assertLess(flagged[8], {p['player_id']: p['p_start'] for p in fit}[8])

    def test_v1_8_marks_a_player_back_from_two_listed_absences(self):
        lines = LINES + [line(3, 2, 10, 10, 8, 90, True, 'F', 'ST'), line(3, 2, 10, 10, 9, 90, True, 'G', 'GK')]
        lines = [l for l in lines if not (l[0] == 2 and l[7] == 7)]                   # 7 missed matches 2 and 3
        h = fs.History(lines)
        v18 = fs.load_params(ROOT / 'thecornerfc/fantasy_games/fantasy_params_v1_8.json')['params']
        base = fs.load_params()                     # these short lines lack v1.5's penalty columns
        doc = dict(base, params=dict(base['params'], return_offsets=v18['return_offsets']))
        lists = {(2, 7): fm.MISSING, (3, 7): fm.MISSING}
        fixture = (99, KICKOFF, 2026, 1.8, 0.9, {7: 10, 8: 10, 9: 10})
        _, first = fs.team_snapshot(h, fixture, 10, True, {}, doc, lists=lists, ahead=1)
        _, third = fs.team_snapshot(h, fixture, 10, True, {}, doc, lists=lists, ahead=3)
        _, later = fs.team_snapshot(h, fixture, 10, True, {}, doc, lists=lists, ahead=4)
        self.assertEqual((first['returning'], third['returning'], later['returning']), ({'7': 1}, {'7': 3}, {}))
        plain, without = fs.team_snapshot(h, fixture, 10, True, {}, base)
        lifted, _ = fs.team_snapshot(h, fixture, 10, True, {}, doc, lists=lists, ahead=1)
        self.assertNotIn('returning', without)
        self.assertGreater(lifted[0]['p_start'], plain[0]['p_start'])

    def test_a_player_whose_last_appearance_was_elsewhere_is_left_out(self):
        preds, _ = fs.team_snapshot(self.h, (99, KICKOFF, 2026, 1.2, 1.2, {7: 10, 8: 55, 9: 10}), 10, True, {}, fs.load_params())
        self.assertEqual([p['player_id'] for p in preds], [7, 9])


class SnapshotTests(unittest.TestCase):
    def make(self, captured, preds=None):
        return fs.make_snapshot(fixture_id=1, team_id=2, kickoff=KICKOFF, version_id='mv_x', captured_at=captured,
                                predictions=preds or [{'player_id': 7, 'expected_points': 2.5}], inputs={'lambda_for': 1.2})

    def test_hash_ignores_observation_time_but_not_content(self):
        a, b = self.make(KICKOFF - timedelta(days=2)), self.make(KICKOFF - timedelta(hours=1))
        self.assertEqual(a['content_hash'], b['content_hash'])
        self.assertNotEqual(a['content_hash'], self.make(KICKOFF - timedelta(days=2), [{'player_id': 7, 'expected_points': 2.6}])['content_hash'])
        self.assertEqual(a['source'], 'prospective')
        self.assertEqual(self.make(KICKOFF)['source'], 'late_observation')
        self.assertEqual(json.loads(a['predictions'])[0]['player_id'], 7)
        with self.assertRaises(ValueError):
            self.make(KICKOFF.replace(tzinfo=None) - timedelta(days=1))

    def test_injury_type_reads_merged_evidence(self):
        self.assertEqual(fm.injury_type([{'type': 'Questionable'}, {'type': 'Missing Fixture', 'source': 'manual'}]), fm.MISSING)
        self.assertEqual(fm.injury_type([{'type': 'Questionable'}]), fm.DOUBTFUL)
        self.assertIsNone(fm.injury_type([]))


class CaptureTests(unittest.TestCase):
    def setUp(self):
        for name, val in [('READ_ONLY', False), ('GITHUB_ACTIONS', True)]:
            p = patch.object(config, name, val)
            p.start()
            self.addCleanup(p.stop)

    def test_missing_table_is_skipped_without_writing(self):
        conn = MagicMock()
        conn.execute.return_value.fetchone.return_value = (None,)
        self.assertIsNone(fs.capture(conn))
        conn.commit.assert_not_called()

    def test_capture_safely_rolls_back_and_never_raises(self):
        conn = MagicMock()
        with patch.object(fs, 'capture', side_effect=RuntimeError('boom')), self.assertLogs(fs.log, 'ERROR'):
            self.assertIsNone(fs.capture_safely(conn))
        conn.rollback.assert_called_once()

    def test_read_only_mode_refuses(self):
        with patch.object(config, 'READ_ONLY', True), self.assertRaises(config.SafetyError):
            fs.capture(MagicMock())

    def test_each_run_snapshots_every_captured_version_under_its_own_id(self):
        conn = MagicMock()
        conn.execute.return_value.fetchone.return_value = ('fantasy_fixture_snapshots',)
        team = [(1, 10, KICKOFF, [{'player_id': 7, 'expected_points': 1.0}], {'availability': {}})]
        with patch.object(fs, 'History'), patch.object(fs, '_pl_lines'), \
                patch.object(fs, 'build', side_effect=lambda c, f, doc, history: (doc, team)) as build, \
                patch.object(fs, 'register_version', side_effect=lambda c, doc: 'mv_' + doc['version_name']), \
                patch.object(fs, 'append_snapshots') as append:
            self.assertEqual(fs.capture(conn), 7)
        self.assertEqual([c.kwargs['doc']['version_name'] for c in build.call_args_list],
                         ['fantasy-v1.1', 'fantasy-v1.3', 'fantasy-v1.4', 'fantasy-v1.5', 'fantasy-v1.6', 'fantasy-v1.7',
                          'fantasy-v1.8'])
        self.assertIs(build.call_args_list[0].kwargs['history'], build.call_args_list[1].kwargs['history'])
        self.assertEqual([c.args[1][0]['model_version_id'] for c in append.call_args_list],
                         ['mv_fantasy-v1.1', 'mv_fantasy-v1.3', 'mv_fantasy-v1.4', 'mv_fantasy-v1.5', 'mv_fantasy-v1.6',
                          'mv_fantasy-v1.7', 'mv_fantasy-v1.8'])


class ParamsAndMigrationTests(unittest.TestCase):
    def test_frozen_params_are_v1_1_with_saves_and_availability(self):
        doc = fs.load_params()
        self.assertEqual(doc['version_name'], 'fantasy-v1.1')
        self.assertTrue(doc['saves'] and doc['params']['availability'])
        self.assertEqual(len(doc['params']['start_beta']), 7)

    def test_v1_3_is_v1_2_plus_defensive_contributions(self):
        v12 = fs.load_params(ROOT / 'thecornerfc/fantasy_games/fantasy_params_v1_2.json')
        v13 = fs.load_params(ROOT / 'thecornerfc/fantasy_games/fantasy_params_v1_3.json')
        self.assertEqual(v13['version_name'], 'fantasy-v1.3')
        self.assertEqual({k: v for k, v in v13['params'].items() if k != 'dc'}, v12['params'])
        self.assertEqual(v13['params']['dc']['thresholds'], {'D': 10, 'M': 12, 'F': 12})

    def test_v1_4_is_v1_3_plus_his_own_record(self):
        v13 = fs.load_params(ROOT / 'thecornerfc/fantasy_games/fantasy_params_v1_3.json')['params']
        v14 = fs.load_params(ROOT / 'thecornerfc/fantasy_games/fantasy_params_v1_4.json')
        self.assertEqual(v14['version_name'], 'fantasy-v1.4')
        p = v14['params']
        self.assertEqual({k: v for k, v in p.items() if k != 'dc'}, {k: v for k, v in v13.items() if k != 'dc'})
        self.assertGreater(p['dc']['own_pseudo_90s'], 0)
        for pos in 'DMF':        # c and k are v1.3's; only r is refitted
            self.assertEqual({k: p['dc'][pos][k] for k in 'ck'}, {k: v13['dc'][pos][k] for k in 'ck'})

    def test_v1_5_is_v1_4_plus_penalties(self):
        v14 = fs.load_params(ROOT / 'thecornerfc/fantasy_games/fantasy_params_v1_4.json')['params']
        v15 = fs.load_params(ROOT / 'thecornerfc/fantasy_games/fantasy_params_v1_5.json')
        self.assertEqual(v15['version_name'], 'fantasy-v1.5')
        self.assertEqual({k: v for k, v in v15['params'].items() if k != 'penalties'}, v14)
        pen = v15['params']['penalties']
        self.assertTrue(0.05 < pen['rate'] < 0.2 and 0.7 < pen['conversion'] < 0.9)
        self.assertEqual((pen['order_weight'], pen['order_ratio']), (0.75, 0.15))

    def test_v1_6_is_v1_5_plus_fpl_availability(self):
        v15 = fs.load_params(ROOT / 'thecornerfc/fantasy_games/fantasy_params_v1_5.json')['params']
        v16 = fs.load_params(ROOT / 'thecornerfc/fantasy_games/fantasy_params_v1_6.json')
        self.assertEqual(v16['version_name'], 'fantasy-v1.6')
        self.assertEqual({k: v for k, v in v16['params'].items() if k != 'fpl_availability'}, v15)
        self.assertIs(v16['params']['fpl_availability'], True)

    def test_v1_8_is_v1_7_plus_return_offsets_and_is_captured_not_shown(self):
        v17 = fs.load_params(ROOT / 'thecornerfc/fantasy_games/fantasy_params_v1_7.json')['params']
        v18 = fs.load_params(ROOT / 'thecornerfc/fantasy_games/fantasy_params_v1_8.json')
        self.assertEqual(v18['version_name'], 'fantasy-v1.8')
        self.assertEqual({k: v for k, v in v18['params'].items() if k != 'return_offsets'}, v17)
        self.assertEqual(sorted(v18['params']['return_offsets']), ['1', '2', '3'])
        self.assertEqual(fs.CAPTURED[-1].name, 'fantasy_params_v1_8.json')
        from thecornerfc.publish import site_fantasy
        self.assertEqual(site_fantasy.PUBLISHED_FANTASY_PARAMS.name, 'fantasy_params_v1_7.json')

    def test_v1_7_is_v1_6_plus_api_availability_and_is_captured_and_shown(self):
        v16 = fs.load_params(ROOT / 'thecornerfc/fantasy_games/fantasy_params_v1_6.json')['params']
        v17 = fs.load_params(ROOT / 'thecornerfc/fantasy_games/fantasy_params_v1_7.json')
        self.assertEqual(v17['version_name'], 'fantasy-v1.7')
        self.assertEqual({k: v for k, v in v17['params'].items() if k != 'api_availability'}, v16)
        self.assertEqual(set(v17['params']['api_availability']), {'Questionable', 'Missing Fixture'})
        self.assertTrue(all(0 < a <= 1 for a in v17['params']['api_availability'].values()))
        self.assertEqual(fs.CAPTURED[-2].name, 'fantasy_params_v1_7.json')
        from thecornerfc.publish import site_fantasy
        self.assertEqual(site_fantasy.PUBLISHED_FANTASY_PARAMS.name, 'fantasy_params_v1_7.json')

    def test_p8_and_its_accrual_read_only_v1_1_rows(self):
        p8 = (ROOT / 'experiments/prospective/fantasy_p8.py').read_text()
        self.assertIn("MODEL = 'fantasy-v1.1'", p8)
        self.assertIn('mv.version_name = %s', p8)
        conn = MagicMock()
        conn.execute.return_value.fetchone.side_effect = [('t',), (None, 0, 0, 0), (0,)]
        export._fantasy_progress(conn)
        self.assertTrue(all(c.args[1] == ['fantasy-v1.1'] for c in conn.execute.call_args_list[1:]))

    def test_migration_is_append_only_and_requires_a_fantasy_version(self):
        sql = MIGRATION.read_text()
        self.assertIn("RAISE EXCEPTION 'Fantasy snapshots are append only'", sql)
        self.assertIn("model_type='fantasy'", sql)
        self.assertIn('BEFORE TRUNCATE', sql)
        self.assertIn('UNIQUE(fixture_id,team_id,model_version_id,source,content_hash)', sql)


class FplTabExportTests(unittest.TestCase):
    def test_fpl_json_holds_the_findings_and_waits_for_the_snapshot_table(self):
        conn = MagicMock()
        conn.execute.return_value.fetchone.return_value = (None,)
        with tempfile.TemporaryDirectory() as out:
            export.export_fantasy(conn, out)
            data = json.loads((Path(out) / 'fpl.json').read_text())
        results = json.loads(export.FANTASY_RESULTS.read_text())
        self.assertEqual([c['pass'] for c in data['criteria']],
                         [v for k, v in results['success'].items() if k[0].isdigit() and not k.endswith('detail')])
        self.assertEqual(data['overall']['model']['mae'], results['test']['overall']['model']['mae'])
        self.assertEqual(data['prospective']['state'], 'not_started')
        self.assertEqual(data['fpl_rows_available'], 0)

    def test_a_failure_skips_the_file_without_breaking_the_export(self):
        conn = MagicMock()
        conn.execute.side_effect = RuntimeError('db down')
        with tempfile.TemporaryDirectory() as out, self.assertLogs(export.log, 'ERROR'):
            export.export_fantasy(conn, out)
            self.assertFalse((Path(out) / 'fpl.json').exists())
        conn.rollback.assert_called_once()


class PredictionPayloadTests(unittest.TestCase):
    def pred(self, pid, position, **kw):
        mins = fm.minutes_expectation(0.9, 0.5, 85, 0.9, 20, 0.0)
        return dict(player_id=pid, position=position, **fm.expected_points(position, mins, kw.get('g', 0.3), 0.1, 1.2))

    def test_fpl_position_rescoring_doubles_and_order(self):
        k = KICKOFF
        fixtures = {1: (6, 10, 20, k), 2: (7, 30, 10, k + timedelta(days=7)), 3: (7, 10, 40, k + timedelta(days=9))}
        teams_out = [(fid, 10, k, [self.pred(7, 'F'), self.pred(8, 'M', g=0.05), self.pred(9, 'M')],
                      {'availability': {'8': fm.DOUBTFUL}}) for fid in (1, 2, 3)]
        doc = fs.load_params()
        # 9 isn't in FPL at the club (he has left it), so he's dropped
        out = export.fantasy_prediction_payload(fixtures, teams_out, doc, {7: ('M', 85, 'a', None, 301), 8: ('M', 50, 'd', 75)},
                                                {7: 'Striker', 8: 'Mid', 9: 'Gone'}, {10: ['Home FC', 'HOM']}, source='fpl',
                                                kits={10: ['ef0107', 'ffffff']}, owned={301: 12.5})
        self.assertEqual(out['kits'], {'10': ['ef0107', 'ffffff']})      # the club circle's colours
        self.assertEqual(out['owned'], {'301': 12.5})                     # FPL ownership, for the Own column
        self.assertEqual([g['id'] for g in out['gameweeks']], [6, 7])
        players = [dict(zip(out['fields'], r)) for r in out['players']]
        self.assertEqual([p['player'] for p in players], [7, 8])      # most total points first
        self.assertEqual((players[0]['fpl_position'], players[0]['price']), ('M', 85))
        self.assertEqual(players[1]['availability'], fm.DOUBTFUL)
        self.assertEqual((players[0]['fpl_id'], players[1]['fpl_id']), (301, None))   # FPL's id, for My team
        cells = [dict(zip(out['cell_fields'], c)) for c in out['cells'][0]]
        self.assertEqual([c['gw'] for c in cells], [0, 1, 1])         # a double gameweek keeps both matches
        self.assertEqual([c['opponent'] for c in cells], [20, 30, 40])
        # scored as FPL's MID: 5 per goal, 1 per clean sheet, not FWD's 4 and 0
        self.assertAlmostEqual(cells[0]['xp'], round(self.pred(7, 'M')['expected_points'], 2), places=2)
        self.assertGreater(cells[0]['xp'], round(self.pred(7, 'F')['expected_points'], 2))
        # the points by part add up to the total (v1.1: the six v1 parts)
        self.assertEqual(out['part_fields'], ['appearance', 'goal', 'assist', 'clean_sheet', 'goals_conceded', 'save'])
        self.assertAlmostEqual(sum(cells[0]['parts']), cells[0]['xp'], places=1)

    def test_a_likely_move_counts_in_both_weeks_by_its_chance(self):
        k = KICKOFF
        fixtures = {1: (30, 10, 20, k), 2: (32, 30, 10, k + timedelta(days=28))}
        teams_out = [(fid, 10, k, [self.pred(7, 'M')], {'availability': {}}) for fid in (1, 2)]
        out = export.fantasy_prediction_payload(fixtures, teams_out, fs.load_params(), {7: ('M', 85, 'a', None, 301)}, {7: 'Mid'},
                                                {10: ['Home FC', 'HOM']}, source='fpl', moves={1: (0.8, {32: 0.8})})
        cells = [dict(zip(out['cell_fields'], c)) for c in out['cells'][0]]
        whole = next(c for c in cells if c['opponent'] == 30)
        self.assertNotIn('chance', whole)
        stays, goes = ([c for c in cells if c['opponent'] == 20 and c['gw'] == g][0] for g in (0, 1))
        self.assertEqual((stays['chance'], goes['chance']), (0.2, 0.8))
        self.assertAlmostEqual(stays['xp'] + goes['xp'], whole['xp'], places=1)
        self.assertEqual(goes['p_clean_sheet'], whole['p_clean_sheet'])     # a chance if he plays: not shared out
        self.assertEqual(out['moves'], [{'home': 10, 'away': 20, 'gw': 30, 'chance': 0.8, 'to': [[32, 0.8]]}])

    def test_v1_5_payload_splits_goals_penalties_and_fpl_assists(self):
        doc = fs.load_params(ROOT / 'thecornerfc/fantasy_games/fantasy_params_v1_5.json')
        mins = fm.minutes_expectation(0.9, 0.5, 85, 0.9, 20, 0.0)
        pens = {'exp_pen_goals': 0.08, 'exp_pen_misses': 0.02, 'exp_fpl_pen_assists': 0.01, 'exp_fpl_other_assists': 0.04}
        extras = {'yellow90': 0.1, 'red90': 0.0, 'base_bps90': 5.0, 'penalty_saves': 0.03, 'start_minutes': 85,
                  'sub_minutes': 20, 'bonus_beta': doc['params']['bonus_beta'], 'penalties': pens,
                  'dc': doc['params']['dc'], 'cbit90': 1.0, 'fpl_dc_minutes': 0, 'fpl_dc_count': 0}
        pred = dict(player_id=7, position='F', **fm.expected_points('F', mins, 0.3, 0.1, 1.2, 2.0, extras))
        out = export.fantasy_prediction_payload({1: (6, 10, 20, KICKOFF)}, [(1, 10, KICKOFF, [pred], {'availability': {}})],
                                                doc, {7: ('M', 85, 'a', None)}, {7: 'Striker'}, {10: ['Home FC', 'HOM']}, source='fpl')
        self.assertEqual(out['part_fields'][:5], ['appearance', 'goal', 'penalty', 'assist', 'fpl_assist'])
        cell = dict(zip(out['cell_fields'], out['cells'][0][0]))
        self.assertEqual((cell['np_goals'], cell['pen_goals'], cell['goals']), (0.3, 0.08, 0.38))
        parts = dict(zip(out['part_fields'], cell['parts']))
        self.assertAlmostEqual(parts['penalty'], 5 * 0.08 - 2 * 0.02, places=2)       # rescored as FPL's MID
        self.assertAlmostEqual(sum(cell['parts']), cell['xp'], places=1)

    def test_kits_keep_valid_shirts_only(self):
        from thecornerfc.publish import site_fantasy
        conn = MagicMock()
        conn.execute.return_value = [(10, 'EF0107', 'FFFFFF'), (20, 'red', '000000'), (30, '6cabdd', None)]
        self.assertEqual(site_fantasy._kits(conn, [10, 20, 30]), {10: ['ef0107', 'ffffff'], 30: ['6cabdd', None]})

    def test_owned_comes_from_the_team_doc(self):
        from thecornerfc.publish import site_fantasy
        conn = MagicMock()
        conn.execute.return_value.fetchone.return_value = ({'1460': 40.1, '9': 'x'},)
        self.assertEqual(site_fantasy._owned(conn), {'1460': 40.1})
        conn.execute.return_value.fetchone.return_value = None
        self.assertEqual(site_fantasy._owned(conn), {})
        conn.execute.return_value.fetchone.return_value = (None,)
        self.assertEqual(site_fantasy._owned(conn), {})

    def test_prediction_export_failure_is_skipped(self):
        conn = MagicMock()
        conn.execute.side_effect = RuntimeError('db down')
        with self.assertLogs(export.log, 'ERROR'):
            export.export_fantasy_predictions(conn)
        self.assertFalse(any('fpl_owner_docs' in str(c.args[0]) for c in conn.execute.call_args_list))


if __name__ == '__main__':
    unittest.main()
