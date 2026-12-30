"""MC-0139: an outfield player well above his past this season is moved by early form."""
import hashlib
import unittest
from datetime import date, datetime, timedelta, timezone

from thecornerfc import config
from thecornerfc.models import player_ratings as pr

START = datetime(2025, 8, 1, tzinfo=timezone.utc)
BLANK = dict.fromkeys(pr.STATS[3:], 0)


def matches(player, season, n, first, **stats):
    return [(first + i, 1, player, 90, True, "F", "ST", 7.0, season, config.MATCH_PLAYER_LEAGUES[0], "FT",
             *{**BLANK, "passes": 25, "passes_accurate": 19, "duels": 12, "duels_won": 6, **stats}.values(), 0.4, 1.2)
            for i in range(n)]


class EarlyForm(unittest.TestCase):
    def setUp(self):
        quiet, hot = {}, dict(goals=1, shots_on=2, key_passes=2, dribbles_won=2, dribbles=3)
        self.apps = (matches(1, 2024, 30, 0, **quiet) + matches(1, 2025, 10, 100, **hot)          # breaks out
                     + matches(2, 2024, 30, 0, **quiet) + matches(2, 2025, 10, 100, **quiet)      # as before
                     + matches(3, 2024, 30, 0, **quiet) + matches(3, 2025, 2, 100, **hot))        # 180 minutes
        self.kicks = {f: START - timedelta(days=300 - 7 * f) for f in range(30)} | {100 + i: START + timedelta(days=7 * i) for i in range(10)}
        self.level = {(f, 1): 850.0 for f in self.kicks}
        self.born = [(p, date(2005, 1, 1)) for p in (1, 2, 3)]
        self.now = {1: 70.0, 2: 62.0, 3: 63.0}

    def run_it(self, **change):
        given = dict(apps=self.apps, kicks=self.kicks, team_rank=self.level, born=self.born, now=self.now) | change
        return pr.early_form(**given)

    def test_only_the_breakout_is_moved(self):
        moves, groups = self.run_it()
        self.assertEqual(set(moves), {1})
        self.assertEqual(groups, {1: "ST", 2: "ST"})
        self.assertLess(abs(moves[1]), 15)

    def test_nothing_without_a_birth_date_a_rank_or_a_recent_match(self):
        self.assertEqual(self.run_it(born=[])[0], {})
        self.assertEqual(self.run_it(now={2: 62.0})[0], {})
        self.assertEqual(self.run_it(apps=[])[0], {})
        late = matches(9, 2025, 1, 500)
        self.assertEqual(self.run_it(apps=self.apps + late, kicks=self.kicks | {500: START + timedelta(days=250)})[0], {})

    def test_a_move_lasts_until_he_has_the_minutes_in_the_new_season(self):
        summer = self.run_it(apps=self.apps + matches(9, 2026, 1, 500), kicks=self.kicks | {500: START + timedelta(days=100)})[0]
        self.assertAlmostEqual(summer[1], self.run_it()[0][1], places=1)      # only his age has changed
        kicks = self.kicks | {500 + i: START + timedelta(days=100 + i) for i in range(3)}
        for games, held in ((1, True), (2, True), (3, False)):                # 90, 180 and 270 quiet minutes
            moves = self.run_it(apps=self.apps + matches(1, 2026, games, 500), kicks=kicks)[0]
            self.assertEqual(moves.get(1) == self.run_it(apps=self.apps + matches(9, 2026, games, 500), kicks=kicks)[0][1], held)
        late = {500: START + timedelta(days=200)}                             # too long after last season's last match
        self.assertNotIn(1, self.run_it(apps=self.apps + matches(1, 2026, 1, 500), kicks=self.kicks | late)[0])

    def test_the_file_is_the_one_released(self):
        self.assertEqual(hashlib.sha256(pr.EARLY_FORM_FILE.read_bytes()).hexdigest(), pr.EARLY_FORM_SHA)
        fit = pr.load_early_form()
        self.assertEqual(set(fit["percentiles"]), set(pr.OUTFIELD_GROUPS))
        self.assertTrue(all(v == sorted(v) for v in fit["percentiles"].values()))

    def test_a_move_changes_this_season_only_and_stops_at_the_best_of_his_line(self):
        rows = [(1, 2024, 60.0, 900, None), (1, 2025, 91.0, 900, None), (2, 2025, 95.0, 900, None), (3, 2025, 70.0, 900, None)]
        future, places = {1: {2026: 92.0}}, {1: {"CB": 90.0, "ST": 40.0}}
        out = pr.apply_early_form({1: 6.0, 3: -2.0}, {1: "CB", 2: "FB", 3: "ST"}, 2025, rows, future, places)
        self.assertEqual([r[2] for r in out], [60.0, 95.0, 95.0, 68.0])
        self.assertEqual(future, {1: {2026: 95.0}})
        self.assertEqual(places, {1: {"CB": 95.0, "ST": 46.0}})


if __name__ == "__main__":
    unittest.main()
