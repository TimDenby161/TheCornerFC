import unittest
from datetime import date, datetime, timedelta, timezone

from thecornerfc.models.player_form import WEIGHTS, _adjustments, current_form, window_start
from thecornerfc.publish.site_players import SITE_PLAYER_FIELDS, attach_form, site_player_rows
from test_site_players import player
from test_scouting import row


class CurrentFormTests(unittest.TestCase):
    def test_calendar_months_and_leap_year(self):
        self.assertEqual(window_start(date(2024, 5, 31)), date(2024, 3, 1))
        self.assertEqual(window_start(date(2026, 1, 17)), date(2025, 10, 18))

    def sample(self, games=6, n=15, extra=()):
        now = datetime(2026, 12, 17, tzinfo=timezone.utc)
        fixtures = [(i, now - timedelta(days=i), 39) for i in [*range(games), 91, 92, -1]]
        players = {p: ("ST", 75.0) for p in range(n)}
        apps = [row(p, i, goals=2 if p == 0 else 0, shots_on=3 if p == 0 else 0,
                    passes=20, passes_accurate=16, duels=5, duels_won=2)
                for p in players for i in range(games)]
        return current_form(players, apps + list(extra), fixtures, now)

    def test_only_completed_matches_inside_window_and_no_twenty_match_cap(self):
        dates, base = self.sample(23)
        self.assertEqual(dates, ["2026-09-18", "2026-12-17"])
        self.assertEqual(base[0][2:4], [2070, 23])
        self.assertEqual(base, self.sample(23, extra=[row(2, 91, goals=8), row(2, -1, goals=9)])[1])
        self.assertEqual(base[0][0], 81)
        self.assertLess(base[1][0], 75)

    def test_a_player_near_the_top_is_lifted_less_and_never_past_it_but_drops_in_full(self):
        def top(ability):
            pool = {p: (ability, 1800, {k: (3.0 if p == 0 else 0.0 if p == 1 else 1.0 + p / 100) for k in WEIGHTS["ST"]}) for p in range(15)}
            return _adjustments("ST", pool)
        lifts = {a: max(r[1] for r in top(a).values()) for a in (75, 85, 91, 96, 97.6)}
        self.assertEqual(lifts[75], lifts[85])
        self.assertAlmostEqual(lifts[91], lifts[85] / 2, delta=.1)
        self.assertEqual(lifts[97.6], 0)
        self.assertLessEqual(max(r[0] for r in top(96).values()), 97)
        self.assertEqual(min(r[1] for r in top(75).values()), min(r[1] for r in top(96).values()))

    def test_small_samples_and_thin_roles_do_not_create_ratings(self):
        self.assertFalse(self.sample(2)[1])
        self.assertFalse(self.sample(n=9)[1])
        self.assertLess(self.sample(3)[1][0][1], self.sample(9)[1][0][1])
        self.assertEqual(self.sample(3)[1][0][4], 14)

    def test_sort_index_is_separate_and_the_free_row_is_blank(self):
        rows = site_player_rows([player(1), player(2)])
        attach_form(rows, {1: [83, 3, 400, 5, 12]})
        index = SITE_PLAYER_FIELDS.index("form")
        self.assertEqual(rows[0]["pos_ranks"]["_form"], 83)
        self.assertEqual(rows[0]["pos_ranks"]["_gain"], 3)
        self.assertEqual(rows[0]["data"][index][0], 83)
        self.assertIsNone(rows[0]["data_free"][index])
        self.assertEqual(rows[1]["pos_ranks"]["_form"], 80)
        self.assertNotIn("_gain", rows[1]["pos_ranks"])
        self.assertEqual(rows[0]["data"][SITE_PLAYER_FIELDS.index("position_ranks")], {"ST": 80})
