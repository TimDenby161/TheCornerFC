from datetime import datetime, timezone
from unittest import TestCase
from unittest.mock import Mock

from thecornerfc.fantasy_games.fantasy_record import record


class FantasyRecordTests(TestCase):
    def test_pending_missing_and_zero_are_distinct(self):
        conn = Mock()
        captured = datetime(2026, 10, 1, tzinfo=timezone.utc)
        conn.execute.return_value = [
            (3, captured, False, 1, 'One', 'MID', 3.14159, 77.4, None, None),
            (2, captured, True, 1, 'One', 'MID', 2.5, 80, 0, 0),
            (2, captured, True, 2, 'Two', 'DEF', 1.1, None, None, None),
        ]
        pending, final = record(conn, 2026)['weeks']
        self.assertFalse(pending['final'])
        self.assertEqual(pending['rows'][0][3:], [3.14, 77, None, None])
        self.assertTrue(final['final'])
        self.assertEqual(final['rows'][0][-2:], [0, 0])
        self.assertEqual(final['rows'][1][-2:], [None, None])
