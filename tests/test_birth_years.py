import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from thecornerfc.publish.site_players import export_birth_years


class BirthYearsTests(unittest.TestCase):
    def test_writes_the_year_of_young_listed_players_only(self):
        conn = Mock()
        conn.execute.return_value = [(7, 2005), (9, 2008)]
        with tempfile.TemporaryDirectory() as out:
            export_birth_years(conn, {7: {}, 9: {}, 11: {}}, Path(out))
            self.assertEqual(json.loads((Path(out) / "born.json").read_text()), {"years": {"7": 2005, "9": 2008}})
        sql, args = conn.execute.call_args.args
        self.assertIn("between 14 and %s", sql)
        self.assertEqual(args, [[7, 9, 11], 23])
