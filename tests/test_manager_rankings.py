"""The Managers page's ranking (site_clubs.manager_table, export_managers): each current
manager by his club's move in strength since he took over, less his league's own drift."""
import json
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock, patch

from thecornerfc.publish import site_clubs
from thecornerfc.publish.site_clubs import (
    MANAGER_BURN_IN, MANAGER_FIELDS, MANAGER_MIN_MATCHES, MANAGER_SMOOTH, export_managers, manager_table,
)

NOW = datetime(2026, 12, 20, tzinfo=timezone.utc)
START = datetime(2024, 8, 3, 15, tzinfo=timezone.utc)
LEAGUE, CUP = 39, 45


def club(team, ratings, start=START, league=LEAGUE, results=None):
    """rank_history() rows for one club, a match a week from `start`, with the rating after each
    match from `ratings` (going in: the one before, or the first)."""
    rows = []
    for n, after in enumerate(ratings):
        before = ratings[n - 1] if n else after
        hg, ag = (results or {}).get(n, (1, 1))
        rows.append((1000 * team + n, team, n + 1, start + timedelta(weeks=n), True, 0, before, after,
                     None, hg, ag, league, None, None, None, None, None))
    return rows


def at(row, field):
    return row[MANAGER_FIELDS.index(field)]


class ManagerTableTests(unittest.TestCase):
    def setUp(self):
        self.n = 120                                  # matches each club has played, the last ~ last week
        self.start = NOW - timedelta(weeks=self.n - 1, days=1)

    def flat(self, team, level=1000.0):
        return club(team, [level] * self.n, start=self.start)

    def league_of(self, *teams):
        return [r for t in teams for r in self.flat(t)]

    def test_the_change_is_the_smoothed_move_less_the_league_drift(self):
        took_over = 80                                # he takes over at match 80: 1000 before, 1100 after
        ratings = [1000.0] * took_over + [1100.0] * (self.n - took_over)
        peers = [club(t, [1000.0] * took_over + [1010.0] * (self.n - took_over), start=self.start)
                 for t in (2, 3, 4)]
        rows = club(1, ratings, start=self.start) + [r for p in peers for r in p]
        since = (self.start + timedelta(weeks=took_over)).date()
        [m] = manager_table(rows, {1: (7, "A. Manager", since)}, {LEAGUE}, NOW)
        self.assertEqual(at(m, "matches"), self.n - took_over)
        self.assertEqual(at(m, "start"), 1000.0)
        self.assertEqual(at(m, "now"), 1100.0)
        self.assertEqual(at(m, "change"), 100.0)
        self.assertEqual(at(m, "league_change"), 10.0)
        self.assertEqual(at(m, "adjusted"), 90.0)
        self.assertEqual(at(m, "since"), since.isoformat())
        self.assertEqual(at(m, "league"), LEAGUE)
        self.assertIsNone(at(m, "from"))              # measured from his first match

    def test_each_end_is_an_average_not_one_match(self):
        # one freak result going in and one in his latest match barely move the figure
        ratings = [1000.0] * self.n
        ratings[59], ratings[-1] = 900.0, 1200.0
        since = (self.start + timedelta(weeks=60)).date()
        [m] = manager_table(club(1, ratings, start=self.start), {1: (7, "A", since)}, {LEAGUE}, NOW)
        self.assertEqual(at(m, "start"), round(1000 - 100 / MANAGER_SMOOTH, 1))
        self.assertEqual(at(m, "now"), round(1000 + 200 / MANAGER_SMOOTH, 1))
        self.assertIsNone(at(m, "league_change"))     # no other club in the league
        self.assertEqual(at(m, "adjusted"), at(m, "change"))

    def test_short_spells_are_left_out(self):
        since = (self.start + timedelta(weeks=self.n - MANAGER_MIN_MATCHES + 1)).date()
        self.assertEqual(manager_table(self.flat(1), {1: (7, "A", since)}, {LEAGUE}, NOW), [])
        since = (self.start + timedelta(weeks=self.n - MANAGER_MIN_MATCHES)).date()
        self.assertEqual(len(manager_table(self.flat(1), {1: (7, "A", since)}, {LEAGUE}, NOW)), 1)

    def test_a_spell_from_before_the_ratings_settled_is_measured_after_the_burn_in(self):
        ratings = [1150.0 - n for n in range(self.n)]  # falling from its league's starting level
        [m] = manager_table(club(1, ratings, start=self.start), {1: (7, "A", date(2015, 7, 1))}, {LEAGUE}, NOW)
        self.assertEqual(at(m, "matches"), self.n)    # every match was his
        self.assertEqual(at(m, "from"), (self.start + timedelta(weeks=MANAGER_BURN_IN)).date().isoformat())
        self.assertEqual(at(m, "since"), "2015-07-01")
        self.assertLess(at(m, "start"), 1150 - MANAGER_BURN_IN + MANAGER_SMOOTH)

    def test_peers_still_settling_are_not_counted(self):
        took_over = 60
        new_club = club(5, [1300.0] * 50, start=NOW - timedelta(weeks=50))   # joined the data late
        rows = self.league_of(1, 2, 3, 4) + new_club
        since = (self.start + timedelta(weeks=took_over)).date()
        [m] = manager_table(rows, {1: (7, "A", since)}, {LEAGUE}, NOW)
        self.assertEqual(at(m, "league_change"), 0.0)

    def test_the_league_is_the_latest_league_not_a_cup(self):
        rows = self.flat(1)
        last = list(rows[-1])
        last[11] = CUP
        rows[-1] = tuple(last)
        since = (self.start + timedelta(weeks=60)).date()
        [m] = manager_table(rows, {1: (7, "A", since)}, {LEAGUE}, NOW)
        self.assertEqual(at(m, "league"), LEAGUE)

    def test_record_counts_from_the_clubs_side(self):
        results = {self.n - 1: (2, 0), self.n - 2: (0, 3), self.n - 3: (1, 1)}
        rows = club(1, [1000.0] * self.n, start=self.start, results=results)
        rows[-2] = rows[-2][:4] + (False,) + rows[-2][5:]     # away: 0-3 is a win
        since = (self.start + timedelta(weeks=self.n - MANAGER_MIN_MATCHES)).date()
        [m] = manager_table(rows, {1: (7, "A", since)}, {LEAGUE}, NOW)
        self.assertEqual((at(m, "w"), at(m, "d"), at(m, "l")), (2, MANAGER_MIN_MATCHES - 2, 0))

    def test_idle_clubs_unnamed_and_undated_managers_are_left_out(self):
        idle = club(1, [1000.0] * self.n, start=self.start - timedelta(weeks=30))
        since = (self.start + timedelta(weeks=10)).date()
        self.assertEqual(manager_table(idle, {1: (7, "A", since)}, {LEAGUE}, NOW), [])
        self.assertEqual(manager_table(self.flat(1), {1: (7, None, since)}, {LEAGUE}, NOW), [])
        self.assertEqual(manager_table(self.flat(1), {1: (7, "A", None)}, {LEAGUE}, NOW), [])
        self.assertEqual(manager_table(self.flat(1), {2: (7, "A", since)}, {LEAGUE}, NOW), [])

    def test_best_first(self):
        up = [1000.0] * 60 + [1050.0] * (self.n - 60)
        down = [1000.0] * 60 + [950.0] * (self.n - 60)
        rows = club(1, down, start=self.start) + club(2, up, start=self.start)
        since = (self.start + timedelta(weeks=60)).date()
        table = manager_table(rows, {1: (7, "Down", since), 2: (8, "Up", since)}, {LEAGUE}, NOW)
        self.assertEqual([at(m, "name") for m in table], ["Up", "Down"])
        self.assertEqual([at(m, "adjusted") for m in table], [50.0, -50.0])


class ExportManagersTests(unittest.TestCase):
    def conn(self, coaches):
        conn = Mock()
        conn.execute.side_effect = lambda sql, *a: coaches if "team_coaches" in sql else [(LEAGUE,)]
        return conn

    def test_writes_the_file_and_leaves_out_suppressed_coaches(self):
        n = 100
        start = NOW - timedelta(weeks=n - 1, days=1)
        rows = club(1, [1000.0] * n, start=start) + club(2, [1000.0] * n, start=start)
        since = (start + timedelta(weeks=50)).date()
        conn = self.conn([(1, 7, "Kept", since), (2, 8, "Removed on request", since)])
        with tempfile.TemporaryDirectory() as out, \
                patch("thecornerfc.privacy.suppression.load", return_value={"players": set(), "coaches": {8}}):
            export_managers(conn, Path(out), rows, NOW)
            doc = json.loads((Path(out) / "managers.json").read_text())
        self.assertEqual(doc["fields"], MANAGER_FIELDS)
        self.assertEqual(doc["min_matches"], MANAGER_MIN_MATCHES)
        self.assertEqual([m[MANAGER_FIELDS.index("name")] for m in doc["managers"]], ["Kept"])

    def test_a_failure_keeps_the_last_file(self):
        conn = Mock()
        conn.execute.side_effect = RuntimeError("down")
        with tempfile.TemporaryDirectory() as old, tempfile.TemporaryDirectory() as out:
            (Path(old) / "managers.json").write_text('{"managers":[]}')
            with patch.object(site_clubs, "OUT_DIR", Path(old)), self.assertLogs(site_clubs.log, "ERROR"):
                export_managers(conn, Path(out), [], NOW)
            self.assertEqual((Path(out) / "managers.json").read_text(), '{"managers":[]}')
        conn.rollback.assert_called_once()


if __name__ == "__main__":
    unittest.main()
