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
    MANAGER_SMOOTH, MANAGER_IDLE_GRACE, MANAGER_IDLE_LOSS, MANAGER_IDLE_YEARS, MANAGER_ROOM, MANAGER_TOP_LEVEL, _lift_share, MANAGER_NATION_WEIGHT, MANAGER_PULL, export_managers, manager_table, national_manager_rows,
)

ROOT = Path(__file__).resolve().parents[1]
MIGRATION = ROOT / "db/migrations/20261221_coach_careers.sql"
CHECKS_MIGRATION = ROOT / "db/migrations/20261221_coach_checks.sql"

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

    def test_first_job_shows_the_move_even_before_it_can_be_rated(self):
        for n in (1, 3, 9, 10, 19, 20):
            with self.subTest(matches=n):
                since = (self.start + timedelta(weeks=self.n - n)).date()
                ratings = [1100] * (self.n - n) + [980] * n
                [m] = manager_table(club(1, ratings, start=self.start), {1: (7, "A", since)}, {LEAGUE}, NOW)
                self.assertEqual([at(m, f) for f in ("matches", "start", "now", "change")], [n, 1100, 980, -120])
                self.assertEqual(at(m, "rating") is None, n < MANAGER_MIN_MATCHES)
                [spell] = at(m, "spells")                 # a short spell still shows its +/-
                self.assertIsNotNone(spell[6])
                self.assertEqual(spell[7] is None, n < MANAGER_MIN_MATCHES)

    def test_equal_windows_and_no_game_yet(self):
        rows = club(1, [900] * (self.n - 4) + [1020, 1000, 980, 990], start=self.start)
        [m] = manager_table(rows, {1: (7, "A", rows[-2][3].date())}, {LEAGUE}, NOW)
        self.assertEqual((at(m, "start"), at(m, "now")), (1010, 985))
        [m] = manager_table(rows, {1: (7, "A", NOW.date())}, {LEAGUE}, NOW)
        self.assertEqual((at(m, "matches"), at(m, "start"), at(m, "now")), (0, 990, 990))

    def test_a_job_from_before_the_club_settled_is_measured_from_after_the_burn_in(self):
        # Arteta: in charge before the data began, so the club's first ratings are its league's
        # starting level, not the club: both his figures start after the burn-in
        ratings = [1150.0 - n for n in range(self.n)]
        [m] = manager_table(club(1, ratings, start=self.start), {1: (7, "A", date(2015, 7, 1))}, {LEAGUE}, NOW)
        self.assertEqual(at(m, "matches"), self.n)
        settled = MANAGER_BURN_IN - (MANAGER_SMOOTH + 1) / 2
        self.assertEqual(at(m, "start"), 1150 - settled)
        self.assertEqual(at(m, "from"), (self.start + timedelta(weeks=MANAGER_BURN_IN)).date().isoformat())
        self.assertEqual(at(m, "rated_matches"), self.n - MANAGER_BURN_IN)
        [spell] = at(m, "spells")
        self.assertEqual(spell[6], at(m, "change"))       # one club, no league: the two +/- agree

    def test_a_club_too_new_to_settle_is_measured_from_his_first_match(self):
        rows = club(1, [1000.0] * 10 + [1050.0] * 10, start=NOW - timedelta(weeks=20))
        [m] = manager_table(rows, {1: (7, "A", rows[0][3].date())}, {LEAGUE}, NOW)
        self.assertEqual((at(m, "start"), at(m, "now"), at(m, "from")), (1000, 1050, None))

    def test_the_league_change_is_what_clubs_at_his_level_did(self):
        # top clubs fall and weak ones rise (regression to the mean): a top club that held its
        # level beat the clubs around it, though the league's average rose (Arsenal read -33)
        took_over = 60
        def mover(team, start, end):
            return club(team, [start] * took_over + [end] * (self.n - took_over), start=self.start)
        peers = [mover(2, 1150, 1050), mover(3, 1140, 1060), mover(4, 900, 1100), mover(5, 880, 1060)]
        rows = mover(1, 1100, 1100) + [r for p in peers for r in p]
        [m] = manager_table(rows, {1: (7, "A", date(2015, 7, 1))}, {LEAGUE}, NOW)
        self.assertLess(at(m, "league_change"), -30)       # the league's plain average is +45
        [spell] = at(m, "spells")
        self.assertGreater(spell[6], 30)                   # Career +/-: he beat clubs at his level
        self.assertEqual(at(m, "adjusted"), spell[6])      # one club: Club +/- is Career +/-, league and all (Arteta)
        self.assertEqual(round(at(m, "change") - at(m, "league_change"), 1), at(m, "adjusted"))   # and the hover adds up
        mean = (-100 - 80 + 200 + 180) / 4
        self.assertEqual(spell[7], round(1100 + MANAGER_LIFT_WEIGHT * (0 - mean) * _lift_share(1100), 1))   # the score keeps the league average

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

    @patch.object(site_clubs, "MANAGER_PULL", 0)        # the spell's own figures, without the pull to the average
    def test_a_good_job_at_a_top_club_beats_a_great_one_at_a_small_club(self):
        rows = self.club(1, 1100.0) + self.club(2, 800.0, step=2.0)     # 2: +240 over his spell
        since = (self.start + timedelta(weeks=40)).date()
        table = manager_table(rows, {1: (7, "Top", since), 2: (8, "Small", since)}, {LEAGUE}, NOW)
        self.assertEqual([at(m, "name") for m in table], ["Top", "Small"])
        top, small = table
        self.assertEqual(at(top, "rating"), 1100.0)
        self.assertGreater(at(small, "adjusted"), at(top, "adjusted"))    # the other sort still says so
        level, lift = at(small, "level"), at(small, "spells")[0][6]
        self.assertAlmostEqual(at(small, "rating"), level + MANAGER_LIFT_WEIGHT * lift * _lift_share(level), delta=0.2)

    @patch.object(site_clubs, "MANAGER_PULL", 0)        # the spells' own figures, without the pull to the average
    def test_a_move_counts_less_the_nearer_the_club_is_to_the_top(self):
        self.assertEqual(_lift_share(MANAGER_TOP_LEVEL - MANAGER_ROOM - 50), 1.0)    # League Two: all of it
        self.assertEqual(_lift_share(MANAGER_TOP_LEVEL - MANAGER_ROOM / 2), 0.5)
        self.assertEqual(_lift_share(MANAGER_TOP_LEVEL + 20), 0.0)                    # the top: none of it
        # the same fall costs a manager at a top club far less than one at a small club
        since = (self.start + timedelta(weeks=MANAGER_BURN_IN)).date()
        rows = self.club(1, 1100.0, step=-0.5) + self.club(2, 760.0, step=-0.5)
        table = {at(m, "name"): m for m in manager_table(rows, {1: (7, "Top", since), 2: (8, "Small", since)}, {LEAGUE}, NOW)}
        lost = {n: at(m, "level") - at(m, "rating") for n, m in table.items()}
        self.assertLess(lost["Top"], lost["Small"] / 4)

    @patch.object(site_clubs, "MANAGER_PULL", 0)        # the spell's own figures, without the pull to the average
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
        self.assertEqual(at(m, "adjusted"), 0)
        self.assertEqual(at(m, "matches"), 5)
        self.assertEqual(at(m, "rating"), 1200.0)
        [new] = manager_table(rows, {1: (7, "A", since)}, {LEAGUE}, NOW)
        self.assertIsNone(at(new, "rating"))
        self.assertEqual(at(new, "change"), 0)

    def test_new_job_takes_priority_over_stale_job_and_excludes_predecessor(self):
        rows = self.club(1, 1000) + self.club(2, 1100)
        coaches = {1: (70, "Alex Example", self.kicks[-10].date()), 2: (7, "A. Example", self.start.date())}
        lineups = self.lineups(1, 8, 150, 151) + self.lineups(1, 7, 152, 159) + self.lineups(2, 7, 40, 100)
        [m] = manager_table(rows, coaches, {LEAGUE}, NOW, lineups)
        self.assertEqual((at(m, "team"), at(m, "matches")), (1, 8))
        self.assertIsNone(at(m, "spells")[0][3])

    def test_his_line_ups_beat_an_assistant_the_api_lists_at_the_club(self):
        rows = self.club(1, 1000.0) + self.club(2, 1200.0)
        since = (self.start + timedelta(weeks=130)).date()
        cups = [l for l in self.lineups(2, 7, 40, 120) if (self.kicks.index(l[1]) % 3) == 0]   # a cup tie now and then
        careers = [(7, 2, date(2015, 10, 8), self.kicks[120].date(), "Two"),
                   (66, 2, date(2018, 6, 1), self.kicks[120].date(), "Two")]               # his assistant, a later start
        table = manager_table(rows, {1: (7, "Boss", since)}, {LEAGUE}, NOW, cups, careers, coach_names={66: "Assistant"})
        [boss] = [m for m in table if at(m, "name") == "Boss"]
        two = [s for s in at(boss, "spells") if s[0] == 2]
        self.assertEqual(len(two), 1)
        self.assertGreaterEqual(two[0][4], 79)                # every match from his first cup tie to his last
        self.assertEqual(two[0][7], 1200.0)

    def test_one_manager_under_two_ids_is_one_manager(self):
        # the API holds him twice: 7 on his line-ups and current job, 70 for the jobs it lists
        rows = self.club(1, 1000.0) + self.club(2, 1200.0)
        since = (self.start + timedelta(weeks=130)).date()
        lineups = self.lineups(2, 7, 40, 120)
        careers = [(70, 2, date(2015, 10, 8), self.kicks[120].date(), "Two"),
                   (70, 9, date(2008, 7, 1), date(2015, 6, 30), "Dortmund"),
                   (71, 3, date(2010, 1, 1), date(2012, 1, 1), "Elsewhere")]    # same name, no shared club
        names = {70: "Jürgen Klopp", 71: "Jan Klopp"}
        table = manager_table(rows, {1: (7, "J. Klopp", since)}, {LEAGUE}, NOW, lineups, careers, coach_names=names)
        [m] = [m for m in table if at(m, "coach") == 7]
        self.assertEqual([(s[0], s[2]) for s in at(m, "spells")],
                         [(1, self.kicks[130].date().isoformat()), (2, "2015-10-08"), (9, "2008-07-01")])
        self.assertNotIn(70, [at(x, "coach") for x in table])
        self.assertNotIn(3, [s[0] for s in at(m, "spells")])          # Jan Klopp stays someone else
        # the feed's blank id 0 is nobody: never merged into, never a manager
        blank = [(2, k, 0) for _, k, _ in self.lineups(2, 0, 121, 125)]
        table = manager_table(rows, {1: (7, "J. Klopp", since)}, {LEAGUE}, NOW, lineups + blank, careers,
                              coach_names={**names, 0: "Jürgen Klopp"})
        self.assertNotIn(0, [at(x, "coach") for x in table])

    @patch.object(site_clubs, "MANAGER_PULL", 0)        # the spell's own figures, without the pull to the average
    def test_a_manager_out_of_work_is_listed_and_loses_a_tenth_a_year(self):
        rows = self.club(1, 1000.0) + self.club(2, 1200.0)
        since = (self.start + timedelta(weeks=101)).date()
        lineups = self.lineups(2, 9, 40, 100)                              # 9 left club 2 after match 100
        table = manager_table(rows, {1: (7, "A", since), 2: (8, "B", since)}, {LEAGUE}, NOW, lineups,
                              coach_names={9: "Free"})
        [free] = [m for m in table if at(m, "name") == "Free"]
        last = self.kicks[100].date()
        years = (NOW.date() - last).days / 365.25
        self.assertEqual((at(free, "status"), at(free, "team"), at(free, "last")), ("free", 2, last.isoformat()))
        self.assertAlmostEqual(at(free, "rating"), 1200 * (1 - MANAGER_IDLE_LOSS) ** max(0, years - MANAGER_IDLE_GRACE), delta=0.2)
        # in his first MANAGER_IDLE_GRACE years out he keeps his whole rating
        soon = self.kicks[100] + timedelta(days=200)
        [free] = [m for m in manager_table(rows, {1: (7, "A", since), 2: (8, "B", since)}, {LEAGUE}, soon, lineups,
                                           coach_names={9: "Free"}) if at(m, "name") == "Free"]
        self.assertAlmostEqual(at(free, "rating"), 1200, delta=0.2)
        self.assertIsNone(at(free, "adjusted"))
        self.assertEqual({at(m, "status") for m in table if at(m, "name") != "Free"}, {"club"})
        # no name, too long out of work, or a newer job at a club we don't rate: not listed
        self.assertEqual([at(m, "name") for m in manager_table(rows, {1: (7, "A", since)}, {LEAGUE}, NOW, lineups)], ["A"])
        later = NOW + timedelta(days=365.25 * MANAGER_IDLE_YEARS)
        self.assertNotIn("Free", [at(m, "name") for m in manager_table(
            rows, {1: (7, "A", since)}, {LEAGUE}, later, lineups, coach_names={9: "Free"})])
        # in charge of his team's latest match, though the coach sync doesn't list him: still in the job
        nation = club(50, [1100.0] * 30, start=NOW - timedelta(weeks=29, days=1), league=None)
        named = [(50, r[3], 9) for r in nation]
        [m] = [m for m in manager_table(rows + nation, {1: (7, "A", since)}, {LEAGUE}, NOW, named, national={50},
                                        coach_names={9: "Coach"}) if at(m, "name") == "Coach"]
        self.assertEqual((at(m, "status"), at(m, "team"), at(m, "rating"), at(m, "last")), ("national", 50, 1100.0, None))
        new_job = [(9, 55, NOW.date() - timedelta(days=30), None, "Abroad")]
        self.assertNotIn("Free", [at(m, "name") for m in manager_table(
            rows, {1: (7, "A", since)}, {LEAGUE}, NOW, lineups, new_job, coach_names={9: "Free"})])

    def test_a_short_career_above_the_average_is_pulled_down_and_one_below_left_alone(self):
        rows = self.club(1, 1000.0) + self.club(2, 1200.0) + self.club(3, 1000.0)
        late = (self.start + timedelta(weeks=self.n - 25)).date()           # 25 matches: a short career
        early = (self.start + timedelta(weeks=MANAGER_BURN_IN)).date()      # every rated match: a long one
        table = {at(m, "name"): m for m in manager_table(
            rows, {1: (7, "Long", early), 2: (8, "Short", late), 3: (9, "Also long", early)}, {LEAGUE}, NOW)}
        short, long = at(table["Short"], "rated_matches"), at(table["Long"], "rated_matches")
        self.assertEqual((short, long), (25, self.n - MANAGER_BURN_IN))
        average = (1200 * short + 1000 * 2 * long) / (short + 2 * long)
        self.assertAlmostEqual(at(table["Short"], "rating"), (1200 * short + average * MANAGER_PULL) / (short + MANAGER_PULL), delta=0.2)
        self.assertAlmostEqual(at(table["Long"], "rating"), 1000, delta=0.2)   # below the average: not pulled up
        self.assertLess(at(table["Short"], "rating"), 1100)                  # 1200 at a top club, but only 25 matches
        # a short career below the average isn't lifted by the pull either
        table = {at(m, "name"): m for m in manager_table(
            rows, {1: (7, "Short low", late), 2: (8, "Long high", early), 3: (9, "Also high", early)}, {LEAGUE}, NOW)}
        self.assertAlmostEqual(at(table["Short low"], "rating"), 1000, delta=0.2)
        # a national team's match counts as MANAGER_NATION_WEIGHT club matches of what we know of him
        nation = club(50, [1200.0] * 30, start=NOW - timedelta(weeks=29, days=1), league=None)
        since = (NOW - timedelta(weeks=29, days=2)).date()
        table = {at(m, "name"): m for m in manager_table(rows + nation, {1: (7, "Long", early), 50: (8, "Coach", since)},
                                                          {LEAGUE}, NOW, national={50})}
        average = (1200 * 30 + 1000 * long) / (30 + long)
        seen = 30 * MANAGER_NATION_WEIGHT
        self.assertAlmostEqual(at(table["Coach"], "rating"), (1200 * seen + average * MANAGER_PULL) / (seen + MANAGER_PULL), delta=0.2)

    def test_a_national_team_has_no_burn_in(self):
        nation = club(50, [1100.0] * 30, start=NOW - timedelta(weeks=29, days=1), league=None)
        since = (NOW - timedelta(weeks=29, days=2)).date()
        [m] = manager_table(nation, {50: (7, "Coach", since)}, {LEAGUE}, NOW, national={50})
        self.assertEqual((at(m, "status"), at(m, "rating"), at(m, "matches"), at(m, "adjusted")), ("national", 1100.0, 30, 0.0))
        [club_row] = manager_table(nation, {50: (7, "Coach", since)}, {LEAGUE}, NOW)
        self.assertIsNone(at(club_row, "rating"))
        self.assertEqual(at(club_row, "change"), 0)

    def test_the_migration_is_in_the_schema(self):
        self.assertIn(MIGRATION.read_text(), (ROOT / "db/schema.sql").read_text())
        self.assertIn(CHECKS_MIGRATION.read_text(), (ROOT / "db/schema.sql").read_text())


class NationalRowsTests(unittest.TestCase):
    def test_nations_are_moved_level_with_the_clubs_and_line_ups_meet_their_match(self):
        from thecornerfc.models.nations import Result
        matches = [Result("2019-06-01", "Spain", "Malta", 2, 0, "Friendly", False, "csv"),
                   Result("2024-06-01", "Spain", "Malta", 3, 0, "UEFA Euro", True, "csv")]
        history = {"Spain": [1000, 2000, 2100], "Malta": [1000, 900, 800]}
        clubs = [r for t in range(1, 12) for r in club(t, [1000.0 + 10 * t] * 3, start=NOW - timedelta(weeks=3))]
        lineup = [(1118, datetime(2024, 6, 1, 19, tzinfo=timezone.utc), 7),       # same day
                  (1118, datetime(2024, 6, 2, 1, tzinfo=timezone.utc), 7),        # a day out: matched
                  (1118, datetime(2024, 6, 9, tzinfo=timezone.utc), 7)]           # no match: dropped
        rows, lineups, shift = national_manager_rows(matches, history, {"Spain": 1118, "Malta": 110}, lineup, clubs, NOW)
        top_clubs = sum(1000.0 + 10 * t for t in range(2, 12)) / 10
        self.assertAlmostEqual(shift, top_clubs - (2100 + 800) / 2)            # two nations, so both are the top
        self.assertEqual([(r[1], r[3].date().isoformat()) for r in rows], [(1118, "2024-06-01"), (110, "2024-06-01")])
        spain = rows[0]
        self.assertEqual((spain[6], spain[7], spain[9], spain[10]), (2000 + shift, 2100 + shift, 3, 0))
        self.assertEqual(lineups, [(1118, datetime(2024, 6, 1, tzinfo=timezone.utc), 7)] * 2)


class TeamKitsTests(unittest.TestCase):
    def test_only_the_teams_asked_for_with_a_good_shirt_colour(self):
        conn = Mock()
        conn.execute.return_value = [(1, "C8102E", "ffffff"), (2, "bad", "ffffff"), (3, "ffffff", "bad"), (4, "000000", None)]
        self.assertEqual(site_clubs.team_kits(conn, {1, 2, 3}), {"1": ["c8102e", "ffffff"], "3": ["ffffff", None]})


class ExportManagersTests(unittest.TestCase):
    def conn(self, coaches, lineups=(), careers=None, nats=None):
        def execute(sql, *a):
            if "team_coaches" in sql:
                return coaches
            if "fixture_formations" in sql:
                return list(lineups)
            if "to_regclass" in sql:
                there = ("coach_careers" in sql and careers is not None) or ("coach_nationalities" in sql and nats is not None)
                return Mock(fetchone=lambda: ("t" if there else None,))
            if "coach_nationalities" in sql:
                return nats
            if "team_colors" in sql:
                return [(1, "C8102E", "ffffff"), (2, "bad", None), (99, "000000", "ffffff")]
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
        careers = [(7, 9, date(2010, 1, 1), date(2012, 1, 1), "Old club", "Kept"), (8, 9, date(2013, 1, 1), None, "X", "Hidden")]
        conn = self.conn([(1, 7, "Kept", since)], careers=careers)
        with tempfile.TemporaryDirectory() as out, \
                patch("thecornerfc.privacy.suppression.load", return_value={"players": set(), "coaches": {8}}):
            export_managers(conn, Path(out), rows, NOW)
            [m] = json.loads((Path(out) / "managers.json").read_text())["managers"]
        self.assertEqual([s[1] for s in m[MANAGER_FIELDS.index("spells")]], ["One", "Old club"])

    def test_each_manager_carries_his_nationality_once_the_table_exists(self):
        n = 100
        start = NOW - timedelta(weeks=n - 1, days=1)
        rows = club(1, [1000.0] * n, start=start) + club(2, [1000.0] * n, start=start)
        since = (start + timedelta(weeks=50)).date()
        coaches = [(1, 7, "Kept", since), (2, 8, "Other", since)]
        with tempfile.TemporaryDirectory() as out, \
                patch("thecornerfc.privacy.suppression.load", return_value={"players": set(), "coaches": set()}):
            export_managers(self.conn(coaches, nats=[(7, "England")]), Path(out), rows, NOW)
            doc = json.loads((Path(out) / "managers.json").read_text())
            nation = {m[1]: m[MANAGER_FIELDS.index("nation")] for m in doc["managers"]}
            self.assertEqual(nation, {"Kept": "England", "Other": None})
            # kits for the listed teams only, and none where the shirt colour is bad
            self.assertEqual(doc["kits"], {"1": ["c8102e", "ffffff"]})
            # before the migration: every row still has the field, empty
            export_managers(self.conn(coaches), Path(out), rows, NOW)
            doc = json.loads((Path(out) / "managers.json").read_text())
        self.assertTrue(all(len(m) == len(MANAGER_FIELDS) and m[-1] is None for m in doc["managers"]))

    def test_nationality_migration_is_in_the_schema(self):
        root = Path(__file__).resolve().parents[1]
        migration = root / "db/migrations/20261221_coach_nationalities.sql"
        self.assertIn(migration.read_text(), (root / "db/schema.sql").read_text())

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
