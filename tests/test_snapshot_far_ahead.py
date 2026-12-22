"""The far-ahead snapshot throttle and the one-off thinning (T-142)."""
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import unittest
import uuid

ROOT = Path(__file__).resolve().parents[1]
MIGRATIONS = ROOT / 'db/migrations'
THROTTLE = MIGRATIONS / '20261214_snapshot_far_ahead_throttle.sql'
CLEANUP = MIGRATIONS / '20261214_snapshot_far_ahead_cleanup.sql'
ACROSS = MIGRATIONS / '20261214_snapshot_far_ahead_across_versions.sql'
MONTHLY = MIGRATIONS / '20261214_snapshot_monthly_far_ahead.sql'
ANY_VERSION = MIGRATIONS / '20261222_snapshot_far_ahead_any_version.sql'
MATCH, MATCH2, LINEUP, MATCH3, LINEUP2 = ('mv_' + c * 64 for c in 'abcde')


class SchemaCopyTests(unittest.TestCase):
    def test_both_migrations_are_in_the_schema_word_for_word(self):
        schema = (ROOT / 'db/schema.sql').read_text()
        self.assertIn(THROTTLE.read_text(), schema)
        self.assertIn(CLEANUP.read_text(), schema)
        self.assertIn(ACROSS.read_text(), schema)
        self.assertIn(MONTHLY.read_text(), schema)
        self.assertIn(ANY_VERSION.read_text(), schema)

    def test_cleanup_turns_each_guard_back_on(self):
        for sql in (CLEANUP.read_text(), ACROSS.read_text(), MONTHLY.read_text(), ANY_VERSION.read_text()):
            self.assert_guards_back_on(sql)

    def assert_guards_back_on(self, sql):
        for guard, table in (('match_snapshots_guard', 'match_prediction_snapshots'),
                             ('lineup_prediction_guard', 'lineup_prediction_snapshots')):
            self.assertIn(f'ALTER TABLE {table} DISABLE TRIGGER {guard};', sql)
            self.assertIn(f'ALTER TABLE {table} ENABLE TRIGGER {guard};', sql)
        self.assertTrue(sql.rstrip().endswith('COMMIT;'))


# Run only against an explicitly supplied disposable PostgreSQL test database.
@unittest.skipUnless(os.getenv('MODEL_VERSION_TEST_DSN'), 'Requires disposable PostgreSQL test database')
class FarAheadPostgresTests(unittest.TestCase):
    def setUp(self):
        import psycopg
        self.conn = psycopg.connect(os.environ['MODEL_VERSION_TEST_DSN'])
        self.addCleanup(self.conn.close)
        self.addCleanup(self.conn.rollback)
        schema = 'far_ahead_test_' + uuid.uuid4().hex
        self.conn.execute(f'CREATE SCHEMA {schema}')
        self.conn.execute(f'SET LOCAL search_path TO {schema}')
        for name in ('20260926_model_versions.sql', '20260926_match_prediction_snapshots.sql',
                     '20260926_lineup_snapshots.sql'):
            self.conn.execute((MIGRATIONS / name).read_text())
        for version, model_type in ((MATCH, 'match'), (MATCH2, 'match'), (MATCH3, 'match'),
                                    (LINEUP, 'lineup'), (LINEUP2, 'lineup')):
            self.conn.execute("INSERT INTO model_versions (model_version_id, model_type, version_name) "
                              "VALUES (%s, %s, 'test')", [version, model_type])
        self.now = datetime.now(timezone.utc)
        self.n = 0
        # The function's search_path is pinned to public; here the tables are in this schema.
        self.throttle = THROTTLE.read_text().replace('public, pg_temp', f'{schema}, pg_temp')
        self.monthly = (MONTHLY.read_text().replace('public, pg_temp', f'{schema}, pg_temp')
                        .replace('BEGIN;', '').replace('COMMIT;', ''))
        self.any_version = (ANY_VERSION.read_text().replace('public, pg_temp', f'{schema}, pg_temp')
                            .replace('BEGIN;', '').replace('COMMIT;', ''))

    def match(self, captured, kickoff, version=None, fixture=1):
        self.n += 1
        self.conn.execute(
            "INSERT INTO match_prediction_snapshots (fixture_id, league_id, home_team_id, away_team_id, "
            "model_version_id, source, captured_at, effective_at, model_reference_at, seconds_to_kickoff, "
            "p_home, p_draw, p_away, home_xg, away_xg, exp_diff, likely_score, p_over25, p_btts, inputs, content_hash) "
            "VALUES (%s, 39, 10, 20, %s, 'prospective', %s, %s, %s, %s, 0.5, 0.3, 0.2, 1.5, 1.0, 0.5, '1-0', 0.5, 0.5, "
            "'{}'::jsonb, %s) ON CONFLICT DO NOTHING",
            [fixture, version or MATCH, captured, kickoff, captured, (kickoff - captured).total_seconds(), f'h{self.n}'])

    def lineup(self, captured, kickoff, team=10, version=None):
        self.n += 1
        self.conn.execute(
            "INSERT INTO lineup_prediction_snapshots (fixture_id, team_id, model_version_id, source, captured_at, "
            "effective_at, seconds_to_kickoff, players, selection_inputs, availability, content_hash) "
            "VALUES (1, %s, %s, 'prospective', %s, %s, %s, '[]', '{}', '{}', %s) ON CONFLICT DO NOTHING",
            [team, version or LINEUP, captured, kickoff, (kickoff - captured).total_seconds(), f'h{self.n}'])

    def count(self, table):
        return self.conn.execute(f'SELECT count(*) FROM {table}').fetchone()[0]

    def nightly(self, write, kickoff, days):
        """One snapshot a night for `days` nights, ending tonight; returns the capture times."""
        times = [self.now - timedelta(days=days - 1 - d) for d in range(days)]
        for t in times:
            write(t, kickoff)
        return times

    def test_throttle_keeps_one_a_week_far_ahead_and_every_night_near_kickoff(self):
        self.conn.execute(self.throttle)
        self.conn.execute(self.throttle)  # repeatable
        # A match 100 days away, snapshotted for 28 nights: from 127 to 100 days ahead.
        self.nightly(self.match, self.now + timedelta(days=100), 28)
        self.assertEqual(self.count('match_prediction_snapshots'), 4)
        # A match 30 days away is inside the site's 60 days: every night is kept.
        self.nightly(lambda c, k: self.match(c, k, fixture=2), self.now + timedelta(days=30), 10)
        self.assertEqual(self.count('match_prediction_snapshots'), 14)
        # A new model version always gets its first snapshot.
        self.match(self.now, self.now + timedelta(days=100), version=MATCH2)
        self.assertEqual(self.count('match_prediction_snapshots'), 15)
        # Line-ups 21 to 8 days ahead: one of the seven nights past 14 days, all seven within them.
        self.nightly(self.lineup, self.now + timedelta(days=8), 14)
        self.assertEqual(self.count('lineup_prediction_snapshots'), 1 + 7)
        # The guards still refuse a delete.
        import psycopg
        with self.assertRaises(psycopg.errors.RaiseException):
            with self.conn.transaction():
                self.conn.execute('DELETE FROM match_prediction_snapshots')

    def backdate(self):
        """The guards stamp created_at with the insert time; a real nightly row is made when captured."""
        for table, guard in (('match_prediction_snapshots', 'match_snapshots_guard'),
                             ('lineup_prediction_snapshots', 'lineup_prediction_guard')):
            self.conn.execute(f'ALTER TABLE {table} DISABLE TRIGGER {guard}')
            self.conn.execute(f'UPDATE {table} SET created_at = captured_at')
            self.conn.execute(f'ALTER TABLE {table} ENABLE TRIGGER {guard}')

    def test_cleanup_keeps_earliest_weekly_newest_and_everything_near_kickoff(self):
        kickoff = self.now + timedelta(days=2)
        times = self.nightly(self.match, kickoff, 40)  # from 41 to 2 days ahead
        self.nightly(self.lineup, kickoff, 40)
        before = self.count('match_prediction_snapshots')
        near = sum(1 for t in times if kickoff - t <= timedelta(days=14))
        ids = [r[0] for r in self.conn.execute(
            'SELECT snapshot_id FROM match_prediction_snapshots ORDER BY captured_at')]
        self.backdate()
        cleanup = CLEANUP.read_text().replace('BEGIN;', '').replace('COMMIT;', '')
        self.conn.execute(cleanup)
        kept = {r[0] for r in self.conn.execute('SELECT snapshot_id FROM match_prediction_snapshots')}
        self.assertIn(ids[0], kept)    # the earliest (P7)
        self.assertIn(ids[-1], kept)   # the newest (the site, the evaluations)
        self.assertTrue(all(i in kept for i, t in zip(ids, times) if kickoff - t <= timedelta(days=14)))
        far = len(kept) - near
        self.assertGreater(before, len(kept))
        self.assertLessEqual(far, 1 + 4)  # the earliest and at most one per week of 27 far days
        self.assertEqual(self.count('lineup_prediction_snapshots'), len(kept))
        self.conn.execute(cleanup)  # repeatable: a second run deletes nothing more
        self.assertEqual(self.count('match_prediction_snapshots'), len(kept))
        import psycopg
        with self.assertRaises(psycopg.errors.RaiseException):
            with self.conn.transaction():
                self.conn.execute('DELETE FROM lineup_prediction_snapshots')

    def test_second_pass_thins_across_versions_and_keeps_what_the_readers_take(self):
        kickoff = self.now + timedelta(days=2)
        days = 40  # from 41 to 2 days ahead, the version changing every night as commits did
        times = [self.now - timedelta(days=days - 1 - d) for d in range(days)]
        versions = [(MATCH, MATCH2, MATCH3)[d % 3] for d in range(days)]
        for t, v in zip(times, versions):
            self.match(t, kickoff, version=v)
            self.lineup(t, kickoff, version=(LINEUP, LINEUP2)[times.index(t) % 2])
        ids = [r[0] for r in self.conn.execute(
            'SELECT snapshot_id FROM match_prediction_snapshots ORDER BY captured_at')]
        near = sum(1 for t in times if kickoff - t <= timedelta(days=14))
        self.backdate()
        self.conn.execute(CLEANUP.read_text().replace('BEGIN;', '').replace('COMMIT;', ''))
        after_first = self.count('match_prediction_snapshots')
        across = ACROSS.read_text().replace('BEGIN;', '').replace('COMMIT;', '')
        self.conn.execute(across)
        kept = {r[0] for r in self.conn.execute('SELECT snapshot_id FROM match_prediction_snapshots')}
        self.assertLess(len(kept), after_first)  # the per-version pass left more behind
        self.assertIn(ids[0], kept)    # the earliest of the fixture, whatever its version (P7)
        self.assertIn(ids[-1], kept)   # the newest (the site, the evaluations, P13 to P19)
        self.assertTrue(all(i in kept for i, t in zip(ids, times) if kickoff - t <= timedelta(days=14)))
        self.assertLessEqual(len(kept) - near, 1 + 4)
        self.assertEqual(self.count('lineup_prediction_snapshots'), len(kept))
        self.conn.execute(across)  # repeatable
        self.assertEqual(self.count('match_prediction_snapshots'), len(kept))
        import psycopg
        with self.assertRaises(psycopg.errors.RaiseException):
            with self.conn.transaction():
                self.conn.execute('DELETE FROM match_prediction_snapshots')

    def test_monthly_throttle_far_out_weekly_line_ups_and_every_night_near(self):
        self.conn.execute(self.throttle)
        self.conn.execute(self.monthly)
        self.conn.execute(self.monthly)  # repeatable
        # A match 100 days away for 70 nights (169 to 100 days ahead): one each 30 days.
        self.nightly(self.match, self.now + timedelta(days=100), 70)
        self.assertEqual(self.count('match_prediction_snapshots'), 3)
        # A match 50 days away is inside the site's 60 days: every night.
        self.nightly(lambda c, k: self.match(c, k, fixture=2), self.now + timedelta(days=50), 10)
        self.assertEqual(self.count('match_prediction_snapshots'), 13)
        # A line-up 70 nights to 5 days ahead (74 to 5 days): months past 60, weeks to 14, then nightly.
        times = self.nightly(self.lineup, self.now + timedelta(days=5), 70)
        kickoff = self.now + timedelta(days=5)
        written = {r[0] for r in self.conn.execute('SELECT captured_at FROM lineup_prediction_snapshots')}
        near = [t for t in times if kickoff - t <= timedelta(days=14)]
        self.assertTrue(all(t in written for t in near))
        self.assertEqual(len(written) - len(near), 1 + 7)  # 74 days: 1 monthly, then 46 to 15 days: 7 weekly

    def test_monthly_cleanup_keeps_earliest_newest_near_and_one_a_month_far_out(self):
        kickoff = self.now + timedelta(days=3)
        days = 150  # 152 to 3 days ahead
        times = self.nightly(self.match, kickoff, days)
        self.nightly(self.lineup, kickoff, days)
        self.backdate()
        ids = [r[0] for r in self.conn.execute(
            'SELECT snapshot_id FROM match_prediction_snapshots ORDER BY captured_at')]
        self.conn.execute(self.monthly)
        kept = {r[0] for r in self.conn.execute('SELECT snapshot_id FROM match_prediction_snapshots')}
        self.assertIn(ids[0], kept)
        self.assertIn(ids[-1], kept)
        self.assertTrue(all(i in kept for i, t in zip(ids, times) if kickoff - t <= timedelta(days=14)))
        beyond = [i for i, t in zip(ids, times) if kickoff - t > timedelta(days=60)]
        middle = [i for i, t in zip(ids, times) if timedelta(days=14) < kickoff - t <= timedelta(days=60)]
        self.assertLessEqual(len(kept.intersection(beyond)), 1 + 4)   # the earliest and one per 30 of 92 days
        self.assertLessEqual(len(kept.intersection(middle)), 7 + 1)   # one a week of 46 days
        self.assertEqual(self.count('lineup_prediction_snapshots'), len(kept))
        self.conn.execute(self.monthly)  # repeatable
        self.assertEqual(self.count('match_prediction_snapshots'), len(kept))
        import psycopg
        for table in ('match_prediction_snapshots', 'lineup_prediction_snapshots'):
            with self.assertRaises(psycopg.errors.RaiseException):
                with self.conn.transaction():
                    self.conn.execute(f'DELETE FROM {table}')

    def test_any_version_throttle_skips_new_versions_far_out_but_not_another_model(self):
        self.conn.execute(self.throttle)
        self.conn.execute(self.monthly)
        self.conn.execute(self.any_version)
        self.conn.execute(self.any_version)  # repeatable
        far = self.now + timedelta(days=100)
        # Three versions of one model, one a night, 100 days out: only the first is written.
        for d, v in enumerate((MATCH, MATCH2, MATCH3)):
            self.match(self.now - timedelta(days=2 - d), far, version=v)
        self.assertEqual(self.count('match_prediction_snapshots'), 1)
        # Another model (the national one, say) keeps its own.
        other = 'mv_' + 'f' * 64
        self.conn.execute("INSERT INTO model_versions (model_version_id, model_type, version_name) "
                          "VALUES (%s, 'match', 'other')", [other])
        self.match(self.now, far, version=other)
        self.assertEqual(self.count('match_prediction_snapshots'), 2)
        # Inside the site's 60 days a new version is written every night as before.
        near = self.now + timedelta(days=30)
        for d, v in enumerate((MATCH, MATCH2, MATCH3)):
            self.match(self.now - timedelta(days=2 - d), near, version=v, fixture=2)
        self.assertEqual(self.count('match_prediction_snapshots'), 5)
        # Line-ups 100 days out: a new version is skipped; 30 days out, each version gets its first.
        self.lineup(self.now - timedelta(days=1), far)
        self.lineup(self.now, far, version=LINEUP2)
        self.assertEqual(self.count('lineup_prediction_snapshots'), 1)
        self.lineup(self.now - timedelta(days=1), near, team=20)
        self.lineup(self.now, near, team=20, version=LINEUP2)
        self.assertEqual(self.count('lineup_prediction_snapshots'), 3)

    def test_any_version_cleanup_keeps_each_models_earliest_and_one_a_month(self):
        kickoff = self.now + timedelta(days=3)
        days = 150
        times = [self.now - timedelta(days=days - 1 - d) for d in range(days)]
        other = 'mv_' + 'f' * 64
        self.conn.execute("INSERT INTO model_versions (model_version_id, model_type, version_name) "
                          "VALUES (%s, 'lineup', 'other')", [other])
        for d, t in enumerate(times):
            self.match(t, kickoff, version=(MATCH, MATCH2, MATCH3)[d % 3])
            self.lineup(t, kickoff, version=(LINEUP, LINEUP2)[d % 2])
            self.lineup(t, kickoff, version=other)
        self.backdate()
        ids = [r[0] for r in self.conn.execute(
            'SELECT snapshot_id FROM match_prediction_snapshots ORDER BY captured_at')]
        self.conn.execute(self.any_version)
        kept = {r[0] for r in self.conn.execute('SELECT snapshot_id FROM match_prediction_snapshots')}
        self.assertIn(ids[0], kept)
        self.assertIn(ids[-1], kept)
        self.assertTrue(all(i in kept for i, t in zip(ids, times) if kickoff - t <= timedelta(days=14)))
        beyond = [i for i, t in zip(ids, times) if kickoff - t > timedelta(days=60)]
        self.assertLessEqual(len(kept.intersection(beyond)), 1 + 4)
        # each line-up model keeps its own: twice the match rows
        self.assertEqual(self.count('lineup_prediction_snapshots'), 2 * len(kept))
        self.conn.execute(self.any_version)  # repeatable
        self.assertEqual(self.count('match_prediction_snapshots'), len(kept))
        import psycopg
        for table in ('match_prediction_snapshots', 'lineup_prediction_snapshots'):
            with self.assertRaises(psycopg.errors.RaiseException):
                with self.conn.transaction():
                    self.conn.execute(f'DELETE FROM {table}')


if __name__ == '__main__':
    unittest.main()
