import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from thecornerfc.pipeline import ingest
from thecornerfc.publish.site_penalties import tally


def app(fixture, team, player, minutes=90, started=True, position="F", season=2026, league=39):
    return (fixture, team, player, minutes, started, position, None, None, season, league, "FT")


APPS = [app(1, 10, 100), app(1, 10, 101, position="G"), app(1, 20, 200, position="G", minutes=60),
        app(1, 20, 201, position="G", minutes=30, started=False),
        app(2, 10, 100, season=2025), app(2, 20, 200, season=2025, position="G")]
ALL = {(39, 2026), (39, 2025)}


class LocalReadTests(unittest.TestCase):
    def test_the_migration_is_in_the_schema(self):
        db = Path(__file__).resolve().parents[1] / 'db'
        self.assertIn((db / 'migrations/20261231_fixture_events_local.sql').read_text(), (db / 'schema.sql').read_text())


class TallyTests(unittest.TestCase):
    def test_takers_and_the_keeper_in_goal_at_the_time(self):
        out = tally([(1, 10, 100, True, 30), (1, 10, 100, False, 75), (2, 10, 100, True, 5)], APPS, ALL)
        self.assertEqual(out[100], {"taken": [[2026, 1, 1], [2025, 1, 0]]})
        self.assertEqual(out[200], {"saved": [[2026, 1, 0], [2025, 1, 0]]})
        self.assertNotIn(101, out)
        self.assertNotIn(201, out)          # a miss in the events may be off target: saves come from his stats

    def test_a_removed_taker_still_counts_against_the_keeper(self):
        out = tally([(1, 10, None, True, 30)], APPS, ALL)
        self.assertEqual(out, {200: {"saved": [[2026, 1, 0]]}})

    def test_saves_come_from_the_keepers_stats_events_or_not(self):
        out = tally([(1, 10, 100, True, 30)], APPS, ALL, [(1, 200, 1), (2, 200, 2), (9, 200, 1)])
        self.assertEqual(out[200], {"saved": [[2026, 2, 1], [2025, 2, 2]]})

    def test_no_count_until_all_his_seasons_are_in(self):
        out = tally([(1, 10, 100, True, 75)], APPS, {(39, 2026)})
        self.assertEqual(out, {201: {"saved": [[2026, 1, 0]]}})


class BackfillTests(unittest.TestCase):
    def test_it_stores_events_only_and_saves_after_each_call(self):
        conn, api = Mock(), Mock()
        found = Mock()
        found.fetchone.return_value = ("fixture_events",)
        conn.execute.side_effect = [found, [(i,) for i in range(21)]]
        api.get.side_effect = [[{"fixture": {"id": 0}, "events": [{"type": "Goal", "detail": "Penalty"}]},
                                {"fixture": {"id": 1}, "events": []}], []]
        with patch.object(ingest, "_store_events") as store, patch.object(ingest, "upsert") as upsert:
            ingest.sync_match_events(api, conn, [39])
        self.assertEqual(api.get.call_count, 2)
        self.assertEqual(store.call_args_list[0].args[1], [0])
        self.assertEqual(store.call_args_list[0].args[2][0]["detail"], "Penalty")
        self.assertEqual(conn.commit.call_count, 2)
        upsert.assert_not_called()


if __name__ == "__main__":
    unittest.main()
