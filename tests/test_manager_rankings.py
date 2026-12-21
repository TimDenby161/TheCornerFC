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
    MANAGER_BURN_IN, MANAGER_FIELDS, MANAGER_HALF_LIFE, MANAGER_LIFT_WEIGHT, MANAGER_MIN_MATCHES,
    MANAGER_SMOOTH, export_managers, manager_table,
)

ROOT = Path(__file__).resolve().parents[1]
MIGRATION = ROOT / "db/migrations/20261221_coach_careers.sql"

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


class CareerTests(unittest.TestCase):
    """manager_careers through manager_table: each manager on every spell we can rate."""
    def setUp(self):
        self.n = 160
        self.start = NOW - timedelta(weeks=self.n - 1, days=1)
        self.kicks = [self.start + timedelta(weeks=k) for k in range(self.n)]

    def club(self, team, level, step=0.0):
        """A club flat at `level` for the burn-in, then moving `step` a match."""
        return club(team, [level + max(0, k - MANAGER_BURN_IN) * step for k in range(self.n)], start=self.start)

    def lineups(self, team, coach, first, last):
        return [(team, self.kicks[k], coach) for k in range(first, last + 1)]

    def test_a_good_job_at_a_top_club_beats_a_great_one_at_a_small_club(self):
        rows = self.club(1, 1100.0) + self.club(2, 800.0, step=2.0)     # 2: +240 over his spell
        since = (self.start + timedelta(weeks=40)).date()
        table = manager_table(rows, {1: (7, "Top", since), 2: (8, "Small", since)}, {LEAGUE}, NOW)
        self.assertEqual([at(m, "name") for m in table], ["Top", "Small"])
        top, small = table
        self.assertEqual(at(top, "rating"), 1100.0)
        self.assertGreater(at(small, "adjusted"), at(top, "adjusted"))    # the other sort still says so
        level, lift = at(small, "level"), at(small, "spells")[0][6]
        self.assertAlmostEqual(at(small, "rating"), level + MANAGER_LIFT_WEIGHT * lift, delta=0.2)

    def test_past_spells_come_from_the_line_ups_and_count_less_with_age(self):
        rows = self.club(1, 1000.0) + self.club(2, 1200.0)
        since = (self.start + timedelta(weeks=120)).date()                # at club 1 for the last 40
        lineups = self.lineups(2, 7, 40, 100) + self.lineups(2, 9, 101, self.n - 1)
        [m] = manager_table(rows, {1: (7, "A", since), 2: (9, "B", None)}, {LEAGUE}, NOW, lineups)
        now_spell, past = at(m, "spells")
        self.assertEqual((now_spell[0], now_spell[3], now_spell[7]), (1, None, 1000.0))
        self.assertEqual((past[0], past[2], past[3], past[4], past[7]),
                         (2, self.kicks[40].date().isoformat(), self.kicks[100].date().isoformat(), 61, 1200.0))
        self.assertEqual(at(m, "rated_matches"), 40 + 61)
        # the past spell ended ~1.2 years ago: weighted by its matches and halved every MANAGER_HALF_LIFE years
        age = (NOW - self.kicks[100]).days / 365.25
        w = 61 * 0.5 ** (age / MANAGER_HALF_LIFE)
        self.assertAlmostEqual(at(m, "rating"), (40 * 1000 + w * 1200) / (40 + w), delta=0.2)

    def test_a_caretaker_for_a_match_or_two_does_not_split_a_spell(self):
        rows = self.club(1, 1000.0) + self.club(2, 1000.0)
        lineups = self.lineups(2, 7, 40, 120)
        lineups[30] = (2, self.kicks[70], 99)                             # his assistant, one match
        since = (self.start + timedelta(weeks=130)).date()
        [m] = manager_table(rows, {1: (7, "A", since)}, {LEAGUE}, NOW, lineups)
        self.assertEqual([s[4] for s in at(m, "spells") if s[0] == 2], [81])

    def test_jobs_the_api_lists_date_spells_and_fill_gaps(self):
        rows = self.club(1, 1000.0) + self.club(2, 1100.0)
        since = (self.start + timedelta(weeks=120)).date()
        careers = [(7, 1, since, None, "Club One"),
                   (7, 2, date(2016, 7, 1), None, "Club Two"),                 # never ended, per the API
                   (7, 3, date(2012, 1, 1), date(2015, 6, 30), "Abroad")]      # a club we don't rate
        [m] = manager_table(rows, {1: (7, "A", since)}, {LEAGUE}, NOW, (), careers, {1: "Club One", 2: "Club Two"})
        spells = at(m, "spells")
        self.assertEqual([s[1] for s in spells], ["Club One", "Club Two", "Abroad"])
        two = spells[1]
        # the open job at club 2 stops when his next job starts; its spell is dated from the API's start
        self.assertEqual((two[2], two[3], two[4]), ("2016-07-01", self.kicks[119].date().isoformat(), 120))
        self.assertEqual(two[7], 1100.0)
        self.assertEqual(spells[2], [3, "Abroad", "2012-01-01", "2015-06-30", None, None, None, None])

    def test_a_new_manager_is_ranked_on_his_career(self):
        rows = self.club(1, 1000.0) + self.club(2, 1200.0)
        since = (self.start + timedelta(weeks=self.n - 5)).date()             # five matches in
        lineups = self.lineups(2, 7, 40, 140)
        [m] = manager_table(rows, {1: (7, "A", since)}, {LEAGUE}, NOW, lineups)
        self.assertIsNone(at(m, "adjusted"))
        self.assertEqual(at(m, "matches"), 5)
        self.assertEqual(at(m, "rating"), 1200.0)
        self.assertEqual(manager_table(rows, {1: (7, "A", since)}, {LEAGUE}, NOW), [])   # no career: unranked

    def test_the_migration_is_in_the_schema(self):
        self.assertIn(MIGRATION.read_text(), (ROOT / "db/schema.sql").read_text())


class ExportManagersTests(unittest.TestCase):
    def conn(self, coaches, lineups=(), careers=None):
        def execute(sql, *a):
            if "team_coaches" in sql:
                return coaches
            if "fixture_formations" in sql:
                return list(lineups)
            if "to_regclass" in sql:
                return Mock(fetchone=lambda: (None if careers is None else "coach_careers",))
            if "coach_careers" in sql:
                return careers
            if "from teams" in sql:
                return [(1, "One"), (2, "Two")]
            return [(LEAGUE,)]
        conn = Mock()
        conn.execute.side_effect = execute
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

    def test_reads_careers_once_the_table_exists_and_leaves_out_suppressed_coaches(self):
        n = 100
        start = NOW - timedelta(weeks=n - 1, days=1)
        rows = club(1, [1000.0] * n, start=start)
        since = (start + timedelta(weeks=50)).date()
        careers = [(7, 9, date(2010, 1, 1), date(2012, 1, 1), "Old club"), (8, 9, date(2013, 1, 1), None, "X")]
        conn = self.conn([(1, 7, "Kept", since)], careers=careers)
        with tempfile.TemporaryDirectory() as out, \
                patch("thecornerfc.privacy.suppression.load", return_value={"players": set(), "coaches": {8}}):
            export_managers(conn, Path(out), rows, NOW)
            [m] = json.loads((Path(out) / "managers.json").read_text())["managers"]
        self.assertEqual([s[1] for s in m[MANAGER_FIELDS.index("spells")]], ["One", "Old club"])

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
