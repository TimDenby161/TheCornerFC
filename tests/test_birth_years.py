import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from thecornerfc.pipeline import ingest
from thecornerfc.publish.site_players import export_birth_years

ROOT = Path(__file__).resolve().parents[1]


class Conn:
    """Answers by a piece of the SQL, and keeps what was asked."""
    def __init__(self, column, answers=()):
        self.column, self.answers, self.asked = column, dict(answers), []

    def execute(self, sql, args=None):
        self.asked.append((sql, args))
        rows = ([(1,)] if self.column else []) if "information_schema" in sql else \
            next((r for part, r in self.answers.items() if part in sql), [])
        return Rows(rows)

    def commit(self):
        pass


class Rows(list):
    def fetchone(self):
        return self[0] if self else None

    def fetchall(self):
        return list(self)


class BirthYearsTests(unittest.TestCase):
    def export(self, column):
        conn = Conn(column, {"from players": [(7, 2005), (9, 2008)], "from team_squads": [(11, 2006)]})
        with tempfile.TemporaryDirectory() as out:
            export_birth_years(conn, {7: {}, 9: {}, 11: {}}, Path(out))
            return conn, json.loads((Path(out) / "born.json").read_text())

    def test_writes_the_year_of_young_players_and_the_two_a_squad_age_allows(self):
        conn, doc = self.export(column=True)
        self.assertEqual(doc, {"years": {"7": 2005, "9": 2008}, "between": {"11": [2005, 2006]}})
        self.assertEqual(conn.asked[0][1], [[7, 9, 11], 23])

    def test_works_before_the_migration(self):
        conn, doc = self.export(column=False)
        self.assertEqual(doc, {"years": {"7": 2005, "9": 2008}, "between": {}})
        self.assertFalse([sql for sql, _ in conn.asked if "from team_squads" in sql])

    def test_the_migration_is_in_the_schema(self):
        self.assertIn((ROOT / "db/migrations/20261224_squad_ages.sql").read_text(), (ROOT / "db/schema.sql").read_text())


class SquadAgeTests(unittest.TestCase):
    def sync(self, column):
        conn = Conn(column, {"select player_id from players": [(1,), (2,), (3,)]})
        api = Mock()
        api.get.return_value = [{"players": [{"id": 1, "name": "A", "age": 19}, {"id": 2, "name": "B", "age": 0},
                                             {"id": 3, "name": "C", "age": None}]}]
        with patch.object(ingest, "_current_player_league_teams", return_value=[42]), \
                patch.object(ingest.squad_evidence, "capture_squad"):
            ingest.sync_squads(api, conn)
        api.get.assert_called_once_with("players/squads", team=42)
        return next((sql, args) for sql, args in conn.asked if sql.startswith("insert into team_squads"))

    def test_keeps_a_believable_age(self):
        sql, (team, ids, ages) = self.sync(column=True)
        self.assertIn("(team_id, player_id, age)", sql)
        self.assertEqual((team, dict(zip(ids, ages))), (42, {1: 19, 2: None, 3: None}))

    def test_stores_the_squad_without_the_column(self):
        sql, (team, ids) = self.sync(column=False)
        self.assertNotIn("age", sql)
        self.assertEqual((team, sorted(ids)), (42, [1, 2, 3]))
