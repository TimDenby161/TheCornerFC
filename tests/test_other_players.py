"""Player stats from leagues the ranks don't cover: kept apart from fixture_players."""
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from thecornerfc import config
from thecornerfc.pipeline import ingest

ROOT = Path(__file__).resolve().parent.parent
MIGRATION = ROOT / "db/migrations/20261229_other_league_players.sql"


def match(fid, days_ago, players=True):
    line = {"games": {"minutes": 90, "substitute": False, "position": "F"}, "goals": {"total": 2}}
    return {"fixture": {"id": fid, "date": (datetime.now(timezone.utc) - timedelta(days=days_ago)).isoformat()},
            "events": [{"type": "Goal"}],
            "lineups": [{"team": {"id": 10}, "formation": "4-3-3", "startXI": [{"player": {"id": 9, "grid": "4:2"}}]}],
            "players": [{"team": {"id": 10}, "players": [{"player": {"id": 9, "name": "A"}, "statistics": [line]}]}] if players else []}


class OtherPlayersTests(unittest.TestCase):
    def run_sync(self, there, pending=(), found=()):
        conn, api, stored = mock.Mock(), mock.Mock(), {}
        conn.execute.side_effect = [mock.Mock(fetchone=lambda: (there,)), [(f,) for f in pending]]
        api.get.return_value = list(found)
        with mock.patch.object(ingest, "upsert", side_effect=lambda c, table, rows, *a, **k: stored.setdefault(table, rows)):
            ingest.sync_other_players(api, conn, [94])
        return conn, api, stored

    def test_writes_only_its_own_tables(self):
        conn, _, stored = self.run_sync("other_fixture_players_fetched", [1, 2, 3], [match(1, 1), match(2, 0, players=False), match(3, 900, players=False)])
        self.assertEqual(set(stored), {"other_fixture_players", "other_fixture_players_fetched"})
        row, = stored["other_fixture_players"]
        self.assertEqual((row["fixture_id"], row["player_id"], row["goals"], row["started"], row["role"]), (1, 9, 2, True, "ST"))
        # a match just played with no players yet is asked for again; an old one isn't
        self.assertEqual([r["fixture_id"] for r in stored["other_fixture_players_fetched"]], [1, 3])
        self.assertEqual(conn.execute.call_count, 2)       # and fixtures is never marked

    def test_does_nothing_before_the_migration(self):
        _, api, stored = self.run_sync(None)
        api.get.assert_not_called()
        self.assertEqual(stored, {})

    def test_the_leagues_are_not_the_ranks_own(self):
        self.assertEqual(len(set(config.OTHER_PLAYER_LEAGUES)), 29)
        self.assertFalse(set(config.OTHER_PLAYER_LEAGUES) & set(config.MATCH_PLAYER_LEAGUES))

    def test_no_model_or_page_reads_them(self):
        readers = [p.name for p in (ROOT / "thecornerfc").rglob("*.py") if p.name != "config.py" and "other_fixture_players" in p.read_text()]
        self.assertEqual(readers, ["ingest.py"])

    def test_the_migration_is_in_the_schema(self):
        self.assertIn(MIGRATION.read_text(), (ROOT / "db/schema.sql").read_text())


if __name__ == "__main__":
    unittest.main()
